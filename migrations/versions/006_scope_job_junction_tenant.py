"""
Scope job_service and job_part with tenant_id and composite FKs.

Revision ID: 006
Revises: 005
Create Date: 2026-09-17

Documented limitation retained intentionally:
- Legacy single-column FKs on job.customer, inventory.part_id, and
  inventory_transaction.inventory_id are not rewritten here.
- Constraint names on pre-006 schemas may differ across environments;
  this revision only drops the well-known junction FK names created by 000.
- Application ORM remains fail-closed for parental tenant checks until a
  future migration can introduce composite FKs for those columns.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "006"
down_revision: Union[str, None] = "005"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Targets for composite foreign keys.
    op.create_unique_constraint("uq_job_tenant_job_id", "job", ["tenant_id", "job_id"])
    op.create_unique_constraint(
        "uq_service_tenant_service_id", "service", ["tenant_id", "service_id"]
    )
    op.create_unique_constraint(
        "uq_part_tenant_part_id", "part", ["tenant_id", "part_id"]
    )

    op.add_column("job_service", sa.Column("tenant_id", sa.Integer(), nullable=True))
    op.add_column("job_part", sa.Column("tenant_id", sa.Integer(), nullable=True))

    op.execute(
        """
        UPDATE job_service AS js
        SET tenant_id = j.tenant_id
        FROM job AS j
        WHERE js.job_id = j.job_id
        """
    )
    op.execute(
        """
        UPDATE job_part AS jp
        SET tenant_id = j.tenant_id
        FROM job AS j
        WHERE jp.job_id = j.job_id
        """
    )

    # Fail closed when junction rows disagree with job/service/part tenants.
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1
                FROM job_service js
                LEFT JOIN job j ON j.job_id = js.job_id
                LEFT JOIN service s ON s.service_id = js.service_id
                WHERE js.tenant_id IS NULL
                   OR j.tenant_id IS NULL
                   OR s.tenant_id IS NULL
                   OR js.tenant_id <> j.tenant_id
                   OR js.tenant_id <> s.tenant_id
            ) THEN
                RAISE EXCEPTION
                    'Migration 006 blocked: cross-tenant or orphan job_service rows';
            END IF;

            IF EXISTS (
                SELECT 1
                FROM job_part jp
                LEFT JOIN job j ON j.job_id = jp.job_id
                LEFT JOIN part p ON p.part_id = jp.part_id
                WHERE jp.tenant_id IS NULL
                   OR j.tenant_id IS NULL
                   OR p.tenant_id IS NULL
                   OR jp.tenant_id <> j.tenant_id
                   OR jp.tenant_id <> p.tenant_id
            ) THEN
                RAISE EXCEPTION
                    'Migration 006 blocked: cross-tenant or orphan job_part rows';
            END IF;
        END $$;
        """
    )

    op.drop_constraint("job_service_job_id_fkey", "job_service", type_="foreignkey")
    op.drop_constraint("job_service_service_id_fkey", "job_service", type_="foreignkey")
    op.drop_constraint("job_part_job_id_fkey", "job_part", type_="foreignkey")
    op.drop_constraint("job_part_part_id_fkey", "job_part", type_="foreignkey")

    op.alter_column("job_service", "tenant_id", nullable=False)
    op.alter_column("job_part", "tenant_id", nullable=False)

    op.create_index("ix_job_service_tenant_id", "job_service", ["tenant_id"])
    op.create_index("ix_job_part_tenant_id", "job_part", ["tenant_id"])

    op.create_foreign_key(
        "fk_job_service_job_tenant",
        "job_service",
        "job",
        ["tenant_id", "job_id"],
        ["tenant_id", "job_id"],
        onupdate="CASCADE",
    )
    op.create_foreign_key(
        "fk_job_service_service_tenant",
        "job_service",
        "service",
        ["tenant_id", "service_id"],
        ["tenant_id", "service_id"],
        onupdate="CASCADE",
    )
    op.create_foreign_key(
        "fk_job_part_job_tenant",
        "job_part",
        "job",
        ["tenant_id", "job_id"],
        ["tenant_id", "job_id"],
        onupdate="CASCADE",
    )
    op.create_foreign_key(
        "fk_job_part_part_tenant",
        "job_part",
        "part",
        ["tenant_id", "part_id"],
        ["tenant_id", "part_id"],
        onupdate="CASCADE",
    )


def downgrade() -> None:
    op.drop_constraint("fk_job_part_part_tenant", "job_part", type_="foreignkey")
    op.drop_constraint("fk_job_part_job_tenant", "job_part", type_="foreignkey")
    op.drop_constraint("fk_job_service_service_tenant", "job_service", type_="foreignkey")
    op.drop_constraint("fk_job_service_job_tenant", "job_service", type_="foreignkey")

    op.drop_index("ix_job_part_tenant_id", table_name="job_part")
    op.drop_index("ix_job_service_tenant_id", table_name="job_service")

    op.create_foreign_key(
        "job_part_part_id_fkey",
        "job_part",
        "part",
        ["part_id"],
        ["part_id"],
        onupdate="CASCADE",
    )
    op.create_foreign_key(
        "job_part_job_id_fkey",
        "job_part",
        "job",
        ["job_id"],
        ["job_id"],
        onupdate="CASCADE",
    )
    op.create_foreign_key(
        "job_service_service_id_fkey",
        "job_service",
        "service",
        ["service_id"],
        ["service_id"],
        onupdate="CASCADE",
    )
    op.create_foreign_key(
        "job_service_job_id_fkey",
        "job_service",
        "job",
        ["job_id"],
        ["job_id"],
        onupdate="CASCADE",
    )

    op.drop_column("job_part", "tenant_id")
    op.drop_column("job_service", "tenant_id")

    op.drop_constraint("uq_part_tenant_part_id", "part", type_="unique")
    op.drop_constraint("uq_service_tenant_service_id", "service", type_="unique")
    op.drop_constraint("uq_job_tenant_job_id", "job", type_="unique")
