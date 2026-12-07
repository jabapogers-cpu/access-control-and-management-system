"""настройки приложения. читаются из файла .env в корне проекта"""
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str
    secret_key: str

    # хранилище фотографий (значения по умолчанию подходят для docker-compose)
    s3_endpoint: str = "localhost:9000"
    s3_access_key: str = "minioadmin"
    s3_secret_key: str = "minioadmin"
    s3_bucket: str = "skud-photos"
    s3_secure: bool = False

    # очередь событий (rabbitmq) и брокер фоновых задач (redis)
    rabbitmq_url: str = "amqp://guest:guest@localhost:5672/"
    redis_url: str = "redis://localhost:6379/0"

    # журнал событий (clickhouse, подключение по http)
    clickhouse_host: str = "localhost"
    clickhouse_port: int = 8123
    clickhouse_user: str = "default"
    clickhouse_password: str = ""
    clickhouse_db: str = "default"

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",  # в .env есть переменные для docker compose (postgres_user и др.), приложению они не нужны
    )


settings = Settings()
