"""Integration coverage for Work Orders, Pix payments and daily report (OP Task 4)."""
from datetime import datetime
from decimal import Decimal
from zoneinfo import ZoneInfo

import pytest

from app.extensions import db
from app.models.customer import Customer
from app.models.estimate import Estimate, EstimateItem
from app.models.payment import Payment, Receipt
from app.models.vehicle import Vehicle
from app.models.work_order import WorkOrder, WorkOrderStatusHistory
from app.services.estimate_service import EstimateService
from app.services.work_order_service import WorkOrderService
from app.services.payment_service import PaymentService
from app.services.report_service import ReportService


pytestmark = [pytest.mark.integration]

VALID_CPF = "52998224725"
TZ_SP = ZoneInfo("America/Sao_Paulo")


def _set_csrf(client, token="token-csrf-os"):
    with client.session_transaction() as sess:
        sess["csrf_token"] = token
    return token


def _tenant_id(client):
    with client.session_transaction() as sess:
        return sess["current_tenant_id"]


def _seed_customer_vehicle(app, tenant_id):
    from flask import g

    with app.test_request_context():
        g.current_tenant_id = tenant_id
        customer = Customer(
            person_type="pf",
            first_name="Diego",
            family_name="Souza",
            email="diego.souza@example.com",
            phone="51977776666",
            whatsapp="51977776666",
            document=VALID_CPF,
        )
        customer.save()
        vehicle = Vehicle(
            customer_id=customer.customer_id,
            plate="XYZ9A87",
            make="VW",
            model="Gol",
            year=2019,
            color="Prata",
            mileage=54000,
        )
        vehicle.save()
        return customer.customer_id, vehicle.vehicle_id


def _approved_estimate(app, tenant_id, customer_id, vehicle_id):
    from flask import g

    with app.test_request_context():
        g.current_tenant_id = tenant_id
        svc = EstimateService()
        estimate = svc.create_estimate(
            customer_id=customer_id,
            vehicle_id=vehicle_id,
            complaint="Motor falhando em marcha lenta",
            diagnosis="Velas gastas",
            items=[
                {
                    "item_type": "labor",
                    "description": "Troca de velas",
                    "quantity": "1",
                    "unit_price": "150,00",
                    "discount": "0",
                },
                {
                    "item_type": "part",
                    "description": "Jogo de velas NGK",
                    "quantity": "1",
                    "unit_price": "120,00",
                    "discount": "20,00",
                },
            ],
        )
        for item in estimate.items:
            item.approval_status = EstimateItem.APPROVAL_APPROVED
        estimate.status = Estimate.STATUS_APPROVED
        db.session.commit()
        return estimate.estimate_id


def test_convert_approved_estimate_copies_items_and_marks_converted(
    reception_client, app
):
    tenant_id = _tenant_id(reception_client)
    with app.app_context():
        customer_id, vehicle_id = _seed_customer_vehicle(app, tenant_id)
        estimate_id = _approved_estimate(app, tenant_id, customer_id, vehicle_id)

    token = _set_csrf(reception_client)
    response = reception_client.post(
        f"/estimates/{estimate_id}/converter-os",
        data={"csrf_token": token},
        follow_redirects=False,
    )
    assert response.status_code in (302, 303)
    location = response.headers["Location"]
    assert "/ordens/" in location
    work_order_id = int(location.rstrip("/").split("/")[-1])

    with app.app_context():
        estimate = db.session.get(Estimate, estimate_id)
        wo = db.session.get(WorkOrder, work_order_id)
        assert estimate.status == Estimate.STATUS_CONVERTED
        assert wo is not None
        assert wo.status == WorkOrder.STATUS_APPROVED
        assert len(wo.items) == 2
        assert wo.total_amount == Decimal("250.00")
        assert wo.estimate_id == estimate_id


def test_status_transitions_to_ready_and_delivered(reception_client, app):
    tenant_id = _tenant_id(reception_client)
    from flask import g

    with app.app_context():
        customer_id, vehicle_id = _seed_customer_vehicle(app, tenant_id)
        estimate_id = _approved_estimate(app, tenant_id, customer_id, vehicle_id)
        with app.test_request_context():
            g.current_tenant_id = tenant_id
            wo = WorkOrderService().convert_from_estimate(estimate_id)
            work_order_id = wo.work_order_id

    token = _set_csrf(reception_client)
    for status in (
        WorkOrder.STATUS_IN_PROGRESS,
        WorkOrder.STATUS_COMPLETED,
        WorkOrder.STATUS_DELIVERED,
    ):
        response = reception_client.post(
            f"/ordens/{work_order_id}/status",
            data={"csrf_token": token, "status": status},
            follow_redirects=False,
        )
        assert response.status_code in (302, 303), status

    with app.app_context():
        wo = db.session.get(WorkOrder, work_order_id)
        assert wo.status == WorkOrder.STATUS_DELIVERED
        history = (
            db.session.execute(
                db.select(WorkOrderStatusHistory).where(
                    WorkOrderStatusHistory.work_order_id == work_order_id
                )
            )
            .scalars()
            .all()
        )
        assert len(history) >= 3


def test_invalid_status_transition_rejected(reception_client, app):
    tenant_id = _tenant_id(reception_client)
    from flask import g

    with app.app_context():
        customer_id, vehicle_id = _seed_customer_vehicle(app, tenant_id)
        estimate_id = _approved_estimate(app, tenant_id, customer_id, vehicle_id)
        with app.test_request_context():
            g.current_tenant_id = tenant_id
            wo = WorkOrderService().convert_from_estimate(estimate_id)
            work_order_id = wo.work_order_id

    token = _set_csrf(reception_client)
    response = reception_client.post(
        f"/ordens/{work_order_id}/status",
        data={"csrf_token": token, "status": WorkOrder.STATUS_DELIVERED},
        follow_redirects=False,
    )
    assert response.status_code in (302, 303, 400)

    with app.app_context():
        wo = db.session.get(WorkOrder, work_order_id)
        assert wo.status == WorkOrder.STATUS_APPROVED


def test_partial_pix_payment_and_balance(reception_client, app):
    tenant_id = _tenant_id(reception_client)
    from flask import g

    with app.app_context():
        customer_id, vehicle_id = _seed_customer_vehicle(app, tenant_id)
        estimate_id = _approved_estimate(app, tenant_id, customer_id, vehicle_id)
        with app.test_request_context():
            g.current_tenant_id = tenant_id
            wo = WorkOrderService().convert_from_estimate(estimate_id)
            work_order_id = wo.work_order_id

    token = _set_csrf(reception_client)
    response = reception_client.post(
        f"/ordens/{work_order_id}/pagamentos",
        data={
            "csrf_token": token,
            "amount": "100,00",
            "method": Payment.METHOD_PIX,
            "notes": "Entrada Pix",
        },
        follow_redirects=False,
    )
    assert response.status_code in (302, 303)

    with app.app_context():
        from flask import g as flask_g

        with app.test_request_context():
            flask_g.current_tenant_id = tenant_id
            wo = WorkOrder.find_by_id(work_order_id)
            assert wo.amount_paid == Decimal("100.00")
            assert wo.balance_due == Decimal("150.00")
            payments = Payment.find_all()
            assert len(payments) == 1
            assert payments[0].method == Payment.METHOD_PIX
            assert payments[0].receipt is not None
            assert "AutoBox 11" in (payments[0].receipt.body_text or "")


def test_daily_report_sums_confirmed_payments(reception_client, app):
    tenant_id = _tenant_id(reception_client)
    from flask import g

    with app.app_context():
        customer_id, vehicle_id = _seed_customer_vehicle(app, tenant_id)
        estimate_id = _approved_estimate(app, tenant_id, customer_id, vehicle_id)
        with app.test_request_context():
            g.current_tenant_id = tenant_id
            wo = WorkOrderService().convert_from_estimate(estimate_id)
            PaymentService().register_payment(
                work_order_id=wo.work_order_id,
                amount=Decimal("80.00"),
                method=Payment.METHOD_PIX,
            )
            PaymentService().register_payment(
                work_order_id=wo.work_order_id,
                amount=Decimal("20.00"),
                method=Payment.METHOD_CASH,
            )
            report = ReportService().daily_cash_report()
            assert report["total_received"] == Decimal("100.00")
            assert report["by_method"][Payment.METHOD_PIX] == Decimal("80.00")
            assert report["by_method"][Payment.METHOD_CASH] == Decimal("20.00")
            assert report["timezone"] == "America/Sao_Paulo"
            assert "não substitui" in report["disclaimer"].lower()

    response = reception_client.get("/relatorios/dia")
    assert response.status_code == 200
    body = response.get_data(as_text=True)
    assert "Relatório do dia" in body
    assert "AutoBox 11" in body
    assert "Powered by Turnfy" in body
    assert "R$" in body


def test_work_order_tenant_isolation(app, reception_client):
    from flask import g
    from app.models.tenant import Tenant
    from app.models.base import TenantContextError

    tenant_id = _tenant_id(reception_client)
    with app.app_context():
        other = Tenant(
            name="Outra Oficina",
            slug="outra-oficina-os",
            business_type=Tenant.TYPE_AUTO_REPAIR,
            status=Tenant.STATUS_ACTIVE,
        )
        db.session.add(other)
        db.session.flush()

        customer_id, vehicle_id = _seed_customer_vehicle(app, tenant_id)
        estimate_id = _approved_estimate(app, tenant_id, customer_id, vehicle_id)
        with app.test_request_context():
            g.current_tenant_id = tenant_id
            wo = WorkOrderService().convert_from_estimate(estimate_id)
            work_order_id = wo.work_order_id

        with app.test_request_context():
            g.current_tenant_id = other.tenant_id
            assert WorkOrder.find_by_id(work_order_id) is None
            with pytest.raises(TenantContextError):
                g.current_tenant_id = None
                WorkOrder.find_all()


def test_customer_history_includes_work_orders(reception_client, app):
    tenant_id = _tenant_id(reception_client)
    from flask import g

    with app.app_context():
        customer_id, vehicle_id = _seed_customer_vehicle(app, tenant_id)
        estimate_id = _approved_estimate(app, tenant_id, customer_id, vehicle_id)
        with app.test_request_context():
            g.current_tenant_id = tenant_id
            WorkOrderService().convert_from_estimate(estimate_id)

    response = reception_client.get(f"/customers/{customer_id}")
    assert response.status_code == 200
    body = response.get_data(as_text=True)
    assert "Ordem" in body or "OS" in body or "ordens" in body.lower()


def test_checklist_entry_and_exit(reception_client, app):
    tenant_id = _tenant_id(reception_client)
    from flask import g

    with app.app_context():
        customer_id, vehicle_id = _seed_customer_vehicle(app, tenant_id)
        estimate_id = _approved_estimate(app, tenant_id, customer_id, vehicle_id)
        with app.test_request_context():
            g.current_tenant_id = tenant_id
            wo = WorkOrderService().convert_from_estimate(estimate_id)
            work_order_id = wo.work_order_id

    token = _set_csrf(reception_client)
    response = reception_client.post(
        f"/ordens/{work_order_id}/checklist",
        data={
            "csrf_token": token,
            "phase": "entry",
            "mileage": "54010",
            "fuel_level": "meio",
            "damages_notes": "Arranhão no para-choque",
            "belongings_notes": "Cabo USB no console",
        },
        follow_redirects=False,
    )
    assert response.status_code in (302, 303)

    with app.app_context():
        from flask import g as flask_g

        with app.test_request_context():
            flask_g.current_tenant_id = tenant_id
            wo = WorkOrder.find_by_id(work_order_id)
            entry = next(c for c in wo.checklists if c.phase == "entry")
            assert entry.mileage == 54010
            assert "Arranhão" in entry.damages_notes


def test_demo_seed_creates_roles_and_sample_data(app, monkeypatch):
    monkeypatch.setenv("DEMO_SEED_ENABLED", "true")
    monkeypatch.setenv("AUTOBOX_ADMIN_EMAIL", "admin-demo@autobox11.local")
    monkeypatch.setenv("AUTOBOX_ADMIN_PASSWORD", "SenhaAdminDemo!123")
    monkeypatch.setenv("AUTOBOX_RECEPTION_EMAIL", "recepcao-demo@autobox11.local")
    monkeypatch.setenv("AUTOBOX_RECEPTION_PASSWORD", "SenhaRecepcaoDemo!123")
    monkeypatch.setenv("AUTOBOX_MECHANIC_EMAIL", "mecanico-demo@autobox11.local")
    monkeypatch.setenv("AUTOBOX_MECHANIC_PASSWORD", "SenhaMecanicoDemo!123")

    from app.commands import seed_demo_data
    from app.models.tenant import Tenant
    from app.models.tenant_membership import TenantMembership
    from app.models.user import User

    with app.app_context():
        result = seed_demo_data()
        assert result["tenant_slug"] == "autobox-11-demo"
        tenant = Tenant.find_by_slug("autobox-11-demo")
        assert tenant is not None
        assert "demonstração" in tenant.name.lower() or "demo" in tenant.name.lower()

        emails = {
            "admin-demo@autobox11.local",
            "recepcao-demo@autobox11.local",
            "mecanico-demo@autobox11.local",
        }
        users = (
            db.session.execute(db.select(User).where(User.email.in_(emails)))
            .scalars()
            .all()
        )
        assert len(users) == 3
        roles = {
            m.role
            for m in db.session.execute(
                db.select(TenantMembership).where(
                    TenantMembership.tenant_id == tenant.tenant_id
                )
            ).scalars()
        }
        assert TenantMembership.ROLE_ADMIN in roles
        assert TenantMembership.ROLE_RECEPTION in roles
        assert TenantMembership.ROLE_TECHNICIAN in roles

        # Idempotent second run
        seed_demo_data()
        assert (
            db.session.execute(
                db.select(db.func.count())
                .select_from(Tenant)
                .where(Tenant.slug == "autobox-11-demo")
            ).scalar()
            == 1
        )


def test_full_flow_criteria_branding_on_work_order_pages(reception_client, app):
    """Criteria 6–10 surface branding and operational pages."""
    tenant_id = _tenant_id(reception_client)
    from flask import g

    with app.app_context():
        customer_id, vehicle_id = _seed_customer_vehicle(app, tenant_id)
        estimate_id = _approved_estimate(app, tenant_id, customer_id, vehicle_id)
        with app.test_request_context():
            g.current_tenant_id = tenant_id
            wo = WorkOrderService().convert_from_estimate(estimate_id)
            work_order_id = wo.work_order_id

    list_resp = reception_client.get("/ordens")
    assert list_resp.status_code == 200
    list_body = list_resp.get_data(as_text=True)
    assert "AutoBox 11" in list_body
    assert "Powered by Turnfy" in list_body

    detail = reception_client.get(f"/ordens/{work_order_id}")
    assert detail.status_code == 200
    detail_body = detail.get_data(as_text=True)
    assert "Ordem de serviço" in detail_body or "OS #" in detail_body
    assert "Pix" in detail_body or "pix" in detail_body.lower()
