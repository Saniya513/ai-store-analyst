"""Database connections.

There are two: an admin one for setup, and a read-only one that the AI's SQL runs on.
"""
from functools import lru_cache

from sqlalchemy import Engine, create_engine, text

from app.config import get_settings


@lru_cache
def admin_engine() -> Engine:
    return create_engine(get_settings().database_url, pool_pre_ping=True)


@lru_cache
def readonly_engine() -> Engine:
    return create_engine(get_settings().readonly_database_url, pool_pre_ping=True)


def database_ok() -> bool:
    try:
        with admin_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False
