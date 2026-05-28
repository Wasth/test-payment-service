"""Application settings."""

from functools import lru_cache
from urllib.parse import urlsplit, urlunsplit

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "payment-service"
    app_version: str = "0.1.0"
    environment: str = "local"
    api_host: str = "0.0.0.0"
    api_port: int = 8000
    api_key: str = Field(default="change-me", alias="API_KEY")
    database_url: str = Field(
        default="postgresql+asyncpg://payment:payment@localhost:5432/payment_service",
        alias="DATABASE_URL",
    )
    rabbitmq_url: str = Field(
        default="amqp://guest:guest@localhost:5672/",
        alias="RABBITMQ_URL",
    )

    @property
    def sync_database_url(self) -> str:
        """Return a synchronous SQLAlchemy URL for Alembic."""

        parts = urlsplit(self.database_url)
        scheme = parts.scheme.replace("+asyncpg", "+psycopg")
        return urlunsplit((scheme, parts.netloc, parts.path, parts.query, parts.fragment))


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings."""

    return Settings()
