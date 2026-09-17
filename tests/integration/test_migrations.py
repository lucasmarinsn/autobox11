"""Integration tests for the production PostgreSQL Alembic chain."""
import os
import re
import runpy
from io import StringIO
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from alembic import command, context as alembic_context
from alembic.config import Config
from alembic.script import ScriptDirectory


PROJECT_ROOT = Path(__file__).resolve().parents[2]


def make_alembic_config() -> Config:
    """Build an isolated Alembic configuration for offline PostgreSQL output."""
    config = Config(str(PROJECT_ROOT / "alembic.ini"))
    config.set_main_option("script_location", str(PROJECT_ROOT / "migrations"))
    config.set_main_option(
        "sqlalchemy.url",
        "postgresql+psycopg2://autobox11:offline@localhost/autobox11",
    )
    return config


def render_upgrade_sql(revision: str) -> str:
    """Render an upgrade without connecting to a database."""
    config = make_alembic_config()
    output = StringIO()
    config.attributes["output_buffer"] = output
    with patch.dict(os.environ, {"DATABASE_URL": ""}):
        command.upgrade(config, revision, sql=True)
    return output.getvalue()


def table_definition(sql: str, table_name: str) -> str:
    """Extract one PostgreSQL CREATE TABLE body from rendered SQL."""
    match = re.search(
        rf"CREATE TABLE {re.escape(table_name)} \(\n(?P<body>.*?)\n\);",
        sql,
        re.DOTALL,
    )
    assert match is not None, f"Missing CREATE TABLE for {table_name}"
    return match.group("body")


def test_revision_chain_is_linear_from_legacy_baseline_to_head():
    script = ScriptDirectory.from_config(make_alembic_config())

    assert script.get_heads() == ["009"]
    assert [
        revision.revision for revision in script.walk_revisions(base="base", head="heads")
    ] == ["009", "008", "007", "006", "005", "004", "003", "002", "001", "000"]
    assert script.get_revision("001").down_revision == "000"
    assert script.get_revision("006").down_revision == "005"
    assert script.get_revision("007").down_revision == "006"
    assert script.get_revision("008").down_revision == "007"
    assert script.get_revision("009").down_revision == "008"


def test_legacy_baseline_contains_only_pre_multitenant_schema():
    sql = render_upgrade_sql("000")

    expected_tables = (
        'CREATE TABLE "user"',
        "CREATE TABLE customer",
        "CREATE TABLE service",
        "CREATE TABLE part",
        "CREATE TABLE job",
        "CREATE TABLE job_service",
        "CREATE TABLE job_part",
    )
    positions = [sql.index(table) for table in expected_tables]

    assert positions == sorted(positions)
    assert "tenant_id" not in sql
    assert "is_superadmin" not in sql
    assert "email_verified" not in sql
    assert "neon_auth_user_id" not in sql


def test_legacy_baseline_preserves_columns_defaults_and_indexes():
    sql = render_upgrade_sql("000")

    user = table_definition(sql, '"user"')
    customer = table_definition(sql, "customer")
    service = table_definition(sql, "service")
    part = table_definition(sql, "part")
    job = table_definition(sql, "job")
    job_service = table_definition(sql, "job_service")
    job_part = table_definition(sql, "job_part")

    assert "username VARCHAR(50) NOT NULL" in user
    assert "email VARCHAR(320)" in user
    assert "password_hash VARCHAR(255) NOT NULL" in user
    assert "is_active BOOLEAN DEFAULT true NOT NULL" in user
    assert "created_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL" in user
    assert "updated_at TIMESTAMP WITHOUT TIME ZONE DEFAULT now() NOT NULL" in user
    assert 'CREATE UNIQUE INDEX ix_user_username ON "user" (username)' in sql
    assert 'CREATE UNIQUE INDEX ix_user_email ON "user" (email)' in sql
    assert 'CREATE INDEX ix_user_role ON "user" (role)' in sql

    assert "first_name VARCHAR(25)" in customer
    assert "family_name VARCHAR(25) NOT NULL" in customer
    assert "email VARCHAR(320) NOT NULL" in customer
    assert "phone VARCHAR(11) NOT NULL" in customer
    assert "service_name VARCHAR(25) NOT NULL" in service
    assert "cost NUMERIC(5, 2) NOT NULL" in service
    assert "part_name VARCHAR(25) NOT NULL" in part
    assert "cost NUMERIC(5, 2) NOT NULL" in part
    assert "total_cost NUMERIC(6, 2)" in job
    assert "completed BOOLEAN DEFAULT false NOT NULL" in job
    assert "paid BOOLEAN DEFAULT false NOT NULL" in job
    assert "qty INTEGER DEFAULT '1' NOT NULL" in job_service
    assert "qty INTEGER DEFAULT '1' NOT NULL" in job_part


def test_legacy_baseline_preserves_foreign_keys_and_composite_keys():
    sql = render_upgrade_sql("000")

    job = table_definition(sql, "job")
    job_service = table_definition(sql, "job_service")
    job_part = table_definition(sql, "job_part")

    assert (
        "FOREIGN KEY(customer) REFERENCES customer (customer_id) "
        "ON UPDATE CASCADE"
    ) in job
    assert "PRIMARY KEY (job_id, service_id)" in job_service
    assert "PRIMARY KEY (job_id, part_id)" in job_part
    assert (
        "FOREIGN KEY(job_id) REFERENCES job (job_id) ON UPDATE CASCADE"
        in job_service
    )
    assert (
        "FOREIGN KEY(job_id) REFERENCES job (job_id) ON UPDATE CASCADE"
        in job_part
    )
    assert (
        "FOREIGN KEY(service_id) REFERENCES service (service_id) "
        "ON UPDATE CASCADE"
    ) in job_service
    assert (
        "FOREIGN KEY(part_id) REFERENCES part (part_id) ON UPDATE CASCADE"
    ) in job_part


def test_postgresql_offline_upgrade_compiles_complete_schema():
    sql = render_upgrade_sql("head")

    assert "CREATE TABLE tenant" in sql
    assert "ADD COLUMN is_superadmin BOOLEAN" in sql
    assert "ADD COLUMN email_verified BOOLEAN" in sql
    assert "ADD COLUMN neon_auth_user_id VARCHAR(255)" in sql
    assert (
        "CREATE UNIQUE INDEX ix_user_neon_auth_user_id "
        'ON "user" (neon_auth_user_id)'
    ) in sql
    assert "WHERE app_user.role IS NOT NULL" not in sql
    assert "ADD COLUMN tenant_id INTEGER" in sql
    assert "fk_job_service_job_tenant" in sql
    assert "fk_job_service_service_tenant" in sql
    assert "fk_job_part_job_tenant" in sql
    assert "fk_job_part_part_tenant" in sql
    assert "uq_job_tenant_job_id" in sql
    assert "uq_service_tenant_service_id" in sql
    assert "uq_part_tenant_part_id" in sql
    assert "Migration 006 blocked: cross-tenant or orphan job_service rows" in sql
    assert "-- Running upgrade 005 -> 006" in sql
    assert "-- Running upgrade 006 -> 007" in sql
    assert "-- Running upgrade 007 -> 008" in sql
    assert "CREATE TABLE vehicle" in sql
    assert "fk_vehicle_customer_tenant" in sql
    assert "uq_vehicle_tenant_plate" in sql
    assert "ADD COLUMN person_type" in sql
    assert "ADD COLUMN whatsapp" in sql
    assert "ADD COLUMN document" in sql
    assert "uq_customer_tenant_customer_id" in sql
    assert "uq_customer_tenant_document" in sql
    assert "CREATE TABLE estimate" in sql
    assert "CREATE TABLE estimate_item" in sql
    assert "CREATE TABLE estimate_decision" in sql
    assert "fk_estimate_customer_tenant" in sql
    assert "fk_estimate_vehicle_tenant" in sql
    assert "fk_estimate_item_estimate_tenant" in sql
    assert "fk_estimate_decision_estimate_tenant" in sql
    assert "uq_vehicle_tenant_vehicle_id" in sql
    assert "uq_estimate_tenant_estimate_id" in sql
    assert "-- Running upgrade 008 -> 009" in sql
    assert "CREATE TABLE work_order" in sql
    assert "CREATE TABLE work_order_item" in sql
    assert "CREATE TABLE work_order_status_history" in sql
    assert "CREATE TABLE work_order_checklist" in sql
    assert "CREATE TABLE payment" in sql
    assert "CREATE TABLE receipt" in sql
    assert "fk_work_order_customer_tenant" in sql
    assert "fk_payment_work_order_tenant" in sql
    assert "fk_receipt_payment_tenant" in sql


def test_external_database_url_preserves_percent_encoded_credentials():
    encoded_url = (
        "postgresql+psycopg2://autobox11:p%40ss%2Fword@localhost/autobox11"
    )
    config = make_alembic_config()
    output = StringIO()
    config.attributes["output_buffer"] = output

    with patch.dict(os.environ, {"DATABASE_URL": encoded_url}):
        command.upgrade(config, "head", sql=True)

    assert config.get_main_option("sqlalchemy.url") == encoded_url
    assert "-- Running upgrade 008 -> 009" in output.getvalue()


def test_offline_migrations_reject_non_postgresql_dialects():
    config = make_alembic_config()
    config.set_main_option("sqlalchemy.url", "sqlite:///:memory:")

    with patch.dict(os.environ, {"DATABASE_URL": ""}):
        with pytest.raises(RuntimeError, match="supports PostgreSQL only"):
            command.upgrade(config, "head", sql=True)


def test_online_migrations_reject_non_postgresql_before_connecting():
    config = make_alembic_config()
    config.set_main_option("sqlalchemy.url", "sqlite:///:memory:")

    with patch.dict(os.environ, {"DATABASE_URL": ""}):
        with patch(
            "sqlalchemy.engine.Engine.connect",
            side_effect=AssertionError("Unsupported dialect attempted a connection"),
        ):
            with pytest.raises(RuntimeError, match="supports PostgreSQL only"):
                command.upgrade(config, "head")


def test_online_postgresql_engine_uses_bounded_connection_timeout():
    config = make_alembic_config()
    fake_engine = MagicMock()
    fake_connection = MagicMock()
    fake_engine.connect.return_value.__enter__.return_value = fake_connection

    with patch.dict(
        os.environ,
        {"DATABASE_URL": "", "DB_CONNECT_TIMEOUT": "120"},
    ):
        with patch.object(alembic_context, "config", config, create=True):
            with patch.object(
                alembic_context, "is_offline_mode", return_value=False
            ):
                with patch.object(alembic_context, "configure"):
                    with patch.object(
                        alembic_context,
                        "begin_transaction",
                        return_value=MagicMock(),
                    ):
                        with patch.object(alembic_context, "run_migrations"):
                            with patch(
                                "sqlalchemy.engine_from_config",
                                return_value=fake_engine,
                            ) as engine_factory:
                                runpy.run_path(
                                    str(PROJECT_ROOT / "migrations" / "env.py"),
                                    run_name="alembic_env_timeout_test",
                                )

    assert engine_factory.call_args.kwargs["connect_args"] == {
        "connect_timeout": 30
    }
    fake_engine.connect.assert_called_once_with()
