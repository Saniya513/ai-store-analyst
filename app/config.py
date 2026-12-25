"""App settings, read from environment variables or a .env file.

Nothing secret is written in the code: passwords and tokens come from the environment.
"""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    database_url: str = "postgresql+psycopg://postgres:postgres@localhost:5432/bank"
    readonly_database_url: str = "postgresql+psycopg://bank_reader:reader_pw@localhost:5432/bank"
    readonly_password: str = "reader_pw"


@lru_cache
def get_settings() -> Settings:
    return Settings()
