"""Production entry point: process environment -> validated settings -> app.

Run with ``uvicorn day_backend.server:create_app --factory``. Nothing happens at import. Startup fails
closed on bad settings. The app opens no database connection until the first request that needs one.
Migrations stay explicit (see ``adapters/postgres/migrations.py``).
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
import json
import os
from pathlib import Path
from typing import Any

from fastapi import FastAPI

from day_backend.production import ConfigurationError, create_production_app, load_settings

_MAX_FILE_BYTES = 1_000_000
_MAX_TEXT = 200
_ENTRY_KEYS = {"movie_id", "theatre_id", "title", "venue"}


@dataclass(frozen=True)
class _Display:
    title: str
    venue: str


@dataclass(frozen=True)
class FileCatalog:
    """Reviewed meetup display text. Unknown refs show "Unavailable"; nothing is invented."""

    _by_ref: Mapping[tuple[str, str], _Display]

    def resolve_meetup(self, movie_id: str, theatre_id: str) -> _Display:
        return self._by_ref.get((movie_id, theatre_id), _Display("Unavailable", "Unavailable"))


def _text(value: Any) -> bool:
    return isinstance(value, str) and 0 < len(value.strip()) and len(value) <= _MAX_TEXT


def load_catalog_file(path: str) -> FileCatalog:
    """Read and validate the reviewed catalog file. Raises ``ConfigurationError``."""
    try:
        file = Path(path)
        if file.stat().st_size > _MAX_FILE_BYTES:
            raise ConfigurationError("DAY_CATALOG_FILE is too large.")
        data = json.loads(file.read_text(encoding="utf-8"))
    except ConfigurationError:
        raise
    except (OSError, ValueError):
        raise ConfigurationError("DAY_CATALOG_FILE could not be read as JSON.") from None
    entries = data.get("meetups") if isinstance(data, dict) else None
    if not isinstance(entries, list):
        raise ConfigurationError("DAY_CATALOG_FILE must contain a 'meetups' list.")
    by_ref: dict[tuple[str, str], _Display] = {}
    for entry in entries:
        if not isinstance(entry, dict) or set(entry) != _ENTRY_KEYS or not all(
            _text(entry[key]) for key in _ENTRY_KEYS
        ):
            raise ConfigurationError("DAY_CATALOG_FILE has an invalid meetup entry.")
        ref = (entry["movie_id"], entry["theatre_id"])
        if ref in by_ref:
            raise ConfigurationError("DAY_CATALOG_FILE has a duplicate meetup entry.")
        by_ref[ref] = _Display(entry["title"], entry["venue"])
    return FileCatalog(by_ref)


def create_app_from_environment(environ: Mapping[str, str]) -> FastAPI:
    settings = load_settings(environ)
    path = environ.get("DAY_CATALOG_FILE", "").strip()
    if not path:
        raise ConfigurationError("DAY_CATALOG_FILE is required.")
    catalog = load_catalog_file(path)
    dsn = settings.database_url

    def connect() -> Any:
        import psycopg

        return psycopg.connect(dsn, connect_timeout=5)

    return create_production_app(settings, catalog=catalog, connect=connect)


def create_app() -> FastAPI:
    """Factory for ``uvicorn --factory``; reads the real process environment."""
    return create_app_from_environment(os.environ)
