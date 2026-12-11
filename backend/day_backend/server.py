"""Production entry point: process environment -> validated settings -> app.

Run with ``uvicorn day_backend.server:create_app --factory``. Nothing happens at import. Startup fails
closed on bad settings. The app opens no database connection until the first request that needs one.
Migrations stay explicit (see ``adapters/postgres/migrations.py``).
"""

from __future__ import annotations

from collections.abc import Mapping
import os
from typing import Any

from fastapi import FastAPI

from day_backend.adapters.postgres.catalog import DbCatalog
from day_backend.production import create_production_app, load_settings


def create_app_from_environment(environ: Mapping[str, str]) -> FastAPI:
    settings = load_settings(environ)
    dsn = settings.database_url

    def connect() -> Any:
        import psycopg

        return psycopg.connect(dsn, connect_timeout=5)

    return create_production_app(settings, catalog=DbCatalog(connect), connect=connect)


def create_app() -> FastAPI:
    """Factory for ``uvicorn --factory``; reads the real process environment."""
    return create_app_from_environment(os.environ)
