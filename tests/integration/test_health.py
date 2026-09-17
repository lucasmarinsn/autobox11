"""Integration tests for application health endpoints."""
import pytest
from sqlalchemy.exc import OperationalError

from app import create_app
from app.extensions import db
from app.middleware import tenant as tenant_middleware


def test_liveness_does_not_require_database(client, monkeypatch):
    def fail_if_called(*args, **kwargs):
        raise AssertionError("Liveness must not query the database")

    monkeypatch.setattr(db.session, "execute", fail_if_called)

    response = client.get("/health/live")

    assert response.status_code == 200
    assert response.get_json() == {"status": "ok"}


@pytest.mark.parametrize("tenant_context", ["session", "header"])
def test_liveness_skips_tenant_resolution_when_schema_is_unavailable(
    client, app, tenant_context
):
    headers = {}
    if tenant_context == "session":
        with client.session_transaction() as session:
            session["current_tenant_id"] = 42
            session["user_id"] = 7
            session["logged_in"] = True
    else:
        headers["X-Tenant-ID"] = "42"

    with app.app_context():
        db.drop_all()

    response = client.get("/health/live", headers=headers)

    assert response.status_code == 200
    assert response.get_json() == {"status": "ok"}


@pytest.mark.parametrize("endpoint", ["/health/live", "/health/ready"])
def test_health_endpoints_never_call_tenant_resolvers(client, monkeypatch, endpoint):
    def fail_tenant_resolution(*args, **kwargs):
        raise AssertionError("Health endpoints must bypass tenant resolution")

    monkeypatch.setattr(tenant_middleware, "_resolve_tenant_by_id", fail_tenant_resolution)
    with client.session_transaction() as session:
        session["current_tenant_id"] = 42

    response = client.get(endpoint, headers={"X-Tenant-ID": "42"})

    assert response.status_code == 200


def test_readiness_checks_database(client):
    response = client.get("/health/ready")

    assert response.status_code == 200
    assert response.get_json() == {"status": "ready"}


def test_readiness_returns_503_without_leaking_database_error(client, monkeypatch):
    database_error = OperationalError(
        "SELECT secret_column FROM private_table",
        {},
        RuntimeError("database credentials leaked"),
    )

    def fail_database_check(*args, **kwargs):
        raise database_error

    monkeypatch.setattr(db.session, "execute", fail_database_check)

    response = client.get("/health/ready")

    assert response.status_code == 503
    assert response.get_json() == {"status": "unavailable"}
    assert b"secret_column" not in response.data
    assert b"database credentials leaked" not in response.data


def test_application_factory_does_not_create_tables(monkeypatch):
    create_all_calls = []
    monkeypatch.setenv("DATABASE_URL", "sqlite:///:memory:")
    monkeypatch.setattr(db, "create_all", lambda: create_all_calls.append(True))

    create_app("testing")

    assert create_all_calls == []
