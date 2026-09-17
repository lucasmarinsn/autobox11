"""
Add estimate, estimate_item and estimate_decision tables.

Revision ID: 008
Revises: 007
Create Date: 2026-09-17
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "008"
down_revision: Union[str, None] = "007"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_unique_constraint(
        "uq_vehicle_tenant_vehicle_id", "vehicle", ["tenant_id", "vehicle_id"]
    )

    op.create_table(
        "estimate",
        sa.Column("estimate_id", sa.Integer(), nullable=False),
        sa.Column("tenant_id", sa.Integer(), nullable=False),
        sa.Column("customer_id", sa.Integer(), nullable=False),
        sa.Column("vehicle_id", sa.Integer(), nullable=False),
        sa.Column("complaint", sa.Text(), nullable=False),
        sa.Column("diagnosis", sa.Text(), nullable=True),
        sa.Column("valid_until", sa.DateTime(), nullable=True),
        sa.Column("responsible_user_id", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("public_token_hash", sa.String(length=64), nullable=True),
        sa.Column("public_token_expires_at", sa.DateTime(), nullable=True),
        sa.Column("public_token_revoked_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenant.tenant_id"]),
        sa.ForeignKeyConstraint(["responsible_user_id"], ["user.user_id"]),
        sa.ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customer.tenant_id", "customer.customer_id"],
            name="fk_estimate_customer_tenant",
            onupdate="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "vehicle_id"],
            ["vehicle.tenant_id", "vehicle.vehicle_id"],
            name="fk_estimate_vehicle_tenant",
            onupdate="CASCADE",
        ),
        sa.PrimaryKeyConstraint("estimate_id"),
        sa.UniqueConstraint(
            "tenant_id", "estimate_id", name="uq_estimate_tenant_estimate_id"
        ),
    )
    op.create_index("ix_estimate_tenant_id", "estimate", ["tenant_id"])
    op.create_index("ix_estimate_customer_id", "estimate", ["customer_id"])
    op.create_index("ix_estimate_vehicle_id", "estimate", ["vehicle_id"])
    op.create_index("ix_estimate_status", "estimate", ["status"])
    op.create_index("ix_estimate_public_token_hash", "estimate", ["public_token_hash"])

    op.create_table(
        "estimate_item",
        sa.Column("estimate_item_id", sa.Integer(), nullable=False),
        sa.Column("tenant_id", sa.Integer(), nullable=False),
        sa.Column("estimate_id", sa.Integer(), nullable=False),
        sa.Column("item_type", sa.String(length=16), nullable=False),
        sa.Column("description", sa.String(length=255), nullable=False),
        sa.Column("quantity", sa.Numeric(12, 2), nullable=False),
        sa.Column("unit_price", sa.Numeric(12, 2), nullable=False),
        sa.Column("discount", sa.Numeric(12, 2), nullable=False),
        sa.Column("estimated_cost", sa.Numeric(12, 2), nullable=True),
        sa.Column("approval_status", sa.String(length=16), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "estimate_id"],
            ["estimate.tenant_id", "estimate.estimate_id"],
            name="fk_estimate_item_estimate_tenant",
            onupdate="CASCADE",
        ),
        sa.PrimaryKeyConstraint("estimate_item_id"),
    )
    op.create_index("ix_estimate_item_tenant_id", "estimate_item", ["tenant_id"])
    op.create_index("ix_estimate_item_estimate_id", "estimate_item", ["estimate_id"])

    op.create_table(
        "estimate_decision",
        sa.Column("decision_id", sa.Integer(), nullable=False),
        sa.Column("tenant_id", sa.Integer(), nullable=False),
        sa.Column("estimate_id", sa.Integer(), nullable=False),
        sa.Column("decided_at", sa.DateTime(), nullable=False),
        sa.Column("ip_truncated", sa.String(length=64), nullable=True),
        sa.Column("user_agent", sa.String(length=120), nullable=True),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "estimate_id"],
            ["estimate.tenant_id", "estimate.estimate_id"],
            name="fk_estimate_decision_estimate_tenant",
            onupdate="CASCADE",
        ),
        sa.PrimaryKeyConstraint("decision_id"),
    )
    op.create_index("ix_estimate_decision_tenant_id", "estimate_decision", ["tenant_id"])
    op.create_index(
        "ix_estimate_decision_estimate_id", "estimate_decision", ["estimate_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_estimate_decision_estimate_id", table_name="estimate_decision")
    op.drop_index("ix_estimate_decision_tenant_id", table_name="estimate_decision")
    op.drop_table("estimate_decision")

    op.drop_index("ix_estimate_item_estimate_id", table_name="estimate_item")
    op.drop_index("ix_estimate_item_tenant_id", table_name="estimate_item")
    op.drop_table("estimate_item")

    op.drop_index("ix_estimate_public_token_hash", table_name="estimate")
    op.drop_index("ix_estimate_status", table_name="estimate")
    op.drop_index("ix_estimate_vehicle_id", table_name="estimate")
    op.drop_index("ix_estimate_customer_id", table_name="estimate")
    op.drop_index("ix_estimate_tenant_id", table_name="estimate")
    op.drop_table("estimate")

    op.drop_constraint("uq_vehicle_tenant_vehicle_id", "vehicle", type_="unique")
