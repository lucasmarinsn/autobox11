"""
Add vehicle table and Brazilian customer fields (PF/PJ).

Revision ID: 007
Revises: 006
Create Date: 2026-09-17
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "007"
down_revision: Union[str, None] = "006"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "customer",
        sa.Column("person_type", sa.String(length=2), nullable=False, server_default="pf"),
    )
    op.add_column("customer", sa.Column("whatsapp", sa.String(length=11), nullable=True))
    op.add_column("customer", sa.Column("document", sa.String(length=14), nullable=True))
    op.alter_column(
        "customer",
        "first_name",
        existing_type=sa.String(length=25),
        type_=sa.String(length=80),
        existing_nullable=True,
    )
    op.alter_column(
        "customer",
        "family_name",
        existing_type=sa.String(length=25),
        type_=sa.String(length=120),
        existing_nullable=False,
    )

    op.create_unique_constraint(
        "uq_customer_tenant_customer_id", "customer", ["tenant_id", "customer_id"]
    )
    op.create_unique_constraint(
        "uq_customer_tenant_document", "customer", ["tenant_id", "document"]
    )

    op.create_table(
        "vehicle",
        sa.Column("vehicle_id", sa.Integer(), nullable=False),
        sa.Column("tenant_id", sa.Integer(), nullable=False),
        sa.Column("customer_id", sa.Integer(), nullable=False),
        sa.Column("plate", sa.String(length=8), nullable=False),
        sa.Column("make", sa.String(length=50), nullable=False),
        sa.Column("model", sa.String(length=50), nullable=False),
        sa.Column("year", sa.Integer(), nullable=True),
        sa.Column("color", sa.String(length=30), nullable=True),
        sa.Column("mileage", sa.Integer(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenant.tenant_id"]),
        sa.ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customer.tenant_id", "customer.customer_id"],
            name="fk_vehicle_customer_tenant",
            onupdate="CASCADE",
        ),
        sa.PrimaryKeyConstraint("vehicle_id"),
        sa.UniqueConstraint("tenant_id", "plate", name="uq_vehicle_tenant_plate"),
    )
    op.create_index("ix_vehicle_tenant_id", "vehicle", ["tenant_id"])
    op.create_index("ix_vehicle_customer_id", "vehicle", ["customer_id"])

    op.alter_column("customer", "person_type", server_default=None)


def downgrade() -> None:
    op.drop_index("ix_vehicle_customer_id", table_name="vehicle")
    op.drop_index("ix_vehicle_tenant_id", table_name="vehicle")
    op.drop_table("vehicle")

    op.drop_constraint("uq_customer_tenant_document", "customer", type_="unique")
    op.drop_constraint("uq_customer_tenant_customer_id", "customer", type_="unique")

    op.alter_column(
        "customer",
        "family_name",
        existing_type=sa.String(length=120),
        type_=sa.String(length=25),
        existing_nullable=False,
    )
    op.alter_column(
        "customer",
        "first_name",
        existing_type=sa.String(length=80),
        type_=sa.String(length=25),
        existing_nullable=True,
    )
    op.drop_column("customer", "document")
    op.drop_column("customer", "whatsapp")
    op.drop_column("customer", "person_type")
