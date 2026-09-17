"""Integração da autenticação local e do seed administrativo."""
from unittest.mock import patch

import pytest
from werkzeug.security import check_password_hash as werkzeug_check_password_hash

from app.extensions import db
from app.models.tenant import Tenant
from app.models.tenant_membership import TenantMembership
from app.models.user import User
from app.services.auth_service import AuthService


@pytest.fixture
def user_factory(app):
    def create_user(
        *,
        email="admin@autobox11.local",
        password="SenhaDemo123!",
        is_active=True,
        with_membership=False,
    ):
        user = User(
            username=email.split("@", 1)[0],
            email=email,
            is_active=is_active,
            email_verified=True,
        )
        user.set_password(password)
        db.session.add(user)

        if with_membership:
            tenant = Tenant(
                name="AutoBox 11",
                slug="autobox-11",
                business_type=Tenant.TYPE_AUTO_REPAIR,
                status=Tenant.STATUS_ACTIVE,
            )
            db.session.add(tenant)
            db.session.flush()
            membership = TenantMembership(
                user_id=user.user_id,
                tenant_id=tenant.tenant_id,
                role=TenantMembership.ROLE_ADMIN,
                is_default=True,
                status=TenantMembership.STATUS_ACTIVE,
            )
            db.session.add(membership)

        db.session.commit()
        return user

    return create_user


def csrf_token(client):
    with client.session_transaction() as current_session:
        current_session["csrf_token"] = "token-de-teste"
    return "token-de-teste"


def test_password_is_hashed(app, user_factory):
    with app.app_context():
        user = user_factory(email="admin@autobox11.local", password="SenhaDemo123!")
        assert user.password_hash != "SenhaDemo123!"
        assert user.password_hash.startswith("scrypt:")
        assert user.check_password("SenhaDemo123!")
        assert not user.check_password("senha-incorreta")


def test_short_password_is_rejected(app):
    with app.app_context():
        user = User(username="admin")
        with pytest.raises(ValueError, match="pelo menos 12 caracteres"):
            user.set_password("curta")


def test_valid_local_login_establishes_real_session(client, app, user_factory):
    with app.app_context():
        user = user_factory(with_membership=True)
        user_id = user.user_id
        membership = db.session.execute(db.select(TenantMembership)).scalar_one()

    token = csrf_token(client)
    with client.session_transaction() as current_session:
        current_session["sentinela"] = "estado-anterior"

    response = client.post(
        "/auth/login?next=https://exemplo-malicioso.invalid",
        data={
            "email": "  ADMIN@AUTOBOX11.LOCAL ",
            "password": "SenhaDemo123!",
            "csrf_token": token,
        },
    )

    assert response.status_code == 302
    assert response.headers["Location"].endswith("/dashboard")
    with client.session_transaction() as current_session:
        assert current_session["user_id"] == user_id
        assert current_session["membership_id"] == membership.id
        assert current_session["current_tenant_id"] == membership.tenant_id
        assert current_session["current_role"] == TenantMembership.ROLE_ADMIN
        assert current_session["auth_method"] == "local"
        assert current_session["logged_in"] is True
        assert "sentinela" not in current_session


@pytest.mark.parametrize(
    ("email", "password"),
    [
        ("desconhecido@autobox11.local", "SenhaDemo123!"),
        ("admin@autobox11.local", "SenhaIncorreta123!"),
    ],
)
def test_invalid_local_login_uses_generic_message(
    client, app, user_factory, email, password
):
    with app.app_context():
        user_factory(with_membership=True)

    response = client.post(
        "/auth/login",
        data={
            "email": email,
            "password": password,
            "csrf_token": csrf_token(client),
        },
    )

    assert response.status_code == 401
    assert "E-mail ou senha inválidos".encode() in response.data
    with client.session_transaction() as current_session:
        assert current_session.get("logged_in") is not True
        assert "user_id" not in current_session


def test_unknown_email_still_performs_password_hash_check(client):
    with patch(
        "app.services.auth_service.check_password_hash",
        wraps=werkzeug_check_password_hash,
    ) as hash_check:
        response = client.post(
            "/auth/login",
            data={
                "email": "desconhecido@autobox11.local",
                "password": "SenhaDemo123!",
                "csrf_token": csrf_token(client),
            },
        )

    assert response.status_code == 401
    hash_check.assert_called_once()


@pytest.mark.parametrize(("is_active", "password_hash"), [(False, True), (True, False)])
def test_inactive_or_passwordless_user_uses_dummy_hash(
    client, app, user_factory, is_active, password_hash
):
    with app.app_context():
        user = user_factory(is_active=is_active, with_membership=True)
        if not password_hash:
            user.password_hash = None
            db.session.commit()

    with patch(
        "app.services.auth_service.check_password_hash",
        wraps=werkzeug_check_password_hash,
    ) as hash_check:
        response = client.post(
            "/auth/login",
            data={
                "email": "admin@autobox11.local",
                "password": "SenhaDemo123!",
                "csrf_token": csrf_token(client),
            },
        )

    assert response.status_code == 401
    assert "E-mail ou senha inválidos".encode() in response.data
    hash_check.assert_called_once()
    with client.session_transaction() as current_session:
        assert current_session.get("logged_in") is not True


def test_user_without_active_default_membership_cannot_login(
    client, app, user_factory
):
    with app.app_context():
        user_factory(with_membership=True)
        membership = db.session.execute(db.select(TenantMembership)).scalar_one()
        membership.status = TenantMembership.STATUS_SUSPENDED
        db.session.commit()

    response = client.post(
        "/auth/login",
        data={
            "email": "admin@autobox11.local",
            "password": "SenhaDemo123!",
            "csrf_token": csrf_token(client),
        },
    )

    assert response.status_code == 401
    assert "E-mail ou senha inválidos".encode() in response.data
    with client.session_transaction() as current_session:
        assert current_session.get("logged_in") is not True


def test_login_without_csrf_is_rejected(client):
    response = client.post(
        "/auth/login",
        data={"email": "admin@autobox11.local", "password": "SenhaDemo123!"},
    )
    assert response.status_code == 403


@pytest.mark.parametrize(
    "path",
    [
        "/auth/logout",
        "/auth/invitations/1/accept",
        "/auth/invitations/1/decline",
        "/auth/switch-tenant",
        "/auth/register-organization",
    ],
)
def test_auth_state_changes_require_csrf(client, path):
    assert client.post(path).status_code == 403


def test_login_renders_and_reuses_csrf_token(client):
    first = client.get("/auth/login")
    with client.session_transaction() as current_session:
        token = current_session["csrf_token"]
    second = client.get("/auth/login")

    assert first.status_code == 200
    assert second.status_code == 200
    assert f'name="csrf_token" value="{token}"'.encode() in first.data
    assert f'name="csrf_token" value="{token}"'.encode() in second.data


def test_suspended_tenant_cannot_login(client, app, user_factory):
    with app.app_context():
        user_factory(with_membership=True)
        tenant = db.session.execute(db.select(Tenant)).scalar_one()
        tenant.status = Tenant.STATUS_SUSPENDED
        db.session.commit()

    response = client.post(
        "/auth/login",
        data={
            "email": "admin@autobox11.local",
            "password": "SenhaDemo123!",
            "csrf_token": csrf_token(client),
        },
    )

    assert response.status_code == 401
    with client.session_transaction() as current_session:
        assert "user_id" not in current_session
        assert "current_tenant_id" not in current_session


def test_neon_callback_rejects_unverified_client_identity(client):
    token = csrf_token(client)
    response = client.post(
        "/auth/neon-callback",
        json={"token": "invalido", "user": {"id": "atacante", "email": "x@x.com"}},
        headers={"X-CSRF-Token": token},
    )
    assert response.status_code == 401
    with client.session_transaction() as current_session:
        assert current_session.get("logged_in") is not True


def test_external_auth_disabled_clears_stale_session(client, monkeypatch):
    monkeypatch.setitem(client.application.config, "NEON_AUTH_ENABLED", False)
    with client.session_transaction() as current_session:
        current_session["logged_in"] = True
        current_session["user_id"] = 999
        current_session["current_tenant_id"] = 999
        current_session["current_role"] = "owner"

    token = csrf_token(client)
    response = client.post(
        "/auth/neon-callback",
        json={"token": "qualquer"},
        headers={"X-CSRF-Token": token},
    )

    assert response.status_code == 401
    with client.session_transaction() as current_session:
        assert "logged_in" not in current_session
        assert "user_id" not in current_session
        assert "current_tenant_id" not in current_session
        assert "current_role" not in current_session


def test_callback_ignores_token_in_query_string(client, monkeypatch):
    monkeypatch.setitem(client.application.config, "NEON_AUTH_ENABLED", True)
    monkeypatch.setitem(
        client.application.config, "NEON_AUTH_ISSUER", "https://auth.example"
    )
    monkeypatch.setitem(
        client.application.config, "NEON_AUTH_AUDIENCE", "autobox11"
    )
    with client.session_transaction() as current_session:
        current_session["logged_in"] = True
        current_session["user_id"] = 123
        current_session["current_tenant_id"] = 456
        current_session["current_role"] = "admin"

    with patch.object(AuthService, "authenticate_external") as authenticate:
        response = client.get("/auth/callback?token=segredo-na-url")

    assert response.status_code == 401
    authenticate.assert_not_called()
    with client.session_transaction() as current_session:
        assert current_session["logged_in"] is True
        assert current_session["user_id"] == 123
        assert current_session["current_tenant_id"] == 456
        assert current_session["current_role"] == "admin"


def test_external_login_uses_only_preprovisioned_active_context(
    client, app, user_factory, monkeypatch
):
    with app.app_context():
        user = user_factory(with_membership=True)
        user.neon_auth_user_id = "neon-user-1"
        db.session.commit()
        user_id = user.user_id
        membership = db.session.execute(db.select(TenantMembership)).scalar_one()
        membership_id = membership.id
        tenant_id = membership.tenant_id

    monkeypatch.setitem(client.application.config, "NEON_AUTH_ENABLED", True)
    monkeypatch.setitem(
        client.application.config, "NEON_AUTH_ISSUER", "https://auth.example"
    )
    monkeypatch.setitem(
        client.application.config, "NEON_AUTH_AUDIENCE", "autobox11"
    )
    with client.session_transaction() as current_session:
        current_session["sentinela"] = "estado-antigo"
        current_session["current_tenant_id"] = 999
        current_session["current_role"] = "owner"

    with patch(
        "app.services.auth_service.neon_auth.verify_token",
        return_value={
            "sub": "neon-user-1",
            "email": "admin@autobox11.local",
            "email_verified": True,
        },
    ):
        response = client.post(
            "/auth/neon-callback",
            json={"token": "jwt"},
            headers={"X-CSRF-Token": csrf_token(client)},
        )

    assert response.status_code == 200
    with client.session_transaction() as current_session:
        assert "sentinela" not in current_session
        assert current_session["user_id"] == user_id
        assert current_session["membership_id"] == membership_id
        assert current_session["current_tenant_id"] == tenant_id
        assert current_session["current_role"] == TenantMembership.ROLE_ADMIN
        assert current_session["auth_method"] == "neon_auth"


@pytest.mark.parametrize("suspend", ["membership", "tenant"])
def test_external_login_rejects_inactive_local_context(
    client, app, user_factory, monkeypatch, suspend
):
    with app.app_context():
        user = user_factory(with_membership=True)
        user.neon_auth_user_id = "neon-user-1"
        membership = db.session.execute(db.select(TenantMembership)).scalar_one()
        if suspend == "membership":
            membership.status = TenantMembership.STATUS_SUSPENDED
        else:
            membership.tenant.status = Tenant.STATUS_SUSPENDED
        db.session.commit()

    monkeypatch.setitem(client.application.config, "NEON_AUTH_ENABLED", True)
    monkeypatch.setitem(
        client.application.config, "NEON_AUTH_ISSUER", "https://auth.example"
    )
    monkeypatch.setitem(
        client.application.config, "NEON_AUTH_AUDIENCE", "autobox11"
    )
    with client.session_transaction() as current_session:
        current_session["user_id"] = 999
        current_session["current_tenant_id"] = 999
        current_session["current_role"] = "owner"

    with patch(
        "app.services.auth_service.neon_auth.verify_token",
        return_value={
            "sub": "neon-user-1",
            "email": "admin@autobox11.local",
            "email_verified": True,
        },
    ):
        response = client.post(
            "/auth/neon-callback",
            json={"token": "jwt"},
            headers={"X-CSRF-Token": csrf_token(client)},
        )

    assert response.status_code == 401
    with client.session_transaction() as current_session:
        assert "user_id" not in current_session
        assert "membership_id" not in current_session
        assert "current_tenant_id" not in current_session
        assert "current_role" not in current_session


def test_external_account_link_route_does_not_exist(client):
    token = csrf_token(client)
    assert client.post(
        "/auth/link-account",
        json={"neon_auth_user_id": "atacante"},
        headers={"X-CSRF-Token": token},
    ).status_code == 404


def test_dev_login_does_not_exist(client):
    assert client.get("/auth/dev-login").status_code == 404


def test_seed_admin_is_idempotent(app, runner, monkeypatch):
    monkeypatch.setenv("AUTOBOX_ADMIN_EMAIL", "  ADMIN@AUTOBOX11.LOCAL ")
    monkeypatch.setenv("AUTOBOX_ADMIN_PASSWORD", "SenhaDemo123!")

    first = runner.invoke(args=["seed-admin"])
    second = runner.invoke(args=["seed-admin"])

    assert first.exit_code == 0
    assert second.exit_code == 0
    assert "Administrador preparado para AutoBox 11: admin@autobox11.local" in second.output
    assert "SenhaDemo123!" not in first.output + second.output

    with app.app_context():
        assert db.session.scalar(db.select(db.func.count()).select_from(Tenant)) == 1
        assert db.session.scalar(db.select(db.func.count()).select_from(User)) == 1
        assert (
            db.session.scalar(db.select(db.func.count()).select_from(TenantMembership))
            == 1
        )
        membership = db.session.execute(db.select(TenantMembership)).scalar_one()
        assert membership.role == TenantMembership.ROLE_ADMIN
        assert membership.status == TenantMembership.STATUS_ACTIVE
        assert membership.is_default is True


def test_seed_admin_reuses_user_with_different_email_case(
    app, runner, monkeypatch
):
    with app.app_context():
        user = User(
            username="admin-legado",
            email="Admin@AutoBox11.Local",
            is_active=False,
        )
        db.session.add(user)
        db.session.commit()
        user_id = user.user_id

    monkeypatch.setenv("AUTOBOX_ADMIN_EMAIL", "admin@autobox11.local")
    monkeypatch.setenv("AUTOBOX_ADMIN_PASSWORD", "SenhaDemo123!")
    result = runner.invoke(args=["seed-admin"])

    assert result.exit_code == 0
    with app.app_context():
        users = db.session.execute(db.select(User)).scalars().all()
        assert len(users) == 1
        assert users[0].user_id == user_id
        assert users[0].email == "admin@autobox11.local"
        assert users[0].is_active is True


def test_seed_admin_rejects_ambiguous_case_insensitive_email(
    app, runner, monkeypatch
):
    with app.app_context():
        db.session.add_all(
            [
                User(
                    username="admin-um",
                    email="Admin@AutoBox11.Local",
                    is_active=True,
                ),
                User(
                    username="admin-dois",
                    email="admin@autobox11.local",
                    is_active=True,
                ),
            ]
        )
        db.session.commit()

    monkeypatch.setenv("AUTOBOX_ADMIN_EMAIL", "ADMIN@AUTOBOX11.LOCAL")
    monkeypatch.setenv("AUTOBOX_ADMIN_PASSWORD", "SenhaDemo123!")
    result = runner.invoke(args=["seed-admin"])

    assert result.exit_code != 0
    assert "mais de uma conta" in result.output
    assert "SenhaDemo123!" not in result.output
    with app.app_context():
        assert db.session.scalar(db.select(db.func.count()).select_from(User)) == 2
        assert db.session.scalar(db.select(db.func.count()).select_from(Tenant)) == 0


def test_seed_admin_makes_autobox_the_only_default_membership(
    app, runner, monkeypatch
):
    with app.app_context():
        tenant = Tenant(
            name="Oficina antiga",
            slug="oficina-antiga",
            business_type=Tenant.TYPE_AUTO_REPAIR,
            status=Tenant.STATUS_ACTIVE,
        )
        user = User(
            username="admin",
            email="admin@autobox11.local",
            is_active=True,
        )
        user.set_password("SenhaAnterior123!")
        db.session.add_all([tenant, user])
        db.session.flush()
        db.session.add(
            TenantMembership(
                user_id=user.user_id,
                tenant_id=tenant.tenant_id,
                role=TenantMembership.ROLE_ADMIN,
                is_default=True,
                status=TenantMembership.STATUS_ACTIVE,
            )
        )
        db.session.commit()

    monkeypatch.setenv("AUTOBOX_ADMIN_EMAIL", "admin@autobox11.local")
    monkeypatch.setenv("AUTOBOX_ADMIN_PASSWORD", "SenhaDemo123!")
    result = runner.invoke(args=["seed-admin"])

    assert result.exit_code == 0
    with app.app_context():
        defaults = db.session.execute(
            db.select(TenantMembership).where(
                TenantMembership.is_default.is_(True)
            )
        ).scalars().all()
        assert len(defaults) == 1
        assert defaults[0].tenant.slug == "autobox-11"


def test_seed_admin_reactivates_existing_autobox_membership(
    app, runner, monkeypatch
):
    with app.app_context():
        tenant = Tenant(
            name="AutoBox antiga",
            slug="autobox-11",
            business_type=Tenant.TYPE_PARTS_SELLER,
            status=Tenant.STATUS_SUSPENDED,
        )
        user = User(
            username="admin",
            email="admin@autobox11.local",
            is_active=False,
        )
        user.set_password("SenhaAnterior123!")
        db.session.add_all([tenant, user])
        db.session.flush()
        membership = TenantMembership(
            user_id=user.user_id,
            tenant_id=tenant.tenant_id,
            role=TenantMembership.ROLE_VIEWER,
            is_default=False,
            status=TenantMembership.STATUS_SUSPENDED,
        )
        db.session.add(membership)
        db.session.commit()
        membership_id = membership.id

    monkeypatch.setenv("AUTOBOX_ADMIN_EMAIL", "admin@autobox11.local")
    monkeypatch.setenv("AUTOBOX_ADMIN_PASSWORD", "SenhaDemo123!")
    result = runner.invoke(args=["seed-admin"])

    assert result.exit_code == 0
    with app.app_context():
        membership = db.session.get(TenantMembership, membership_id)
        assert membership.role == TenantMembership.ROLE_ADMIN
        assert membership.status == TenantMembership.STATUS_ACTIVE
        assert membership.is_default is True
        assert membership.tenant.status == Tenant.STATUS_ACTIVE
        assert membership.tenant.name == "AutoBox 11"


@pytest.mark.parametrize(
    ("email", "password", "message"),
    [
        (None, "SenhaDemo123!", "AUTOBOX_ADMIN_EMAIL"),
        ("admin@autobox11.local", None, "AUTOBOX_ADMIN_PASSWORD"),
        (
            "admin@autobox11.local",
            "curta",
            "Use uma senha com pelo menos 12 caracteres",
        ),
    ],
)
def test_seed_admin_rejects_missing_or_short_credentials(
    runner, monkeypatch, email, password, message
):
    if email is None:
        monkeypatch.delenv("AUTOBOX_ADMIN_EMAIL", raising=False)
    else:
        monkeypatch.setenv("AUTOBOX_ADMIN_EMAIL", email)
    if password is None:
        monkeypatch.delenv("AUTOBOX_ADMIN_PASSWORD", raising=False)
    else:
        monkeypatch.setenv("AUTOBOX_ADMIN_PASSWORD", password)

    result = runner.invoke(args=["seed-admin"])

    assert result.exit_code != 0
    assert message in result.output
