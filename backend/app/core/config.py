"""Application configuration loaded from environment variables."""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Global settings for Athena API and Worker processes."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    app_name: str = "athena"
    app_env: str = "development"
    app_debug: bool = True
    app_host: str = "0.0.0.0"
    app_port: int = 8000

    # Security
    jwt_secret_key: str = "change-me-in-production-jwt-secret"
    jwt_algorithm: str = "HS256"
    jwt_access_token_expire_minutes: int = 1440
    master_encryption_key: str = "change-me-in-production-32-byte-base64-key"

    # PostgreSQL + pgvector
    database_url: str = "postgresql+asyncpg://athena:athena_dev_password@localhost:5432/athena"
    db_pool_size: int = 20
    db_max_overflow: int = 40

    # Redis (Cache, Rate Limiting, Redis Streams)
    redis_url: str = "redis://localhost:6379/0"

    # Storage
    storage_backend: str = "local"
    local_storage_path: str = "./data/uploads"

    # Runtime defaults
    runtime_default_max_steps: int = 12
    runtime_default_timeout_seconds: int = 120
    runtime_tool_timeout_seconds: int = 30

    # Guest / Demo mode switch
    enable_demo_mode: bool = True


@lru_cache
def get_settings() -> Settings:
    """Return cached application settings singleton."""
    return Settings()
