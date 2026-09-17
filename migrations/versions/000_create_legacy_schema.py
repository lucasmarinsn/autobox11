"""Create the legacy schema expected by the multi-tenant migrations.

Revision ID: 000
Revises: None
Create Date: 2026-09-16
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "000"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "user",
        sa.Column("user_id", sa.Integer(), primary_key=True),
        sa.Column("username", sa.String(50), nullable=False),
        sa.Column("email", sa.String(320), nullable=True),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("last_login", sa.DateTime(), nullable=True),
        sa.Column("role", sa.String(20), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_user_username", "user", ["username"], unique=True)
    op.create_index("ix_user_email", "user", ["email"], unique=True)
    op.create_index("ix_user_role", "user", ["role"])

    op.create_table(
        "customer",
        sa.Column("customer_id", sa.Integer(), primary_key=True),
        sa.Column("first_name", sa.String(25), nullable=True),
        sa.Column("family_name", sa.String(25), nullable=False),
        sa.Column("email", sa.String(320), nullable=False),
        sa.Column("phone", sa.String(11), nullable=False),
    )

    op.create_table(
        "service",
        sa.Column("service_id", sa.Integer(), primary_key=True),
        sa.Column("service_name", sa.String(25), nullable=False),
        sa.Column("cost", sa.Numeric(5, 2), nullable=False),
    )

    op.create_table(
        "part",
        sa.Column("part_id", sa.Integer(), primary_key=True),
        sa.Column("part_name", sa.String(25), nullable=False),
        sa.Column("cost", sa.Numeric(5, 2), nullable=False),
    )

    op.create_table(
        "job",
        sa.Column("job_id", sa.Integer(), primary_key=True),
        sa.Column("job_date", sa.Date(), nullable=False),
        sa.Column(
            "customer",
            sa.Integer(),
            sa.ForeignKey("customer.customer_id", onupdate="CASCADE"),
            nullable=False,
        ),
        sa.Column("total_cost", sa.Numeric(6, 2), nullable=True),
        sa.Column("completed", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("paid", sa.Boolean(), nullable=False, server_default=sa.false()),
    )

    op.create_table(
        "job_service",
        sa.Column(
            "job_id",
            sa.Integer(),
            sa.ForeignKey("job.job_id", onupdate="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "service_id",
            sa.Integer(),
            sa.ForeignKey("service.service_id", onupdate="CASCADE"),
            primary_key=True,
        ),
        sa.Column("qty", sa.Integer(), nullable=False, server_default="1"),
    )

    op.create_table(
        "job_part",
        sa.Column(
            "job_id",
            sa.Integer(),
            sa.ForeignKey("job.job_id", onupdate="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "part_id",
            sa.Integer(),
            sa.ForeignKey("part.part_id", onupdate="CASCADE"),
            primary_key=True,
        ),
        sa.Column("qty", sa.Integer(), nullable=False, server_default="1"),
    )


def downgrade() -> None:
    op.drop_table("job_part")
    op.drop_table("job_service")
    op.drop_table("job")
    op.drop_table("part")
    op.drop_table("service")
    op.drop_table("customer")
    op.drop_table("user")
