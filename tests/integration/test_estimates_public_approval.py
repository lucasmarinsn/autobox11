"""Integration coverage for estimates and public approval (operational core Task 3)."""
from datetime import datetime, timedelta
from decimal import Decimal
from urllib.parse import parse_qs, unquote, urlparse

import pytest

from app.extensions import db
from app.models.customer import Customer
from app.models.estimate import Estimate, EstimateDecision, EstimateItem
from app.models.tenant import Tenant
from app.models.vehicle import Vehicle
from app.services.estimate_service import EstimateService


pytestmark = [pytest.mark.integration]


VALID_CPF = "52998224725"


def _set_csrf(client, token="token-csrf-orcamento"):
    with client.session_transaction() as sess:
        sess["csrf_token"] = token
    return token


def _reception_tenant_id(client):
    with client.session_transaction() as sess:
        return sess["current_tenant_id"]


def _seed_customer_vehicle(app, tenant_id):
    """Create customer+vehicle under explicit tenant context."""
    from flask import g

    with app.test_request_context():
        g.current_tenant_id = tenant_id

        customer = Customer(
            person_type="pf",
            first_name="Carla",
            family_name="Mendes",
            email="carla.mendes@example.com",
            phone="51988887777",
            whatsapp="51988887777",
            document=VALID_CPF,
        )
        customer.save()
        vehicle = Vehicle(
            customer_id=customer.customer_id,
            plate="ABC1D23",
            make="Fiat",
            model="Argo",
            year=2021,
            color="Branco",
            mileage=32000,
        )
        vehicle.save()
        return customer.customer_id, vehicle.vehicle_id


def _create_estimate_via_http(client, customer_id, vehicle_id):
    token = _set_csrf(client)
    response = client.post(
        "/estimates",
        data={
            "csrf_token": token,
            "customer_id": customer_id,
            "vehicle_id": vehicle_id,
            "complaint": "Barulho no freio dianteiro",
            "diagnosis": "Pastilhas gastas",
            "valid_days": "7",
            "item_type": ["labor", "part"],
            "item_description": ["Troca de pastilhas", "Jogo de pastilhas"],
            "item_quantity": ["1", "1"],
            "item_unit_price": ["180,00", "220,50"],
            "item_discount": ["0", "20,50"],
            "item_estimated_cost": ["60,00", "150,00"],
        },
        follow_redirects=False,
    )
    assert response.status_code in (302, 303)
    location = response.headers["Location"]
    estimate_id = int(location.rstrip("/").split("/")[-1])
    return estimate_id, token


def test_reception_creates_estimate_with_server_totals(reception_client, app):
    with app.app_context():
        customer_id, vehicle_id = _seed_customer_vehicle(
            app, _reception_tenant_id(reception_client)
        )

    estimate_id, _ = _create_estimate_via_http(
        reception_client, customer_id, vehicle_id
    )

    with app.app_context():
        estimate = db.session.get(Estimate, estimate_id)
        assert estimate is not None
        assert estimate.status == Estimate.STATUS_AWAITING_ASSESSMENT
        assert estimate.complaint == "Barulho no freio dianteiro"
        assert len(estimate.items) == 2
        # 180 + (220.50 - 20.50) = 380.00
        assert estimate.total_amount == Decimal("380.00")


def test_publish_creates_high_entropy_token_hashed_not_stored_plain(
    reception_client, app
):
    with app.app_context():
        customer_id, vehicle_id = _seed_customer_vehicle(
            app, _reception_tenant_id(reception_client)
        )

    estimate_id, token = _create_estimate_via_http(
        reception_client, customer_id, vehicle_id
    )
    response = reception_client.post(
        f"/estimates/{estimate_id}/publish",
        data={"csrf_token": token},
        follow_redirects=False,
    )
    assert response.status_code in (302, 303)

    with app.app_context():
        estimate = db.session.get(Estimate, estimate_id)
        assert estimate.status == Estimate.STATUS_AWAITING_APPROVAL
        assert estimate.public_token_hash
        assert len(estimate.public_token_hash) == 64
        assert estimate.public_token_expires_at is not None
        assert estimate.public_token_revoked_at is None

    detail = reception_client.get(f"/estimates/{estimate_id}")
    body = detail.get_data(as_text=True)
    assert "/orcamento/" in body
    # Raw hash must never appear in UI
    with app.app_context():
        estimate = db.session.get(Estimate, estimate_id)
        assert estimate.public_token_hash not in body


def test_public_page_fail_closed_for_invalid_expired_revoked(reception_client, app, client):
    with app.app_context():
        customer_id, vehicle_id = _seed_customer_vehicle(
            app, _reception_tenant_id(reception_client)
        )

    estimate_id, csrf = _create_estimate_via_http(
        reception_client, customer_id, vehicle_id
    )
    reception_client.post(
        f"/estimates/{estimate_id}/publish",
        data={"csrf_token": csrf},
        follow_redirects=True,
    )
    detail = reception_client.get(f"/estimates/{estimate_id}")
    detail_body = detail.get_data(as_text=True)
    start = detail_body.index("/orcamento/")
    # Prefer absolute URL capture then normalize to path
    chunk = detail_body[start:]
    end_candidates = [chunk.find(c) for c in ('"', "<", " ") if chunk.find(c) != -1]
    end = min(end_candidates) if end_candidates else len(chunk)
    public_path = chunk[:end]
    if public_path.startswith("http"):
        public_path = urlparse(public_path).path
    raw_token = public_path.split("/orcamento/")[1]

    ok = client.get(public_path)
    assert ok.status_code == 200
    assert "Barulho no freio" in ok.get_data(as_text=True)
    assert "AutoBox 11" in ok.get_data(as_text=True)

    bad = client.get("/orcamento/token-inexistente-xyz")
    assert bad.status_code == 404
    assert "Barulho" not in bad.get_data(as_text=True)
    assert "pastilhas" not in bad.get_data(as_text=True).lower()

    with app.app_context():
        estimate = db.session.get(Estimate, estimate_id)
        estimate.public_token_expires_at = datetime.utcnow() - timedelta(hours=1)
        db.session.commit()

    expired = client.get(public_path)
    assert expired.status_code == 404
    assert "Barulho" not in expired.get_data(as_text=True)

    with app.app_context():
        estimate = db.session.get(Estimate, estimate_id)
        estimate.public_token_expires_at = datetime.utcnow() + timedelta(days=7)
        estimate.public_token_revoked_at = datetime.utcnow()
        db.session.commit()

    revoked = client.get(public_path)
    assert revoked.status_code == 404
    assert raw_token  # sanity: token was captured


def test_public_item_approval_is_idempotent_and_audited(reception_client, app, client):
    with app.app_context():
        customer_id, vehicle_id = _seed_customer_vehicle(
            app, _reception_tenant_id(reception_client)
        )

    estimate_id, csrf = _create_estimate_via_http(
        reception_client, customer_id, vehicle_id
    )
    reception_client.post(
        f"/estimates/{estimate_id}/publish",
        data={"csrf_token": csrf},
        follow_redirects=False,
    )

    with app.app_context():
        service = EstimateService()
        estimate = db.session.get(Estimate, estimate_id)
        raw = service.issue_public_token(estimate)
        public_path = f"/orcamento/{raw}"

    page = client.get(public_path)
    assert page.status_code == 200
    public_csrf = _set_csrf(client, "public-csrf-orcamento")

    with app.app_context():
        items = (
            db.session.execute(
                db.select(EstimateItem).where(EstimateItem.estimate_id == estimate_id)
            )
            .scalars()
            .all()
        )
        item_ids = [i.estimate_item_id for i in items]

    decide = client.post(
        public_path,
        data={
            "csrf_token": public_csrf,
            f"decision_{item_ids[0]}": "approved",
            f"decision_{item_ids[1]}": "rejected",
        },
        follow_redirects=True,
        environ_base={"REMOTE_ADDR": "203.0.113.77"},
        headers={"User-Agent": "Mozilla/5.0 TestAgent/" + ("x" * 200)},
    )
    assert decide.status_code == 200
    body_lower = decide.get_data(as_text=True).lower()
    assert "decisão registrada" in body_lower or "aprov" in body_lower

    with app.app_context():
        estimate = db.session.get(Estimate, estimate_id)
        assert estimate.status == Estimate.STATUS_APPROVED
        statuses = {i.approval_status for i in estimate.items}
        assert EstimateItem.APPROVAL_APPROVED in statuses
        assert EstimateItem.APPROVAL_REJECTED in statuses
        decisions = (
            db.session.execute(
                db.select(EstimateDecision).where(
                    EstimateDecision.estimate_id == estimate_id
                )
            )
            .scalars()
            .all()
        )
        assert len(decisions) == 1
        decision = decisions[0]
        assert "203.0.113" in (decision.ip_truncated or "")
        assert len(decision.user_agent or "") <= 120

    # Idempotent second POST
    again = client.post(
        public_path,
        data={
            "csrf_token": public_csrf,
            f"decision_{item_ids[0]}": "rejected",
            f"decision_{item_ids[1]}": "approved",
        },
        follow_redirects=True,
    )
    assert again.status_code == 200
    with app.app_context():
        count = db.session.execute(
            db.select(db.func.count())
            .select_from(EstimateDecision)
            .where(EstimateDecision.estimate_id == estimate_id)
        ).scalar()
        assert count == 1
        estimate = db.session.get(Estimate, estimate_id)
        approved = [
            i
            for i in estimate.items
            if i.approval_status == EstimateItem.APPROVAL_APPROVED
        ]
        assert len(approved) == 1
        assert approved[0].estimate_item_id == item_ids[0]


def test_whatsapp_message_contains_public_link(reception_client, app):
    with app.app_context():
        customer_id, vehicle_id = _seed_customer_vehicle(
            app, _reception_tenant_id(reception_client)
        )

    estimate_id, csrf = _create_estimate_via_http(
        reception_client, customer_id, vehicle_id
    )
    reception_client.post(
        f"/estimates/{estimate_id}/publish",
        data={"csrf_token": csrf},
        follow_redirects=False,
    )

    with app.app_context():
        estimate = db.session.get(Estimate, estimate_id)
        service = EstimateService()
        raw = service.issue_public_token(estimate)
        url = service.build_whatsapp_url(estimate, raw_token=raw)
        assert url.startswith("https://wa.me/51988887777")
        parsed = urlparse(url)
        text = unquote(parse_qs(parsed.query)["text"][0])
        assert "AutoBox 11" in text
        assert f"/orcamento/{raw}" in text
        assert "orçamento" in text.lower() or "orcamento" in text.lower()


def test_print_page_uses_autobox_identity(reception_client, app, client):
    with app.app_context():
        customer_id, vehicle_id = _seed_customer_vehicle(
            app, _reception_tenant_id(reception_client)
        )

    estimate_id, csrf = _create_estimate_via_http(
        reception_client, customer_id, vehicle_id
    )
    reception_client.post(
        f"/estimates/{estimate_id}/publish",
        data={"csrf_token": csrf},
        follow_redirects=False,
    )
    with app.app_context():
        estimate = db.session.get(Estimate, estimate_id)
        raw = EstimateService().issue_public_token(estimate)

    printed = client.get(f"/orcamento/{raw}/imprimir")
    assert printed.status_code == 200
    body = printed.get_data(as_text=True)
    assert "AutoBox 11" in body
    assert "Turnfy Hub" not in body
    assert "SyncChain" not in body
    assert "R$" in body


def test_estimate_tenant_isolation(app, reception_client):
    with app.app_context():
        customer_id, vehicle_id = _seed_customer_vehicle(
            app, _reception_tenant_id(reception_client)
        )

    estimate_id, csrf = _create_estimate_via_http(
        reception_client, customer_id, vehicle_id
    )

    with app.app_context():
        other = Tenant(
            name="Oficina Beta",
            slug="oficina-beta",
            business_type=Tenant.TYPE_AUTO_REPAIR,
            status=Tenant.STATUS_ACTIVE,
        )
        db.session.add(other)
        db.session.commit()
        other_id = other.tenant_id

        from flask import g

        with app.test_request_context():
            g.current_tenant_id = other_id
            leaked = Estimate.find_by_id(estimate_id)
            assert leaked is None


def test_viewer_cannot_create_estimate(app):
    from app.models.tenant_membership import TenantMembership
    from tests.conftest import _client_with_membership, _persist_role_member

    info = _persist_role_member(
        app,
        role=TenantMembership.ROLE_VIEWER,
        username="viewer_est",
        email="viewer_est@example.com",
    )
    viewer = _client_with_membership(app, info)
    token = _set_csrf(viewer)
    response = viewer.post(
        "/estimates",
        data={
            "csrf_token": token,
            "customer_id": 1,
            "vehicle_id": 1,
            "complaint": "x",
            "diagnosis": "y",
            "valid_days": "7",
        },
        follow_redirects=False,
    )
    assert response.status_code == 403
