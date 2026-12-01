"""Application configuration loaded exclusively from environment variables."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    app_name: str = os.getenv("APP_NAME", "TicketHub")
    app_env: str = os.getenv("APP_ENV", "development")
    app_version: str = os.getenv("APP_VERSION", "0.1.0")
    database_path: str = os.getenv("DATABASE_PATH", "tickethub.db")


def get_settings() -> Settings:
    """Return fresh settings from the current environment (helpful in tests)."""
    return Settings(
        app_name=os.getenv("APP_NAME", "TicketHub"),
        app_env=os.getenv("APP_ENV", "development"),
        app_version=os.getenv("APP_VERSION", "0.1.0"),
        database_path=os.getenv("DATABASE_PATH", "tickethub.db"),
    )
