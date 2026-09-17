"""Create Default Organization and backfill tenant_id, migrate roles

Revision ID: 002
Revises: 001
Create Date: 2026-02-20
"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

revision: str = '002'
down_revision: Union[str, None] = '001'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Create Default Organization tenant
    op.execute(
        sa.text("""
            INSERT INTO tenant (name, slug, business_type, status, created_at, updated_at)
            VALUES ('Default Organization', 'default-org', 'both', 'active', NOW(), NOW())
        """)
    )

    default_tenant = "(SELECT tenant_id FROM tenant WHERE slug = 'default-org')"

    # Keep the tenant lookup in SQL so offline PostgreSQL generation can compile
    # the complete chain without requiring a live connection.
    for table in ("customer", "job", "service", "part"):
        op.execute(
            sa.text(
                f"UPDATE {table} SET tenant_id = {default_tenant} "
                "WHERE tenant_id IS NULL"
            )
        )

    # Migrate User.role to TenantMembership
    # Map old roles to new roles: administrator -> owner, technician -> technician
    op.execute(sa.text("""
        INSERT INTO tenant_membership (user_id, tenant_id, role, is_default, status, accepted_at, created_at, updated_at)
        SELECT
            app_user.user_id,
            default_tenant.tenant_id,
            CASE
                WHEN app_user.role = 'administrator' THEN 'owner'
                WHEN app_user.role = 'technician' THEN 'technician'
                ELSE 'viewer'
            END,
            true,
            'active',
            NOW(),
            NOW(),
            NOW()
        FROM "user" AS app_user
        CROSS JOIN tenant AS default_tenant
        WHERE default_tenant.slug = 'default-org'
    """))

    # Create free subscription for default tenant
    op.execute(sa.text("""
        INSERT INTO subscription (tenant_id, plan, status, created_at, updated_at)
        SELECT tenant_id, 'free', 'active', NOW(), NOW()
        FROM tenant
        WHERE slug = 'default-org'
    """))


def downgrade() -> None:
    # Remove memberships and subscription for default tenant
    op.execute(sa.text("DELETE FROM subscription WHERE tenant_id = (SELECT tenant_id FROM tenant WHERE slug = 'default-org')"))
    op.execute(sa.text("DELETE FROM tenant_membership WHERE tenant_id = (SELECT tenant_id FROM tenant WHERE slug = 'default-org')"))

    # Reset tenant_id on existing tables
    op.execute(sa.text("UPDATE customer SET tenant_id = NULL"))
    op.execute(sa.text("UPDATE job SET tenant_id = NULL"))
    op.execute(sa.text("UPDATE service SET tenant_id = NULL"))
    op.execute(sa.text("UPDATE part SET tenant_id = NULL"))

    # Remove default tenant
    op.execute(sa.text("DELETE FROM tenant WHERE slug = 'default-org'"))
