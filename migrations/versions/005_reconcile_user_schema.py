"""Add the Neon Auth user identifier present in the application model.

Revision ID: 005
Revises: 004
Create Date: 2026-09-16
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "005"
down_revision: Union[str, None] = "004"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "user",
        sa.Column("neon_auth_user_id", sa.String(255), nullable=True),
    )
    op.create_index(
        "ix_user_neon_auth_user_id",
        "user",
        ["neon_auth_user_id"],
        unique=True,
    )


def downgrade() -> None:
    op.drop_index("ix_user_neon_auth_user_id", table_name="user")
    op.drop_column("user", "neon_auth_user_id")
