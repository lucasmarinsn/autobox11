"""
Add work_order, payment and receipt tables.

Revision ID: 009
Revises: 008
Create Date: 2026-09-17
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "009"
down_revision: Union[str, None] = "008"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "work_order",
        sa.Column("work_order_id", sa.Integer(), nullable=False),
        sa.Column("tenant_id", sa.Integer(), nullable=False),
        sa.Column("customer_id", sa.Integer(), nullable=False),
        sa.Column("vehicle_id", sa.Integer(), nullable=False),
        sa.Column("estimate_id", sa.Integer(), nullable=True),
        sa.Column("mechanic_user_id", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("complaint", sa.Text(), nullable=False),
        sa.Column("diagnosis", sa.Text(), nullable=True),
        sa.Column("internal_notes", sa.Text(), nullable=True),
        sa.Column("customer_notes", sa.Text(), nullable=True),
        sa.Column("promised_at", sa.DateTime(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenant.tenant_id"]),
        sa.ForeignKeyConstraint(["mechanic_user_id"], ["user.user_id"]),
        sa.ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customer.tenant_id", "customer.customer_id"],
            name="fk_work_order_customer_tenant",
            onupdate="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "vehicle_id"],
            ["vehicle.tenant_id", "vehicle.vehicle_id"],
            name="fk_work_order_vehicle_tenant",
            onupdate="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["tenant_id", "estimate_id"],
            ["estimate.tenant_id", "estimate.estimate_id"],
            name="fk_work_order_estimate_tenant",
            onupdate="CASCADE",
        ),
        sa.PrimaryKeyConstraint("work_order_id"),
        sa.UniqueConstraint(
            "tenant_id", "work_order_id", name="uq_work_order_tenant_work_order_id"
        ),
    )
    op.create_index("ix_work_order_tenant_id", "work_order", ["tenant_id"])
    op.create_index("ix_work_order_customer_id", "work_order", ["customer_id"])
    op.create_index("ix_work_order_vehicle_id", "work_order", ["vehicle_id"])
    op.create_index("ix_work_order_estimate_id", "work_order", ["estimate_id"])
    op.create_index("ix_work_order_status", "work_order", ["status"])

    op.create_table(
        "work_order_item",
        sa.Column("work_order_item_id", sa.Integer(), nullable=False),
        sa.Column("tenant_id", sa.Integer(), nullable=False),
        sa.Column("work_order_id", sa.Integer(), nullable=False),
        sa.Column("estimate_item_id", sa.Integer(), nullable=True),
        sa.Column("item_type", sa.String(length=16), nullable=False),
        sa.Column("description", sa.String(length=255), nullable=False),
        sa.Column("quantity", sa.Numeric(12, 2), nullable=False),
        sa.Column("unit_price", sa.Numeric(12, 2), nullable=False),
        sa.Column("discount", sa.Numeric(12, 2), nullable=False),
        sa.ForeignKeyConstraint(
            ["tenant_id", "work_order_id"],
            ["work_order.tenant_id", "work_order.work_order_id"],
            name="fk_work_order_item_work_order_tenant",
            onupdate="CASCADE",
        ),
        sa.PrimaryKeyConstraint("work_order_item_id"),
    )
    op.create_index("ix_work_order_item_tenant_id", "work_order_item", ["tenant_id"])
    op.create_index(
        "ix_work_order_item_work_order_id", "work_order_item", ["work_order_id"]
    )

    op.create_table(
        "work_order_status_history",
        sa.Column("history_id", sa.Integer(), nullable=False),
        sa.Column("tenant_id", sa.Integer(), nullable=False),
        sa.Column("work_order_id", sa.Integer(), nullable=False),
        sa.Column("from_status", sa.String(length=32), nullable=True),
        sa.Column("to_status", sa.String(length=32), nullable=False),
        sa.Column("changed_at", sa.DateTime(), nullable=False),
        sa.Column("changed_by_user_id", sa.Integer(), nullable=True),
        sa.Column("note", sa.String(length=255), nullable=True),
        sa.ForeignKeyConstraint(["changed_by_user_id"], ["user.user_id"]),
        sa.ForeignKeyConstraint(
            ["tenant_id", "work_order_id"],
            ["work_order.tenant_id", "work_order.work_order_id"],
            name="fk_wo_status_history_work_order_tenant",
            onupdate="CASCADE",
        ),
        sa.PrimaryKeyConstraint("history_id"),
    )
    op.create_index(
        "ix_work_order_status_history_tenant_id",
        "work_order_status_history",
        ["tenant_id"],
    )
    op.create_index(
        "ix_work_order_status_history_work_order_id",
        "work_order_status_history",
        ["work_order_id"],
    )

    op.create_table(
        "work_order_checklist",
        sa.Column("checklist_id", sa.Integer(), nullable=False),
        sa.Column("tenant_id", sa.Integer(), nullable=False),
        sa.Column("work_order_id", sa.Integer(), nullable=False),
        sa.Column("phase", sa.String(length=16), nullable=False),
        sa.Column("mileage", sa.Integer(), nullable=True),
        sa.Column("fuel_level", sa.String(length=32), nullable=True),
        sa.Column("damages_notes", sa.Text(), nullable=True),
        sa.Column("belongings_notes", sa.Text(), nullable=True),
        sa.Column("recorded_at", sa.DateTime(), nullable=False),
        sa.Column("recorded_by_user_id", sa.Integer(), nullable=True),
        sa.ForeignKeyConstraint(["recorded_by_user_id"], ["user.user_id"]),
        sa.ForeignKeyConstraint(
            ["tenant_id", "work_order_id"],
            ["work_order.tenant_id", "work_order.work_order_id"],
            name="fk_wo_checklist_work_order_tenant",
            onupdate="CASCADE",
        ),
        sa.PrimaryKeyConstraint("checklist_id"),
        sa.UniqueConstraint(
            "tenant_id",
            "work_order_id",
            "phase",
            name="uq_work_order_checklist_phase",
        ),
    )
    op.create_index(
        "ix_work_order_checklist_tenant_id", "work_order_checklist", ["tenant_id"]
    )
    op.create_index(
        "ix_work_order_checklist_work_order_id",
        "work_order_checklist",
        ["work_order_id"],
    )

    op.create_table(
        "payment",
        sa.Column("payment_id", sa.Integer(), nullable=False),
        sa.Column("tenant_id", sa.Integer(), nullable=False),
        sa.Column("work_order_id", sa.Integer(), nullable=False),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("method", sa.String(length=16), nullable=False),
        sa.Column("status", sa.String(length=16), nullable=False),
        sa.Column("paid_at", sa.DateTime(), nullable=False),
        sa.Column("notes", sa.String(length=255), nullable=True),
        sa.Column("recorded_by_user_id", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenant.tenant_id"]),
        sa.ForeignKeyConstraint(["recorded_by_user_id"], ["user.user_id"]),
        sa.ForeignKeyConstraint(
            ["tenant_id", "work_order_id"],
            ["work_order.tenant_id", "work_order.work_order_id"],
            name="fk_payment_work_order_tenant",
            onupdate="CASCADE",
        ),
        sa.PrimaryKeyConstraint("payment_id"),
        sa.UniqueConstraint(
            "tenant_id", "payment_id", name="uq_payment_tenant_payment_id"
        ),
    )
    op.create_index("ix_payment_tenant_id", "payment", ["tenant_id"])
    op.create_index("ix_payment_work_order_id", "payment", ["work_order_id"])
    op.create_index("ix_payment_paid_at", "payment", ["paid_at"])

    op.create_table(
        "receipt",
        sa.Column("receipt_id", sa.Integer(), nullable=False),
        sa.Column("tenant_id", sa.Integer(), nullable=False),
        sa.Column("payment_id", sa.Integer(), nullable=False),
        sa.Column("receipt_number", sa.String(length=32), nullable=False),
        sa.Column("body_text", sa.Text(), nullable=False),
        sa.Column("issued_at", sa.DateTime(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenant.tenant_id"]),
        sa.ForeignKeyConstraint(
            ["tenant_id", "payment_id"],
            ["payment.tenant_id", "payment.payment_id"],
            name="fk_receipt_payment_tenant",
            onupdate="CASCADE",
        ),
        sa.PrimaryKeyConstraint("receipt_id"),
        sa.UniqueConstraint(
            "tenant_id", "receipt_id", name="uq_receipt_tenant_receipt_id"
        ),
        sa.UniqueConstraint(
            "tenant_id", "payment_id", name="uq_receipt_tenant_payment_id"
        ),
    )
    op.create_index("ix_receipt_tenant_id", "receipt", ["tenant_id"])
    op.create_index("ix_receipt_payment_id", "receipt", ["payment_id"])


def downgrade() -> None:
    op.drop_table("receipt")
    op.drop_table("payment")
    op.drop_table("work_order_checklist")
    op.drop_table("work_order_status_history")
    op.drop_table("work_order_item")
    op.drop_table("work_order")
