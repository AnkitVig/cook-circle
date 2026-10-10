from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    environment: str = "local"
    # Domain API connection: non-owner role without BYPASSRLS (set up in the identity feature).
    database_url: str = "postgresql+asyncpg://postgres:postgres@127.0.0.1:54322/postgres"
    # Migration/maintenance connection: separate owner role.
    migration_database_url: str | None = None
    supabase_url: str = "http://127.0.0.1:54321"
    jwt_audience: str = "authenticated"
    sentry_dsn: str | None = Field(default=None)


@lru_cache
def get_settings() -> Settings:
    return Settings()
