"""Regression tests for database engine configuration."""
from flask import Flask

from app import _configure_database


class PostgreSQLConfig:
    DB_SSLMODE = "disable"
    DB_CONNECT_TIMEOUT = "120"


class SQLiteConfig:
    DB_SSLMODE = "disable"


def test_postgresql_connection_timeout_is_explicit_and_bounded(monkeypatch):
    monkeypatch.setenv(
        "DATABASE_URL",
        "postgresql+psycopg2://autobox11@db:5432/autobox11",
    )
    app = Flask(__name__)

    _configure_database(app, PostgreSQLConfig)

    connect_args = app.config["SQLALCHEMY_ENGINE_OPTIONS"]["connect_args"]
    assert connect_args["connect_timeout"] == 30
    assert "sslmode" not in connect_args


def test_sqlite_does_not_receive_psycopg2_connection_options(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "sqlite:///:memory:")
    app = Flask(__name__)

    _configure_database(app, SQLiteConfig)

    assert "SQLALCHEMY_ENGINE_OPTIONS" not in app.config
