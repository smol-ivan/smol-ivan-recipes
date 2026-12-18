"""Application settings, read from environment variables (and an optional local .env file)."""

from functools import lru_cache

from pydantic import Field, PostgresDsn, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: PostgresDsn

    # Small pool with generous timeouts: the target is a serverless Postgres that may need
    # several seconds to wake up, reached from Lambda functions that each hold their own pool.
    db_pool_size: int = Field(default=2, ge=1)
    db_max_overflow: int = Field(default=3, ge=0)
    db_pool_timeout: float = Field(default=30, gt=0)
    db_connect_timeout: float = Field(default=15, gt=0)
    db_pool_recycle: int = Field(default=300, ge=-1)
    db_use_null_pool: bool = False

    log_level: str = "INFO"

    # Deployment environment. "production" makes development-only tools, such as the seed,
    # refuse to run.
    app_env: str = "development"

    @field_validator("database_url", mode="before")
    @classmethod
    def use_asyncpg_driver(cls, value: object) -> object:
        """Accept plain postgresql:// URLs (as Neon and RDS hand them out) and select asyncpg."""
        if isinstance(value, str):
            for prefix in ("postgresql://", "postgres://"):
                if value.startswith(prefix):
                    return "postgresql+asyncpg://" + value.removeprefix(prefix)
        return value


@lru_cache
def get_settings() -> Settings:
    return Settings()
