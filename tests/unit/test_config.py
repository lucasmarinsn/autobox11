import importlib
from pathlib import Path
import tomllib

import pytest


PROJECT_ROOT = Path(__file__).resolve().parents[2]


def env_example_value(name: str) -> str:
    prefix = f"{name}="
    for line in (PROJECT_ROOT / ".env.example").read_text(encoding="utf-8").splitlines():
        if line.startswith(prefix):
            return line.removeprefix(prefix)
    raise AssertionError(f"{name} não existe em .env.example")


@pytest.fixture(autouse=True)
def restore_config_module(monkeypatch):
    yield
    monkeypatch.undo()

    import config.base

    importlib.reload(config.base)


def test_development_defaults_to_local_sqlite(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)

    import config.base

    module = importlib.reload(config.base)

    assert module.DevelopmentConfig.SQLALCHEMY_DATABASE_URI.startswith("sqlite:///")


def test_debug_mode_does_not_enable_sql_parameter_logging(app):
    assert app.config["DEBUG"] is True
    assert app.config["SQLALCHEMY_ECHO"] is False


def test_neon_auth_requires_explicit_opt_in(monkeypatch):
    monkeypatch.delenv("NEON_AUTH_ENABLED", raising=False)
    monkeypatch.setenv("NEON_AUTH_URL", "https://auth.example")

    import config.base

    module = importlib.reload(config.base)

    assert module.BaseConfig.NEON_AUTH_ENABLED is False


def test_env_example_keeps_external_auth_disabled_and_empty():
    assert env_example_value("NEON_AUTH_ENABLED") == "false"
    assert env_example_value("NEON_AUTH_URL") == ""
    assert env_example_value("NEON_AUTH_JWKS_URL") == ""
    assert env_example_value("NEON_AUTH_ISSUER") == ""
    assert env_example_value("NEON_AUTH_AUDIENCE") == ""


def test_production_rejects_incomplete_external_auth(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "s" * 32)
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@db/app")
    monkeypatch.setenv("NEON_AUTH_ENABLED", "true")
    monkeypatch.setenv("NEON_AUTH_URL", "https://auth.example")
    monkeypatch.setenv(
        "NEON_AUTH_JWKS_URL",
        "https://auth.example/.well-known/jwks.json",
    )
    monkeypatch.delenv("NEON_AUTH_ISSUER", raising=False)
    monkeypatch.delenv("NEON_AUTH_AUDIENCE", raising=False)

    import config.base

    module = importlib.reload(config.base)

    with pytest.raises(module.ConfigurationError) as error:
        module.ProductionConfig.validate_config()

    assert "NEON_AUTH_ISSUER" in str(error.value)
    assert "NEON_AUTH_AUDIENCE" in str(error.value)


def test_production_requires_https_for_external_auth(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "s" * 32)
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@db/app")
    monkeypatch.setenv("NEON_AUTH_ENABLED", "true")
    monkeypatch.setenv("NEON_AUTH_URL", "http://auth.example")
    monkeypatch.setenv(
        "NEON_AUTH_JWKS_URL",
        "http://keys.example/.well-known/jwks.json",
    )
    monkeypatch.setenv("NEON_AUTH_ISSUER", "https://auth.example")
    monkeypatch.setenv("NEON_AUTH_AUDIENCE", "autobox11")

    import config.base

    module = importlib.reload(config.base)

    with pytest.raises(module.ConfigurationError) as error:
        module.ProductionConfig.validate_config()

    assert "NEON_AUTH_URL deve usar HTTPS" in str(error.value)
    assert "NEON_AUTH_JWKS_URL deve usar HTTPS" in str(error.value)


def test_production_rejects_short_secret(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "curta")
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@db/app")

    import config.base

    module = importlib.reload(config.base)

    with pytest.raises(module.ConfigurationError, match="SECRET_KEY"):
        module.ProductionConfig.validate_config()


def test_production_rejects_env_example_secret(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", env_example_value("SECRET_KEY"))
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@db/app")

    import config.base

    with pytest.raises(config.base.ConfigurationError, match="SECRET_KEY"):
        config.base.ProductionConfig.validate_config()


def test_production_rejects_31_character_secret(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "s" * 31)
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@db/app")

    import config.base

    with pytest.raises(config.base.ConfigurationError, match="SECRET_KEY"):
        config.base.ProductionConfig.validate_config()


def test_production_accepts_32_character_secret(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "s" * 32)
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@db/app")

    import config.base

    assert config.base.ProductionConfig.validate_config() is None


def test_production_rejects_missing_database_url_only(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "s" * 32)
    monkeypatch.delenv("DATABASE_URL", raising=False)

    import config.base

    with pytest.raises(config.base.ConfigurationError) as error:
        config.base.ProductionConfig.validate_config()

    assert str(error.value) == "DATABASE_URL PostgreSQL é obrigatória em produção"


def test_production_accumulates_environment_errors(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "curta")
    monkeypatch.setenv("DATABASE_URL", "sqlite:///local.sqlite3")

    import config.base

    module = importlib.reload(config.base)

    with pytest.raises(module.ConfigurationError) as error:
        module.ProductionConfig.validate_config()

    assert "SECRET_KEY deve ter pelo menos 32 caracteres" in str(error.value)
    assert "DATABASE_URL PostgreSQL é obrigatória em produção" in str(error.value)


@pytest.mark.parametrize(
    "database_url",
    [
        "postgresql://u:p@db/app",
        "postgresql+psycopg2://u:p@db/app",
    ],
)
def test_production_accepts_psycopg2_urls(monkeypatch, database_url):
    monkeypatch.setenv("SECRET_KEY", "s" * 32)
    monkeypatch.setenv("DATABASE_URL", database_url)

    import config.base

    assert config.base.ProductionConfig.validate_config() is None


def test_production_rejects_psycopg3_url(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "s" * 32)
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:p@db/app")

    import config.base

    with pytest.raises(config.base.ConfigurationError, match="DATABASE_URL"):
        config.base.ProductionConfig.validate_config()


def test_runtime_dependencies_match_between_manifests():
    requirements_runtime = []
    for line in (PROJECT_ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if stripped == "# Testing":
            break
        if stripped and not stripped.startswith("#"):
            requirements_runtime.append(stripped)

    pyproject = tomllib.loads(
        (PROJECT_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    )

    assert pyproject["project"]["dependencies"] == requirements_runtime


@pytest.mark.parametrize(
    ("name", "expected_name"),
    [
        ("development", "DevelopmentConfig"),
        ("production", "ProductionConfig"),
        ("testing", "TestingConfig"),
        ("default", "DevelopmentConfig"),
        ("unknown", "DevelopmentConfig"),
    ],
)
def test_get_config_is_deterministic(name, expected_name):
    from config.base import get_config

    assert get_config(name).__name__ == expected_name
