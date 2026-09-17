"""Regras fail-closed da autenticação externa opcional."""
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

import pytest

from app.extensions import db
from app.models.user import User
from app.services.auth_service import NeonAuthService


@pytest.fixture(autouse=True)
def restore_neon_config(app):
    keys = (
        "NEON_AUTH_ENABLED",
        "NEON_AUTH_URL",
        "NEON_AUTH_JWKS_URL",
        "NEON_AUTH_ISSUER",
        "NEON_AUTH_AUDIENCE",
    )
    original = {key: app.config.get(key) for key in keys}
    yield
    app.config.update(original)


def enable_neon_auth(app):
    app.config.update(
        NEON_AUTH_ENABLED=True,
        NEON_AUTH_URL="https://auth.example",
        NEON_AUTH_JWKS_URL="https://auth.example/.well-known/jwks.json",
        NEON_AUTH_ISSUER="https://auth.example",
        NEON_AUTH_AUDIENCE="autobox11",
    )


def test_external_auth_is_disabled_by_default(app):
    assert app.config["NEON_AUTH_ENABLED"] is False


def test_disabled_external_auth_does_not_fetch_keys(app):
    service = NeonAuthService()
    app.config["NEON_AUTH_ENABLED"] = False

    with app.app_context(), patch.object(service, "get_jwks") as get_jwks:
        assert service.verify_token("jwt") is None

    get_jwks.assert_not_called()


def test_token_header_cannot_select_unapproved_algorithm(app):
    service = NeonAuthService()
    enable_neon_auth(app)

    with (
        app.app_context(),
        patch(
            "app.services.auth_service.jwt.get_unverified_header",
            return_value={"kid": "key-1", "alg": "HS256"},
        ),
        patch.object(service, "get_jwks") as get_jwks,
    ):
        assert service.verify_token("jwt") is None

    get_jwks.assert_not_called()


def test_jwt_requires_server_issuer_and_audience(app):
    service = NeonAuthService()
    enable_neon_auth(app)
    payload = {
        "sub": "neon-user-1",
        "email": "admin@autobox11.local",
        "email_verified": True,
    }

    with (
        app.app_context(),
        patch(
            "app.services.auth_service.jwt.get_unverified_header",
            return_value={"kid": "key-1", "alg": "RS256"},
        ),
        patch.object(
            service,
            "get_jwks",
            return_value={"keys": [{"kid": "key-1", "alg": "RS256"}]},
        ),
        patch(
            "app.services.auth_service.jwt.algorithms.RSAAlgorithm.from_jwk",
            return_value=object(),
        ),
        patch("app.services.auth_service.jwt.decode", return_value=payload) as decode,
    ):
        assert service.verify_token("jwt") == payload

    assert decode.call_args.kwargs["algorithms"] == ["RS256"]
    assert decode.call_args.kwargs["issuer"] == "https://auth.example"
    assert decode.call_args.kwargs["audience"] == "autobox11"
    assert set(decode.call_args.kwargs["options"]["require"]) >= {
        "exp",
        "iss",
        "aud",
        "sub",
    }


def test_unknown_kid_forces_jwks_refresh(app):
    service = NeonAuthService()
    enable_neon_auth(app)
    payload = {
        "sub": "neon-user-1",
        "email": "admin@autobox11.local",
        "email_verified": True,
    }

    with (
        app.app_context(),
        patch(
            "app.services.auth_service.jwt.get_unverified_header",
            return_value={"kid": "key-new", "alg": "RS256"},
        ),
        patch.object(
            service,
            "get_jwks",
            side_effect=[
                {"keys": [{"kid": "key-old", "alg": "RS256"}]},
                {"keys": [{"kid": "key-new", "alg": "RS256"}]},
            ],
        ) as get_jwks,
        patch(
            "app.services.auth_service.jwt.algorithms.RSAAlgorithm.from_jwk",
            return_value=object(),
        ),
        patch("app.services.auth_service.jwt.decode", return_value=payload),
    ):
        assert service.verify_token("jwt") == payload

    assert get_jwks.call_count == 2
    assert get_jwks.call_args_list[1].kwargs == {"force_refresh": True}


def test_expired_jwks_cache_fails_closed(app):
    service = NeonAuthService()
    enable_neon_auth(app)
    service._jwks = {"keys": [{"kid": "revogada"}]}
    service._jwks_fetched_at = datetime.now(timezone.utc) - timedelta(hours=3)

    with (
        app.app_context(),
        patch("app.services.auth_service.requests.get", side_effect=OSError("offline")),
        pytest.raises(OSError, match="offline"),
    ):
        service.get_jwks()


def test_jwks_runtime_rejects_http_even_outside_production(app):
    service = NeonAuthService()
    enable_neon_auth(app)
    app.config["NEON_AUTH_JWKS_URL"] = "http://auth.example/jwks.json"

    with (
        app.app_context(),
        patch("app.services.auth_service.requests.get") as request_get,
        pytest.raises(ValueError, match="HTTPS"),
    ):
        service.get_jwks()

    request_get.assert_not_called()


def test_unverified_external_email_is_rejected(app):
    service = NeonAuthService()
    enable_neon_auth(app)

    with (
        app.app_context(),
        patch.object(
            service,
            "verify_token",
            return_value={
                "sub": "neon-user-1",
                "email": "admin@autobox11.local",
                "email_verified": False,
            },
        ),
    ):
        assert service.get_user_from_token("jwt") is None


def test_external_identity_is_not_linked_by_email(app):
    service = NeonAuthService()
    enable_neon_auth(app)

    with app.app_context():
        user = User(
            username="admin",
            email="admin@autobox11.local",
            is_active=True,
            is_superadmin=True,
        )
        db.session.add(user)
        db.session.commit()
        user_id = user.user_id

        with patch.object(
            service,
            "verify_token",
            return_value={
                "sub": "identidade-nao-provisionada",
                "email": "admin@autobox11.local",
                "email_verified": True,
            },
        ):
            assert service.get_user_from_token("jwt") is None

        persisted = db.session.get(User, user_id)
        assert persisted.neon_auth_user_id is None
        assert db.session.scalar(db.select(db.func.count()).select_from(User)) == 1


def test_inactive_preprovisioned_external_user_is_rejected(app):
    service = NeonAuthService()
    enable_neon_auth(app)

    with app.app_context():
        user = User(
            username="inativo",
            email="inativo@autobox11.local",
            neon_auth_user_id="neon-inativo",
            is_active=False,
        )
        db.session.add(user)
        db.session.commit()

        with patch.object(
            service,
            "verify_token",
            return_value={
                "sub": "neon-inativo",
                "email": "inativo@autobox11.local",
                "email_verified": True,
            },
        ):
            assert service.get_user_from_token("jwt") is None
