"""Integração: autenticação, permissões e CSRF nas rotas existentes."""
from unittest.mock import patch

import pytest

from app.utils import security as security_module
from app.utils.security import CSRFProtection


def _set_csrf(client, token="token-de-teste"):
    with client.session_transaction() as sess:
        sess["csrf_token"] = token
    return token


@pytest.mark.integration
@pytest.mark.security
def test_customers_require_login(client):
    assert client.get("/customers").status_code == 302
    assert client.get("/api/customers/1").status_code in (401, 302)


@pytest.mark.integration
@pytest.mark.security
def test_post_without_csrf_is_rejected(admin_client):
    response = admin_client.post("/customers", data={"family_name": "Teste"})
    assert response.status_code == 403


@pytest.mark.integration
@pytest.mark.security
def test_technician_cannot_open_reports(technician_client):
    assert technician_client.get("/administrator/reports").status_code == 403


@pytest.mark.integration
@pytest.mark.security
def test_get_logout_does_not_clear_session(admin_client):
    response = admin_client.get("/logout")
    assert response.status_code in (302, 303, 405)
    with admin_client.session_transaction() as sess:
        assert sess.get("logged_in") is True


@pytest.mark.integration
@pytest.mark.security
def test_post_auth_logout_clears_session(admin_client):
    token = _set_csrf(admin_client)
    response = admin_client.post(
        "/auth/logout",
        data={"csrf_token": token},
        follow_redirects=False,
    )
    assert response.status_code in (200, 302, 303)
    with admin_client.session_transaction() as sess:
        assert sess.get("logged_in") is not True


@pytest.mark.integration
@pytest.mark.security
def test_neon_auth_js_sends_csrf_header():
    from pathlib import Path

    root = Path(__file__).resolve().parents[2]
    neon_js = (root / "app" / "static" / "js" / "neon-auth.js").read_text(encoding="utf-8")
    oauth_html = (
        root / "app" / "templates" / "auth" / "oauth_completing.html"
    ).read_text(encoding="utf-8")
    layout = (root / "app" / "templates" / "base" / "layout.html").read_text(
        encoding="utf-8"
    )

    assert 'name="csrf-token"' in layout
    assert "getCsrfToken" in neon_js
    assert "X-CSRF-Token" in neon_js
    assert "flaskJsonHeaders" in neon_js
    assert "X-CSRF-Token" in oauth_html or "flaskJsonHeaders" in oauth_html


@pytest.mark.integration
@pytest.mark.security
def test_login_without_csrf_is_rejected(client):
    response = client.post(
        "/auth/login",
        data={"email": "a@b.com", "password": "SenhaDemo123!"},
    )
    assert response.status_code == 403


@pytest.mark.integration
@pytest.mark.security
def test_login_with_valid_csrf_reaches_auth(client, app):
    token = _set_csrf(client)
    response = client.post(
        "/auth/login",
        data={
            "email": "inexistente@example.com",
            "password": "SenhaDemo123!",
            "csrf_token": token,
        },
    )
    assert response.status_code == 401


@pytest.mark.integration
@pytest.mark.security
def test_post_with_valid_csrf_is_accepted_by_guard(admin_client, app):
    token = _set_csrf(admin_client)
    with patch("app.views.main.customer_service") as mock_cs:
        mock_cs.create_customer.return_value = (True, [], type("C", (), {"full_name": "A B"})())
        with patch("app.views.main.validate_customer_data") as mock_val:
            mock_val.return_value.is_valid = True
            mock_val.return_value.get_errors.return_value = []
            response = admin_client.post(
                "/customers",
                data={
                    "first_name": "Ana",
                    "family_name": "Silva",
                    "email": "ana@example.com",
                    "phone": "11999999999",
                    "csrf_token": token,
                },
            )
    assert response.status_code in (200, 302)


@pytest.mark.integration
@pytest.mark.security
def test_json_api_accepts_csrf_header(admin_client):
    token = _set_csrf(admin_client)
    with patch("app.views.main.customer_service") as mock_cs:
        mock_cs.get_customer_by_id.return_value = None
        response = admin_client.post(
            "/customers",
            json={"family_name": "API"},
            headers={"X-CSRF-Token": token},
        )
    # Sem form fields válidos ainda passa o CSRF (não 403)
    assert response.status_code != 403


@pytest.mark.integration
@pytest.mark.security
def test_stripe_webhook_without_signature_is_rejected(client):
    response = client.post(
        "/billing/webhook",
        data=b'{"type":"ping"}',
        content_type="application/json",
    )
    assert response.status_code in (400, 403)


@pytest.mark.integration
@pytest.mark.security
def test_stripe_webhook_with_signature_skips_csrf(client):
    with patch(
        "app.views.billing.stripe_service.handle_webhook",
        return_value=(True, "Handled ping"),
    ) as handle:
        response = client.post(
            "/billing/webhook",
            data=b'{"type":"ping"}',
            content_type="application/json",
            headers={"Stripe-Signature": "t=1,v1=assinatura"},
        )
    assert response.status_code == 200
    handle.assert_called_once()


@pytest.mark.integration
@pytest.mark.security
@pytest.mark.parametrize(
    "path,permission_denied_for_tech",
    [
        ("/customers", True),
        ("/administrator/customers", True),
        ("/administrator/services", True),
        ("/administrator/parts", True),
        ("/administrator/inventory", True),
        ("/administrator/billing", True),
        ("/administrator/reports", True),  # technician sem view_reports
        ("/administrator/team", True),
        ("/administrator/settings", True),
        ("/technician/current-jobs", False),
        ("/technician/dashboard", False),
    ],
)
def test_protected_routes_permissions(
    technician_client, admin_client, path, permission_denied_for_tech
):
    if permission_denied_for_tech:
        assert technician_client.get(path).status_code == 403
    else:
        assert technician_client.get(path).status_code in (200, 302, 404)

    # Admin/owner deve passar o gate de permissão (pode falhar depois por dados)
    assert admin_client.get(path).status_code != 403


@pytest.mark.integration
@pytest.mark.security
def test_csrf_exempt_decorator_marks_view():
    csrf_exempt = getattr(security_module, "csrf_exempt", None)
    assert csrf_exempt is not None, "csrf_exempt ainda não implementado"

    @csrf_exempt
    def sample():
        return "ok"

    assert getattr(sample, "_csrf_exempt", False) is True


@pytest.mark.integration
@pytest.mark.security
def test_protect_request_rejects_missing_token(app):
    from werkzeug.exceptions import Forbidden

    protect = getattr(CSRFProtection, "protect_request", None)
    assert protect is not None, "protect_request ainda não implementado"

    with app.test_request_context("/customers", method="POST", data={}):
        with pytest.raises(Forbidden):
            protect()
