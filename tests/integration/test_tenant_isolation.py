"""Integration coverage for fail-closed tenant isolation and authorization."""
from datetime import date
from decimal import Decimal

import pytest
from flask import g, session
from werkzeug.exceptions import Forbidden

from app.extensions import db
from app.middleware.tenant import clear_tenant_session
from app.models.base import TenantContextError
from app.models.customer import Customer
from app.models.inventory import Inventory, InventoryTransaction
from app.models.job import Job, JobService, JobPart
from app.models.part import Part
from app.models.service import Service
from app.models.subscription import Subscription
from app.models.tenant import Tenant
from app.models.tenant_membership import TenantMembership
from app.models.user import User
from app.services.billing_service import BillingService
from app.utils.decorators import login_required, permission_required, tenant_required


pytestmark = [pytest.mark.integration, pytest.mark.security]


def create_tenant(name, status=Tenant.STATUS_ACTIVE):
    tenant = Tenant(
        name=name,
        slug=name.lower().replace(" ", "-"),
        business_type=Tenant.TYPE_AUTO_REPAIR,
        status=status,
    )
    db.session.add(tenant)
    db.session.commit()
    return tenant


def create_user(name, *, active=True, superadmin=False):
    user = User(
        username=name,
        email=f"{name}@example.com",
        is_active=active,
        is_superadmin=superadmin,
    )
    db.session.add(user)
    db.session.commit()
    return user


def create_membership(user, tenant, role="viewer", status=TenantMembership.STATUS_ACTIVE):
    membership = TenantMembership(
        user_id=user.user_id,
        tenant_id=tenant.tenant_id,
        role=role,
        status=status,
    )
    db.session.add(membership)
    db.session.commit()
    return membership


def create_customer(tenant, suffix):
    customer = Customer(
        tenant_id=tenant.tenant_id,
        first_name="Cliente",
        family_name=suffix,
        email=f"cliente-{suffix.lower()}@example.com",
        phone="51999999999",
    )
    db.session.add(customer)
    db.session.commit()
    return customer


def create_operational_records(tenant):
    customer = create_customer(tenant, tenant.slug)
    service = Service(
        tenant_id=tenant.tenant_id,
        service_name=f"Serviço {tenant.name}",
        cost=Decimal("50.00"),
    )
    part = Part(
        tenant_id=tenant.tenant_id,
        part_name=f"Peça {tenant.name}",
        cost=Decimal("20.00"),
        sku=f"SKU-{tenant.tenant_id}",
    )
    db.session.add_all([service, part])
    db.session.commit()
    job = Job(
        tenant_id=tenant.tenant_id,
        job_date=date.today(),
        customer=customer.customer_id,
        total_cost=Decimal(str(tenant.tenant_id * 100)),
    )
    inventory = Inventory(
        tenant_id=tenant.tenant_id,
        part_id=part.part_id,
        quantity_on_hand=2,
    )
    db.session.add_all([job, inventory])
    db.session.commit()
    transaction = InventoryTransaction(
        tenant_id=tenant.tenant_id,
        inventory_id=inventory.inventory_id,
        transaction_type=Inventory.TX_RECEIVED,
        quantity=2,
    )
    db.session.add(transaction)
    db.session.commit()
    return [customer, service, part, job, inventory, transaction]


def tenant_before_request(app):
    return next(
        function
        for function in app.before_request_funcs[None]
        if function.__name__ == "set_tenant_context"
    )


def establish_session(user, tenant=None, role="owner"):
    session["logged_in"] = True
    session["user_id"] = user.user_id
    session["current_role"] = role
    if tenant is not None:
        session["current_tenant_id"] = tenant.tenant_id
        session["current_tenant_slug"] = tenant.slug
        session["current_tenant_name"] = tenant.name


def test_model_helpers_fail_without_tenant_context(app):
    with app.app_context(), app.test_request_context():
        g.current_tenant_id = None
        for model in (Customer, Service, Part, Job, Inventory, InventoryTransaction):
            with pytest.raises(TenantContextError, match="oficina"):
                model.find_all()
            with pytest.raises(TenantContextError, match="oficina"):
                model.find_by_id(1)
            with pytest.raises(TenantContextError, match="oficina"):
                model.count()


def test_all_operational_models_are_isolated_between_tenants(app):
    with app.app_context():
        tenant_a = create_tenant("Oficina A")
        tenant_b = create_tenant("Oficina B")
        records_a = create_operational_records(tenant_a)
        records_b = create_operational_records(tenant_b)

        with app.test_request_context():
            g.current_tenant_id = tenant_a.tenant_id
            for model, record_a, record_b in zip(
                (Customer, Service, Part, Job, Inventory, InventoryTransaction),
                records_a,
                records_b,
            ):
                primary_key = db.inspect(model).primary_key[0].key
                assert model.find_by_id(getattr(record_b, primary_key)) is None
                assert model.find_by_id(getattr(record_a, primary_key)) is record_a
                assert model.find_all() == [record_a]
                assert model.count() == 1


def test_save_assigns_current_tenant_and_rejects_divergent_tenant(app):
    with app.app_context():
        tenant_a = create_tenant("Oficina A")
        tenant_b = create_tenant("Oficina B")
        with app.test_request_context():
            g.current_tenant_id = tenant_a.tenant_id
            customer = Customer(
                family_name="Novo",
                email="novo@example.com",
                phone="51999999999",
            ).save()
            assert customer.tenant_id == tenant_a.tenant_id

            other = Customer(
                tenant_id=tenant_b.tenant_id,
                family_name="Outro",
                email="outro@example.com",
                phone="51999999998",
            )
            with pytest.raises(TenantContextError, match="outra oficina"):
                other.save()
            db.session.rollback()


def test_update_and_delete_reject_instance_from_another_tenant(app):
    with app.app_context():
        tenant_a = create_tenant("Oficina A")
        tenant_b = create_tenant("Oficina B")
        customer_b = create_customer(tenant_b, "B")
        with app.test_request_context():
            g.current_tenant_id = tenant_a.tenant_id
            with pytest.raises(TenantContextError, match="outra oficina"):
                customer_b.update(family_name="Invadido")
            with pytest.raises(TenantContextError, match="outra oficina"):
                customer_b.delete()
            assert db.session.get(Customer, customer_b.customer_id).family_name == "B"


def test_parent_relationships_cannot_cross_tenants(app):
    with app.app_context():
        tenant_a = create_tenant("Oficina A")
        tenant_b = create_tenant("Oficina B")
        customer_b = create_customer(tenant_b, "B")
        part_b = Part(
            tenant_id=tenant_b.tenant_id,
            part_name="Peça B",
            cost=Decimal("10.00"),
        )
        db.session.add(part_b)
        db.session.commit()

        with app.test_request_context():
            g.current_tenant_id = tenant_a.tenant_id
            with pytest.raises(TenantContextError, match="outra oficina"):
                Job(job_date=date.today(), customer=customer_b.customer_id).save()
            db.session.rollback()
            with pytest.raises(TenantContextError, match="outra oficina"):
                Inventory(part_id=part_b.part_id).save()
            db.session.rollback()


def test_direct_setattr_commit_rejects_cross_tenant_parents(app):
    with app.app_context():
        tenant_a = create_tenant("Oficina A")
        tenant_b = create_tenant("Oficina B")
        records_a = create_operational_records(tenant_a)
        records_b = create_operational_records(tenant_b)
        job_a = records_a[3]
        inventory_a = records_a[4]
        transaction_a = records_a[5]
        customer_b = records_b[0]
        part_b = records_b[2]
        inventory_b = records_b[4]

        with app.test_request_context():
            g.current_tenant_id = tenant_a.tenant_id
            job_a.customer = customer_b.customer_id
            with pytest.raises(TenantContextError, match="outra oficina"):
                db.session.commit()
            db.session.rollback()

            inventory_a.part_id = part_b.part_id
            with pytest.raises(TenantContextError, match="outra oficina"):
                db.session.commit()
            db.session.rollback()

            transaction_a.inventory_id = inventory_b.inventory_id
            with pytest.raises(TenantContextError, match="outra oficina"):
                db.session.commit()
            db.session.rollback()


def test_subscription_crud_is_tenant_scoped(app):
    with app.app_context():
        tenant_a = create_tenant("Oficina A")
        tenant_b = create_tenant("Oficina B")
        subscription_b = Subscription(
            tenant_id=tenant_b.tenant_id,
            plan=Subscription.PLAN_FREE,
            status=Subscription.STATUS_ACTIVE,
        )
        db.session.add(subscription_b)
        db.session.commit()

        with app.test_request_context():
            g.current_tenant_id = tenant_a.tenant_id
            assert Subscription.find_by_id(subscription_b.id) is None
            assert Subscription.find_all() == []
            assert Subscription.count() == 0

            created = Subscription(
                plan=Subscription.PLAN_STARTER,
                status=Subscription.STATUS_TRIALING,
            ).save()
            assert created.tenant_id == tenant_a.tenant_id
            assert Subscription.find_by_id(created.id) is created

            with pytest.raises(TenantContextError, match="outra oficina"):
                subscription_b.update(plan=Subscription.PLAN_ENTERPRISE)
            with pytest.raises(TenantContextError, match="outra oficina"):
                subscription_b.delete()
            assert (
                db.session.get(Subscription, subscription_b.id).plan
                == Subscription.PLAN_FREE
            )


def test_job_junction_rejects_service_from_another_tenant(app):
    with app.app_context():
        tenant_a = create_tenant("Oficina A")
        tenant_b = create_tenant("Oficina B")
        records_a = create_operational_records(tenant_a)
        records_b = create_operational_records(tenant_b)
        job_a = records_a[3]
        service_b = records_b[1]
        with app.test_request_context():
            g.current_tenant_id = tenant_a.tenant_id
            with pytest.raises(ValueError, match="not found"):
                job_a.add_service(service_b.service_id, 1)
            assert db.session.execute(db.select(JobService)).scalars().all() == []


def test_custom_queries_fail_closed_and_filter_tenant(app):
    with app.app_context():
        tenant_a = create_tenant("Oficina A")
        tenant_b = create_tenant("Oficina B")
        create_operational_records(tenant_a)
        create_operational_records(tenant_b)
        with app.test_request_context():
            g.current_tenant_id = tenant_a.tenant_id
            assert [item.tenant_id for item in Customer.search_by_name("Cliente")] == [
                tenant_a.tenant_id
            ]
            assert [item.tenant_id for item in Job.get_current_jobs()[0]] == [
                tenant_a.tenant_id
            ]
            assert [item.tenant_id for item in Service.get_active_sorted()] == [
                tenant_a.tenant_id
            ]
            assert [item["part_id"] for item in Part.get_inventory_report()] == [
                Part.find_all()[0].part_id
            ]

        with app.test_request_context():
            g.current_tenant_id = None
            for operation in (
                lambda: Customer.search_by_name("Cliente"),
                Job.get_current_jobs,
                Service.get_active_sorted,
                Part.get_inventory_report,
            ):
                with pytest.raises(TenantContextError):
                    operation()


def test_billing_aggregates_never_fall_back_to_global_data(app):
    billing = BillingService()
    with app.app_context():
        tenant_a = create_tenant("Oficina A")
        tenant_b = create_tenant("Oficina B")
        create_operational_records(tenant_a)
        create_operational_records(tenant_b)

        with app.test_request_context():
            g.current_tenant_id = tenant_a.tenant_id
            statistics = billing.get_billing_statistics()
            unpaid = billing.get_customers_with_unpaid_bills()
            assert statistics["total_bills"] == 1
            assert statistics["total_amount"] == tenant_a.tenant_id * 100
            assert [item["unpaid_count"] for item in unpaid] == [1]
            assert [item["customer_id"] for item in unpaid] == [Customer.find_all()[0].customer_id]

        with app.test_request_context():
            g.current_tenant_id = None
            with pytest.raises(TenantContextError, match="oficina"):
                billing.get_billing_statistics()
            with pytest.raises(TenantContextError, match="oficina"):
                billing.get_customers_with_unpaid_bills()


def test_header_cannot_select_or_override_tenant(app):
    with app.app_context():
        tenant_a = create_tenant("Oficina A")
        tenant_b = create_tenant("Oficina B")
        user = create_user("header-user")
        create_membership(user, tenant_a)
        middleware = tenant_before_request(app)

        with app.test_request_context(
            "/technician/", headers={"X-Tenant-ID": str(tenant_b.tenant_id)}
        ):
            establish_session(user, tenant_a)
            assert middleware() is None
            assert g.current_tenant_id == tenant_a.tenant_id

        with app.test_request_context(
            "/technician/", headers={"X-Tenant-ID": str(tenant_a.tenant_id)}
        ):
            establish_session(user)
            assert middleware() is None
            assert g.current_tenant_id is None


def test_slug_does_not_authorize_tenant_without_membership(app):
    with app.app_context():
        tenant_a = create_tenant("Oficina A")
        tenant_b = create_tenant("Oficina B")
        user = create_user("slug-user")
        create_membership(user, tenant_a)
        middleware = tenant_before_request(app)
        with app.test_request_context(f"/org/{tenant_b.slug}/technician/"):
            establish_session(user, tenant_a)
            with pytest.raises(Forbidden):
                middleware()
            assert session.get("current_tenant_id") is None
            assert session.get("current_role") is None


@pytest.mark.parametrize("invalid_kind", ["user", "membership", "tenant", "missing_ids"])
def test_invalid_persisted_authorization_fails_closed(app, invalid_kind):
    with app.app_context():
        tenant = create_tenant(
            "Oficina",
            status=(
                Tenant.STATUS_SUSPENDED
                if invalid_kind == "tenant"
                else Tenant.STATUS_ACTIVE
            ),
        )
        user = create_user("invalid-user", active=invalid_kind != "user")
        if invalid_kind != "missing_ids":
            create_membership(
                user,
                tenant,
                status=(
                    TenantMembership.STATUS_SUSPENDED
                    if invalid_kind == "membership"
                    else TenantMembership.STATUS_ACTIVE
                ),
            )
        middleware = tenant_before_request(app)
        with app.test_request_context("/technician/"):
            establish_session(user, tenant)
            if invalid_kind == "missing_ids":
                session["user_id"] = 999999
            if invalid_kind in {"user", "missing_ids"}:
                result = middleware()
                assert result.status_code == 302
                assert not session.get("logged_in")
            else:
                with pytest.raises(Forbidden):
                    middleware()
                assert g.current_tenant_id is None
                assert session.get("current_tenant_id") is None


def test_decorators_reload_user_membership_and_tenant(app):
    called = []

    @login_required
    def login_view():
        called.append("login")
        return "ok"

    @tenant_required
    def tenant_view():
        called.append("tenant")
        return "ok"

    with app.app_context():
        tenant = create_tenant("Oficina")
        user = create_user("decorator-user")
        membership = create_membership(user, tenant, role="viewer")
        with app.test_request_context("/private"):
            establish_session(user, tenant, role="owner")
            assert login_view() == "ok"
            assert tenant_view() == "ok"
            assert g.current_user is user
            assert g.current_membership is membership
            assert session["current_role"] == "viewer"

        membership.status = TenantMembership.STATUS_SUSPENDED
        db.session.commit()
        with app.test_request_context("/private"):
            establish_session(user, tenant)
            with pytest.raises(Forbidden):
                tenant_view()
        assert called == ["login", "tenant"]


def test_permission_unknown_or_not_in_real_role_is_denied(app):
    @permission_required("manage_users")
    def protected():
        return "ok"

    @permission_required("unknown_permission")
    def unknown():
        return "ok"

    with app.app_context():
        tenant = create_tenant("Oficina")
        user = create_user("viewer-user")
        create_membership(user, tenant, role="viewer")
        for view in (protected, unknown):
            with app.test_request_context("/private"):
                establish_session(user, tenant, role="owner")
                with pytest.raises(Forbidden):
                    view()


def test_superadmin_without_membership_is_denied(app):
    @permission_required("manage_org")
    def protected():
        return "ok"

    with app.app_context():
        tenant = create_tenant("Oficina")
        user = create_user("platform-operator", superadmin=True)
        with app.test_request_context("/private"):
            establish_session(user, tenant, role="owner")
            with pytest.raises(Forbidden):
                protected()
        assert user.get_role_in_tenant(tenant.tenant_id) is None
        assert user.has_permission(tenant.tenant_id, "manage_org") is False


def test_superadmin_without_selected_tenant_is_denied(app):
    @permission_required("manage_org")
    def protected():
        return "ok"

    with app.app_context():
        user = create_user("platform-no-tenant", superadmin=True)
        with app.test_request_context("/private"):
            establish_session(user)
            response = protected()
            assert response.status_code == 302
            assert response.location.endswith("/auth/select-tenant")


def test_superadmin_with_membership_uses_only_real_role(app):
    @permission_required("view_reports")
    def reports():
        return "reports"

    @permission_required("manage_org")
    def organization():
        return "organization"

    with app.app_context():
        tenant = create_tenant("Oficina")
        user = create_user("platform-viewer", superadmin=True)
        create_membership(user, tenant, role="viewer")
        with app.test_request_context("/private"):
            establish_session(user, tenant, role="owner")
            assert reports() == "reports"
            with pytest.raises(Forbidden):
                organization()
        assert user.get_role_in_tenant(tenant.tenant_id) == "viewer"
        assert user.has_permission(tenant.tenant_id, "view_reports") is True
        assert user.has_permission(tenant.tenant_id, "manage_org") is False


def test_superadmin_admin_page_uses_persisted_membership_role(app):
    admin_dashboard = permission_required("manage_users")(lambda: "dashboard")

    with app.app_context():
        tenant = create_tenant("Oficina")
        viewer = create_user("platform-admin-page-viewer", superadmin=True)
        owner = create_user("platform-admin-page-owner", superadmin=True)
        create_membership(viewer, tenant, role="viewer")
        create_membership(owner, tenant, role="owner")

        with app.test_request_context("/administrator/dashboard"):
            establish_session(viewer, tenant, role="owner")
            with pytest.raises(Forbidden):
                admin_dashboard()
            assert session["current_role"] == "viewer"

        with app.test_request_context("/administrator/dashboard"):
            establish_session(owner, tenant, role="viewer")
            assert admin_dashboard() == "dashboard"
            assert session["current_role"] == "owner"


@pytest.mark.parametrize(
    ("role", "allowed_permission", "denied_permission"),
    [
        ("admin", "manage_users", "manage_org"),
        ("manager", "manage_customers", "manage_users"),
        ("reception", "manage_customers", "manage_org"),
        ("technician", "manage_jobs", "manage_customers"),
    ],
)
def test_permission_matrix_uses_real_membership_role(
    app, role, allowed_permission, denied_permission
):
    def view_for(permission):
        return permission_required(permission)(lambda: "ok")

    with app.app_context():
        tenant = create_tenant(f"Oficina {role}")
        user = create_user(f"role-{role}")
        create_membership(user, tenant, role=role)
        with app.test_request_context("/private"):
            establish_session(user, tenant, role="owner")
            assert view_for(allowed_permission)() == "ok"
            with pytest.raises(Forbidden):
                view_for(denied_permission)()


def test_login_required_preserves_validated_tenant_context(app):
    @login_required
    def protected():
        return g.current_tenant_id

    with app.app_context():
        tenant = create_tenant("Oficina")
        user = create_user("login-context")
        create_membership(user, tenant)
        with app.test_request_context("/private"):
            establish_session(user, tenant)
            assert tenant_before_request(app)() is None
            assert protected() == tenant.tenant_id


def test_health_remains_tenant_exempt_with_stale_session_and_header(client):
    with client.session_transaction() as stored_session:
        stored_session["logged_in"] = True
        stored_session["user_id"] = 999999
        stored_session["current_tenant_id"] = 999999
    response = client.get("/health/live", headers={"X-Tenant-ID": "999999"})
    assert response.status_code == 200
    assert response.get_json() == {"status": "ok"}


def test_clear_tenant_session_removes_stale_authorization_only(app):
    with app.test_request_context():
        session.update(
            {
                "logged_in": True,
                "user_id": 1,
                "current_tenant_id": 2,
                "current_tenant_slug": "stale",
                "current_tenant_name": "Stale",
                "current_role": "owner",
            }
        )
        clear_tenant_session()
        assert session["logged_in"] is True
        assert session["user_id"] == 1
        assert "current_tenant_id" not in session
        assert "current_role" not in session


def test_reparent_update_rejects_cross_tenant_parents(app):
    with app.app_context():
        tenant_a = create_tenant("Oficina A")
        tenant_b = create_tenant("Oficina B")
        records_a = create_operational_records(tenant_a)
        records_b = create_operational_records(tenant_b)
        job_a, inventory_a, transaction_a = records_a[3], records_a[4], records_a[5]
        customer_b, part_b, inventory_b = records_b[0], records_b[2], records_b[4]

        with app.test_request_context():
            g.current_tenant_id = tenant_a.tenant_id
            with pytest.raises(TenantContextError, match="outra oficina"):
                job_a.update(customer=customer_b.customer_id)
            with pytest.raises(TenantContextError, match="outra oficina"):
                inventory_a.update(part_id=part_b.part_id)
            with pytest.raises(TenantContextError, match="outra oficina"):
                transaction_a.update(inventory_id=inventory_b.inventory_id)


def test_job_junction_requires_matching_tenant_id(app):
    with app.app_context():
        tenant_a = create_tenant("Oficina A")
        tenant_b = create_tenant("Oficina B")
        records_a = create_operational_records(tenant_a)
        records_b = create_operational_records(tenant_b)
        job_a = records_a[3]
        service_b = records_b[1]
        part_b = records_b[2]

        with app.test_request_context():
            g.current_tenant_id = tenant_a.tenant_id
            with pytest.raises(TenantContextError, match="outra oficina"):
                db.session.add(
                    JobService(
                        tenant_id=tenant_a.tenant_id,
                        job_id=job_a.job_id,
                        service_id=service_b.service_id,
                        qty=1,
                    )
                )
                db.session.flush()
            db.session.rollback()

            with pytest.raises(TenantContextError, match="outra oficina"):
                db.session.add(
                    JobPart(
                        tenant_id=tenant_b.tenant_id,
                        job_id=job_a.job_id,
                        part_id=part_b.part_id,
                        qty=1,
                    )
                )
                db.session.flush()
            db.session.rollback()


def test_job_junction_add_sets_tenant_and_rejects_cross_tenant(app):
    with app.app_context():
        tenant_a = create_tenant("Oficina A")
        tenant_b = create_tenant("Oficina B")
        records_a = create_operational_records(tenant_a)
        records_b = create_operational_records(tenant_b)
        job_a = records_a[3]
        service_a = records_a[1]
        service_b = records_b[1]

        with app.test_request_context():
            g.current_tenant_id = tenant_a.tenant_id
            assert job_a.add_service(service_a.service_id, 2) is True
            link = db.session.get(
                JobService, {"job_id": job_a.job_id, "service_id": service_a.service_id}
            )
            assert link is not None
            assert link.tenant_id == tenant_a.tenant_id
            with pytest.raises(ValueError, match="not found"):
                job_a.add_service(service_b.service_id, 1)


def test_inventory_report_filters_job_tenant(app):
    with app.app_context():
        tenant_a = create_tenant("Oficina A")
        tenant_b = create_tenant("Oficina B")
        records_a = create_operational_records(tenant_a)
        records_b = create_operational_records(tenant_b)
        job_a = records_a[3]
        part_a = records_a[2]

        with app.test_request_context():
            g.current_tenant_id = tenant_a.tenant_id
            job_a.add_part(part_a.part_id, 3)
            report = Part.get_inventory_report()
            assert [row["part_id"] for row in report] == [part_a.part_id]
            assert report[0]["total_used"] == 3

            # Cross-tenant part association is rejected before corrupt aggregates.
            with pytest.raises(TenantContextError, match="outra oficina"):
                db.session.add(
                    JobPart(
                        tenant_id=tenant_a.tenant_id,
                        job_id=job_a.job_id,
                        part_id=records_b[2].part_id,
                        qty=9,
                    )
                )
                db.session.flush()
            db.session.rollback()
            report = Part.get_inventory_report()
            assert report[0]["total_used"] == 3


def test_suspended_tenants_are_excluded_from_selection(app):
    from app.services.tenant_service import TenantService

    with app.app_context():
        active = create_tenant("Ativa")
        trial = create_tenant("Trial", status=Tenant.STATUS_TRIAL)
        suspended = create_tenant("Suspensa", status=Tenant.STATUS_SUSPENDED)
        user = create_user("selector")
        create_membership(user, active, role="viewer")
        create_membership(user, trial, role="viewer")
        create_membership(user, suspended, role="owner")

        tenants = TenantService().get_user_tenants(user.user_id)
        slugs = {item["slug"] for item in tenants}
        assert slugs == {active.slug, trial.slug}
        assert suspended.slug not in slugs


def test_invalid_membership_role_is_denied(app):
    @permission_required("view_reports")
    def protected():
        return "ok"

    with app.app_context():
        tenant = create_tenant("Oficina")
        user = create_user("bad-role")
        membership = create_membership(user, tenant, role="viewer")
        membership.role = "not_a_real_role"
        db.session.commit()
        with app.test_request_context("/private"):
            establish_session(user, tenant, role="owner")
            with pytest.raises(Forbidden):
                protected()


def test_reception_role_permissions_and_alias(app):
    from app.models.user import ROLE_PERMISSIONS, normalize_role
    from app.services.tenant_service import TenantService

    assert "reception" in ROLE_PERMISSIONS
    assert normalize_role("receptionist") == "reception"
    assert normalize_role("recepcao") == "reception"

    with app.app_context():
        tenant = create_tenant("Recepcao Org")
        owner = create_user("invite-owner")
        invitee = create_user("invitee-reception")
        create_membership(owner, tenant, role="owner")
        service = TenantService()
        success, errors, membership = service.invite_member(
            tenant.tenant_id,
            invitee.email,
            "receptionist",
            owner.user_id,
        )
        assert success is True
        assert errors == []
        assert membership.role == "reception"

        membership.status = TenantMembership.STATUS_ACTIVE
        db.session.commit()

        @permission_required("manage_customers")
        def customers():
            return "ok"

        @permission_required("manage_org")
        def organization():
            return "ok"

        with app.test_request_context("/private"):
            establish_session(invitee, tenant, role="owner")
            assert customers() == "ok"
            with pytest.raises(Forbidden):
                organization()


def test_auth_select_tenant_rejects_stale_inactive_user(client, app):
    with app.app_context():
        tenant = create_tenant("Oficina")
        user = create_user("stale-auth")
        create_membership(user, tenant)
        user_id = user.user_id

    with client.session_transaction() as stored:
        stored["logged_in"] = True
        stored["user_id"] = user_id
        stored["current_tenant_id"] = 1

    with app.app_context():
        user = db.session.get(User, user_id)
        user.is_active = False
        db.session.commit()

    response = client.get("/auth/select-tenant")
    assert response.status_code in (302, 401)
    if response.status_code == 302:
        assert "/auth/login" in response.headers["Location"]


def test_http_header_spoof_cannot_override_selected_tenant(client, app):
    with app.app_context():
        tenant_a = create_tenant("Oficina A")
        tenant_b = create_tenant("Oficina B")
        user = create_user("http-header")
        create_membership(user, tenant_a, role="technician")
        create_operational_records(tenant_b)
        a_id, a_slug, a_name = tenant_a.tenant_id, tenant_a.slug, tenant_a.name
        b_id = tenant_b.tenant_id
        user_id = user.user_id

    with client.session_transaction() as stored:
        stored["logged_in"] = True
        stored["user_id"] = user_id
        stored["current_tenant_id"] = a_id
        stored["current_tenant_slug"] = a_slug
        stored["current_tenant_name"] = a_name
        stored["current_role"] = "technician"

    response = client.get(
        "/technician/dashboard",
        headers={"X-Tenant-ID": str(b_id)},
    )
    assert response.status_code in (200, 302, 403)
    assert response.status_code != 500
    with client.session_transaction() as stored:
        assert stored.get("current_tenant_id") == a_id


def test_http_slug_spoof_without_membership_is_forbidden(client, app):
    with app.app_context():
        tenant_a = create_tenant("Oficina A")
        tenant_b = create_tenant("Oficina B")
        user = create_user("http-slug")
        create_membership(user, tenant_a, role="technician")
        a_id, a_slug, a_name = tenant_a.tenant_id, tenant_a.slug, tenant_a.name
        b_slug = tenant_b.slug
        user_id = user.user_id

    with client.session_transaction() as stored:
        stored["logged_in"] = True
        stored["user_id"] = user_id
        stored["current_tenant_id"] = a_id
        stored["current_tenant_slug"] = a_slug
        stored["current_tenant_name"] = a_name
        stored["current_role"] = "technician"

    response = client.get(f"/org/{b_slug}/technician/dashboard")
    assert response.status_code == 403


def test_http_org_slug_with_membership_is_usable(client, app):
    with app.app_context():
        tenant = create_tenant("Oficina Org")
        user = create_user("org-member")
        create_membership(user, tenant, role="technician")
        tenant_id, slug, name = tenant.tenant_id, tenant.slug, tenant.name
        user_id = user.user_id

    with client.session_transaction() as stored:
        stored["logged_in"] = True
        stored["user_id"] = user_id
        stored["current_tenant_id"] = tenant_id
        stored["current_tenant_slug"] = slug
        stored["current_tenant_name"] = name
        stored["current_role"] = "technician"

    response = client.get(f"/org/{slug}/technician/dashboard")
    assert response.status_code in (200, 302)
    assert response.status_code != 500
    assert b"TypeError" not in response.data
    with client.session_transaction() as stored:
        assert stored.get("current_tenant_id") == tenant_id


def test_http_trial_tenant_membership_is_authorized(client, app):
    with app.app_context():
        tenant = create_tenant("Trial Shop", status=Tenant.STATUS_TRIAL)
        user = create_user("trial-user")
        create_membership(user, tenant, role="technician")
        tenant_id, slug, name = tenant.tenant_id, tenant.slug, tenant.name
        user_id = user.user_id

    with client.session_transaction() as stored:
        stored["logged_in"] = True
        stored["user_id"] = user_id
        stored["current_tenant_id"] = tenant_id
        stored["current_tenant_slug"] = slug
        stored["current_tenant_name"] = name
        stored["current_role"] = "technician"

    response = client.get("/technician/dashboard")
    assert response.status_code in (200, 302)
    assert response.status_code != 403
    with client.session_transaction() as stored:
        assert stored.get("current_tenant_id") == tenant_id
        assert stored.get("current_role") == "technician"


def test_http_suspended_tenant_session_is_rejected(client, app):
    with app.app_context():
        tenant = create_tenant("Suspensa", status=Tenant.STATUS_SUSPENDED)
        user = create_user("suspended-user")
        create_membership(user, tenant, role="owner")
        tenant_id, slug, name = tenant.tenant_id, tenant.slug, tenant.name
        user_id = user.user_id

    with client.session_transaction() as stored:
        stored["logged_in"] = True
        stored["user_id"] = user_id
        stored["current_tenant_id"] = tenant_id
        stored["current_tenant_slug"] = slug
        stored["current_tenant_name"] = name
        stored["current_role"] = "owner"

    response = client.get("/technician/dashboard")
    assert response.status_code == 403
