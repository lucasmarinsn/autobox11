"""Static integration checks for container configuration."""
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[2]


def test_compose_keeps_database_password_out_of_connection_url():
    compose = (PROJECT_ROOT / "docker-compose.yml").read_text(encoding="utf-8")

    assert "DATABASE_URL: postgresql://autobox11@db:5432/autobox11" in compose
    assert "PGPASSWORD: ${POSTGRES_PASSWORD}" in compose
    assert "DB_CONNECT_TIMEOUT: 5" in compose
    assert "postgresql://autobox11:${POSTGRES_PASSWORD}@" not in compose
    assert "POSTGRES_PASSWORD: ${POSTGRES_PASSWORD:?Defina POSTGRES_PASSWORD}" in compose


def test_compose_isolates_app_and_database_on_internal_backend_network():
    compose = (PROJECT_ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    database_service, app_and_later = compose.split("\n  app:", maxsplit=1)
    app_service = app_and_later.split("\nvolumes:", maxsplit=1)[0]

    assert "    networks:\n      - backend" in database_service
    assert "- egress" not in database_service
    assert "    networks:\n      - backend\n      - egress" in app_service
    assert "\nnetworks:\n  backend:\n    internal: true\n" in compose
    assert "  egress:\n" in compose
