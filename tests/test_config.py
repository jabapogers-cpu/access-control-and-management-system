"""тесты настроек"""
from pathlib import Path

from app.config import Settings


def test_settings_ignore_variables_for_docker_compose(tmp_path: Path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "DATABASE_URL=postgresql+psycopg://skud:skud@localhost:5432/skud\n"
        "SECRET_KEY=test-secret\n"
        "POSTGRES_USER=skud\n"
        "POSTGRES_PASSWORD=skud\n"
        "POSTGRES_DB=skud\n",
        encoding="utf-8",
    )

    settings = Settings(_env_file=env_file)

    assert settings.secret_key
    assert settings.database_url


def test_settings_have_defaults_for_services() -> None:
    """адреса очереди, redis и clickhouse имеют значения по умолчанию"""
    settings = Settings(database_url="sqlite://", secret_key="x", _env_file=None)
    assert settings.rabbitmq_url.startswith("amqp://")
    assert settings.redis_url.startswith("redis://")
    assert settings.clickhouse_port == 8123
