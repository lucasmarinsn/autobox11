"""Comandos operacionais da aplicação."""
from __future__ import annotations

import os
from decimal import Decimal
from typing import Any, Dict, Optional, Tuple

import click
from flask import g
from flask.cli import with_appcontext

from app.extensions import db
from app.models.customer import Customer
from app.models.estimate import Estimate, EstimateItem
from app.models.payment import Payment
from app.models.tenant import Tenant
from app.models.tenant_membership import TenantMembership
from app.models.user import User
from app.models.vehicle import Vehicle
from app.models.work_order import WorkOrder
from app.services.estimate_service import EstimateService
from app.services.payment_service import PaymentService
from app.services.work_order_service import WorkOrderService


DEMO_TENANT_SLUG = "autobox-11-demo"
DEMO_TENANT_NAME = "AutoBox 11 — demonstração"


def ensure_autobox_admin(
    email: str, password: str
) -> tuple[Tenant, User, TenantMembership]:
    """Crie ou atualize, de forma idempotente, o administrador local."""
    normalized_email = (email or "").strip().lower()
    if not normalized_email:
        raise ValueError("AUTOBOX_ADMIN_EMAIL deve ser informado")

    matching_users = db.session.execute(
        db.select(User)
        .where(db.func.lower(User.email) == normalized_email)
        .order_by(User.user_id)
    ).scalars().all()
    if len(matching_users) > 1:
        raise ValueError(
            "Há mais de uma conta local correspondente ao e-mail informado"
        )
    user = matching_users[0] if matching_users else None

    tenant = Tenant.find_by_slug("autobox-11")
    if tenant is None:
        tenant = Tenant(
            name="AutoBox 11",
            slug="autobox-11",
            business_type=Tenant.TYPE_AUTO_REPAIR,
            status=Tenant.STATUS_ACTIVE,
        )
        db.session.add(tenant)
    else:
        tenant.name = "AutoBox 11"
        tenant.business_type = Tenant.TYPE_AUTO_REPAIR
        tenant.status = Tenant.STATUS_ACTIVE

    if user is None:
        username_base = normalized_email.split("@", 1)[0][:50] or "admin"
        username = username_base
        suffix = 1
        while User.find_by_username(username):
            suffix_text = str(suffix)
            username = f"{username_base[:50 - len(suffix_text)]}{suffix_text}"
            suffix += 1
        user = User(
            username=username,
            email=normalized_email,
            is_active=True,
            email_verified=True,
        )
        db.session.add(user)
    else:
        user.email = normalized_email
        user.is_active = True
        user.email_verified = True

    user.set_password(password)
    db.session.flush()

    memberships = db.session.execute(
        db.select(TenantMembership).where(
            TenantMembership.user_id == user.user_id,
        )
    ).scalars().all()
    membership = next(
        (
            existing
            for existing in memberships
            if existing.tenant_id == tenant.tenant_id
        ),
        None,
    )
    if membership is None:
        membership = TenantMembership(
            user_id=user.user_id,
            tenant_id=tenant.tenant_id,
        )
        db.session.add(membership)

    for existing in memberships:
        existing.is_default = False
    membership.role = TenantMembership.ROLE_ADMIN
    membership.status = TenantMembership.STATUS_ACTIVE
    membership.is_default = True
    db.session.commit()
    return tenant, user, membership


def _require_env(name: str) -> str:
    value = (os.environ.get(name) or "").strip()
    if not value:
        raise ValueError(f"{name} deve ser informado")
    return value


def _ensure_user_with_role(
    *,
    email: str,
    password: str,
    role: str,
    tenant: Tenant,
    make_default: bool = False,
) -> Tuple[User, TenantMembership]:
    normalized_email = email.strip().lower()
    matching = (
        db.session.execute(
            db.select(User)
            .where(db.func.lower(User.email) == normalized_email)
            .order_by(User.user_id)
        )
        .scalars()
        .all()
    )
    if len(matching) > 1:
        raise ValueError(f"Conta ambígua para {normalized_email}")
    user = matching[0] if matching else None
    if user is None:
        base = normalized_email.split("@", 1)[0][:50] or role
        username = base
        suffix = 1
        while User.find_by_username(username):
            username = f"{base[:40]}{suffix}"
            suffix += 1
        user = User(
            username=username,
            email=normalized_email,
            is_active=True,
            email_verified=True,
        )
        db.session.add(user)
    else:
        user.is_active = True
        user.email_verified = True
    user.set_password(password)
    db.session.flush()

    membership = db.session.execute(
        db.select(TenantMembership).where(
            TenantMembership.user_id == user.user_id,
            TenantMembership.tenant_id == tenant.tenant_id,
        )
    ).scalar_one_or_none()
    if membership is None:
        membership = TenantMembership(
            user_id=user.user_id,
            tenant_id=tenant.tenant_id,
        )
        db.session.add(membership)
    membership.role = role
    membership.status = TenantMembership.STATUS_ACTIVE
    membership.is_default = make_default
    db.session.flush()
    return user, membership


def seed_demo_data() -> Dict[str, Any]:
    """
    Seed idempotente da oficina de demonstração AutoBox 11.

    Credenciais vêm apenas de variáveis de ambiente; senhas nunca são impressas.
    """
    enabled = (os.environ.get("DEMO_SEED_ENABLED") or "").strip().lower()
    if enabled not in {"1", "true", "yes", "on"}:
        raise ValueError("DEMO_SEED_ENABLED deve ser true para executar o seed demo")

    admin_email = _require_env("AUTOBOX_ADMIN_EMAIL")
    admin_password = _require_env("AUTOBOX_ADMIN_PASSWORD")
    reception_email = _require_env("AUTOBOX_RECEPTION_EMAIL")
    reception_password = _require_env("AUTOBOX_RECEPTION_PASSWORD")
    mechanic_email = _require_env("AUTOBOX_MECHANIC_EMAIL")
    mechanic_password = _require_env("AUTOBOX_MECHANIC_PASSWORD")

    tenant = Tenant.find_by_slug(DEMO_TENANT_SLUG)
    if tenant is None:
        tenant = Tenant(
            name=DEMO_TENANT_NAME,
            slug=DEMO_TENANT_SLUG,
            business_type=Tenant.TYPE_AUTO_REPAIR,
            status=Tenant.STATUS_ACTIVE,
        )
        db.session.add(tenant)
        db.session.flush()
    else:
        tenant.name = DEMO_TENANT_NAME
        tenant.status = Tenant.STATUS_ACTIVE

    admin, _ = _ensure_user_with_role(
        email=admin_email,
        password=admin_password,
        role=TenantMembership.ROLE_ADMIN,
        tenant=tenant,
        make_default=True,
    )
    _ensure_user_with_role(
        email=reception_email,
        password=reception_password,
        role=TenantMembership.ROLE_RECEPTION,
        tenant=tenant,
    )
    mechanic, _ = _ensure_user_with_role(
        email=mechanic_email,
        password=mechanic_password,
        role=TenantMembership.ROLE_TECHNICIAN,
        tenant=tenant,
    )
    db.session.commit()

    from flask import current_app

    with current_app.test_request_context():
        g.current_tenant_id = tenant.tenant_id

        customer = db.session.execute(
            db.select(Customer).where(
                Customer.tenant_id == tenant.tenant_id,
                Customer.email == "cliente.demo@autobox11.local",
            )
        ).scalar_one_or_none()
        if customer is None:
            customer = Customer(
                tenant_id=tenant.tenant_id,
                person_type="pf",
                first_name="Ana",
                family_name="Demo",
                email="cliente.demo@autobox11.local",
                phone="51999990000",
                whatsapp="51999990000",
                document="52998224725",
            )
            db.session.add(customer)
            db.session.flush()

        vehicle = db.session.execute(
            db.select(Vehicle).where(
                Vehicle.tenant_id == tenant.tenant_id,
                Vehicle.customer_id == customer.customer_id,
                Vehicle.plate == "DEM0A11",
            )
        ).scalar_one_or_none()
        if vehicle is None:
            vehicle = Vehicle(
                tenant_id=tenant.tenant_id,
                customer_id=customer.customer_id,
                plate="DEM0A11",
                make="Chevrolet",
                model="Onix",
                year=2020,
                color="Cinza",
                mileage=45000,
                notes="Veículo de demonstração",
            )
            db.session.add(vehicle)
            db.session.flush()

        estimate = db.session.execute(
            db.select(Estimate).where(
                Estimate.tenant_id == tenant.tenant_id,
                Estimate.customer_id == customer.customer_id,
                Estimate.complaint == "Ruído na suspensão dianteira (demo)",
            )
        ).scalar_one_or_none()
        if estimate is None:
            estimate = EstimateService().create_estimate(
                customer_id=customer.customer_id,
                vehicle_id=vehicle.vehicle_id,
                complaint="Ruído na suspensão dianteira (demo)",
                diagnosis="Buchas desgastadas — preços fictícios",
                items=[
                    {
                        "item_type": "labor",
                        "description": "Troca de buchas (demo)",
                        "quantity": "1",
                        "unit_price": "200,00",
                        "discount": "0",
                    },
                    {
                        "item_type": "part",
                        "description": "Kit buchas (demo)",
                        "quantity": "1",
                        "unit_price": "150,00",
                        "discount": "0",
                    },
                ],
                responsible_user_id=mechanic.user_id,
            )
            for item in estimate.items:
                item.approval_status = EstimateItem.APPROVAL_APPROVED
            estimate.status = Estimate.STATUS_APPROVED
            db.session.commit()

        work_order: Optional[WorkOrder] = None
        if estimate.status == Estimate.STATUS_APPROVED:
            work_order = WorkOrderService().convert_from_estimate(estimate.estimate_id)
        elif estimate.status == Estimate.STATUS_CONVERTED:
            work_order = db.session.execute(
                db.select(WorkOrder).where(
                    WorkOrder.tenant_id == tenant.tenant_id,
                    WorkOrder.estimate_id == estimate.estimate_id,
                )
            ).scalar_one_or_none()

        if work_order is not None:
            if work_order.status == WorkOrder.STATUS_APPROVED:
                WorkOrderService().transition_status(
                    work_order.work_order_id, WorkOrder.STATUS_IN_PROGRESS
                )
                WorkOrderService().transition_status(
                    work_order.work_order_id, WorkOrder.STATUS_COMPLETED
                )
            payments = list(
                db.session.execute(
                    db.select(Payment).where(
                        Payment.tenant_id == tenant.tenant_id,
                        Payment.work_order_id == work_order.work_order_id,
                    )
                ).scalars()
            )
            if not payments and work_order.balance_due > 0:
                PaymentService().register_payment(
                    work_order_id=work_order.work_order_id,
                    amount=Decimal("100.00"),
                    method=Payment.METHOD_PIX,
                    notes="Pagamento parcial demo Pix",
                )

        db.session.commit()
        return {
            "tenant_id": tenant.tenant_id,
            "tenant_slug": tenant.slug,
            "tenant_name": tenant.name,
            "admin_email": admin.email,
            "customer_id": customer.customer_id,
            "work_order_id": work_order.work_order_id if work_order else None,
        }


@click.command("seed-admin")
@with_appcontext
def seed_admin() -> None:
    """Prepare o administrador local da AutoBox 11."""
    email = os.environ.get("AUTOBOX_ADMIN_EMAIL")
    password = os.environ.get("AUTOBOX_ADMIN_PASSWORD")
    if not email:
        raise click.ClickException("AUTOBOX_ADMIN_EMAIL deve ser informado")
    if not password:
        raise click.ClickException("AUTOBOX_ADMIN_PASSWORD deve ser informado")

    try:
        tenant, user, _membership = ensure_autobox_admin(email, password)
    except ValueError as error:
        db.session.rollback()
        raise click.ClickException(str(error)) from error

    click.echo(f"Administrador preparado para {tenant.name}: {user.email}")


@click.command("seed-demo")
@with_appcontext
def seed_demo() -> None:
    """Prepare dados de demonstração AutoBox 11 (credenciais via env)."""
    try:
        result = seed_demo_data()
    except ValueError as error:
        db.session.rollback()
        raise click.ClickException(str(error)) from error

    click.echo(
        f"Demo preparada: {result['tenant_name']} ({result['tenant_slug']}); "
        f"admin={result['admin_email']}; OS={result['work_order_id']}"
    )


@click.command("create-admin")
@click.argument("username", default="admin")
@click.argument("password", default="admin12345678")
@with_appcontext
def create_admin(username: str, password: str) -> None:
    """Crie um administrador rápido (dev/demo). Uso: flask create-admin [user] [pass]"""
    email = f"{username}@autobox11.local"

    tenant = Tenant.find_by_slug("autobox-11")
    if tenant is None:
        tenant = Tenant(
            name="AutoBox 11",
            slug="autobox-11",
            business_type=Tenant.TYPE_AUTO_REPAIR,
            status=Tenant.STATUS_ACTIVE,
        )
        db.session.add(tenant)
        db.session.flush()

    user = db.session.execute(
        db.select(User).where(User.username == username)
    ).scalar_one_or_none()

    if user is None:
        user = User(
            username=username,
            email=email,
            is_active=True,
            email_verified=True,
        )
        db.session.add(user)
        db.session.flush()
    else:
        user.email = email
        user.is_active = True

    user.set_password(password)

    membership = db.session.execute(
        db.select(TenantMembership).where(
            TenantMembership.user_id == user.user_id,
            TenantMembership.tenant_id == tenant.tenant_id,
        )
    ).scalar_one_or_none()

    if membership is None:
        membership = TenantMembership(
            user_id=user.user_id,
            tenant_id=tenant.tenant_id,
        )
        db.session.add(membership)

    membership.role = TenantMembership.ROLE_ADMIN
    membership.status = TenantMembership.STATUS_ACTIVE
    membership.is_default = True

    db.session.commit()
    click.echo(f"Admin criado: {username} / {password} (tenant: {tenant.slug})")


def register_commands(app) -> None:
    """Registre os comandos CLI da aplicação."""
    app.cli.add_command(seed_admin)
    app.cli.add_command(seed_demo)
    app.cli.add_command(create_admin)
