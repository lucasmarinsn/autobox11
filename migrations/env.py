"""Alembic environment configuration"""
import os
import sys
from logging.config import fileConfig

from sqlalchemy import engine_from_config, pool
from sqlalchemy.engine import make_url
from alembic import context

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.extensions import db, Base
from app import _bounded_connect_timeout, create_app

# Alembic Config object
config = context.config

# Setup logging
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# Get database URL from environment
database_url = os.environ.get('DATABASE_URL', '')
if database_url.startswith('postgres://'):
    database_url = database_url.replace('postgres://', 'postgresql://', 1)

if database_url:
    # ConfigParser treats percent signs as interpolation markers. Doubling
    # them only escapes storage; get_main_option() returns the original URL.
    config.set_main_option('sqlalchemy.url', database_url.replace('%', '%%'))

# Import all models so Alembic can detect them
from app.models import (
    Tenant, TenantMembership, Customer, Job, JobService, JobPart,
    Service, Part, User, Inventory, InventoryTransaction, Subscription
)

target_metadata = Base.metadata


def require_postgresql(dialect_name: str) -> None:
    """Reject unsupported databases before applying production migrations."""
    if dialect_name != "postgresql":
        raise RuntimeError(
            "The production Alembic chain supports PostgreSQL only; "
            f"received dialect {dialect_name!r}."
        )


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode."""
    url = config.get_main_option("sqlalchemy.url")
    require_postgresql(make_url(url).get_backend_name())
    configure_options = dict(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    if output_buffer := config.attributes.get("output_buffer"):
        configure_options["output_buffer"] = output_buffer
    context.configure(**configure_options)

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode."""
    section = config.get_section(config.config_ini_section, {})
    require_postgresql(make_url(section["sqlalchemy.url"]).get_backend_name())
    connectable = engine_from_config(
        section,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
        connect_args={
            "connect_timeout": _bounded_connect_timeout(
                os.environ.get("DB_CONNECT_TIMEOUT", 5)
            )
        },
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
