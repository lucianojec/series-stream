from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings, loaded from environment variables."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore", case_sensitive=False)

    # Database
    database_url: str = "postgresql+psycopg://randomtv:randomtv@postgres:5432/randomtv"

    # JWT / auth
    jwt_secret: str = "change-me"
    jwt_algorithm: str = "HS256"
    access_token_expire_minutes: int = 1440

    # Initial admin user (seeded on first start)
    admin_username: str = "admin"
    admin_password: str = "admin"

    # Media
    media_root: str = "/media"
    media_url_prefix: str = "/media"

    # Programming: how many episodes of a series play before moving to the next.
    episodes_per_block: int = 4


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
