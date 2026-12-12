"""Reviewed catalog read from ``catalog_movies`` and ``catalog_theatres`` (migration 0008)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import threading
import time
from typing import Any

_MAX_ROWS = 5000
# Archived rows are included: existing meetups keep their names.
_MOVIES_SQL = f"SELECT movie_id, title FROM catalog_movies LIMIT {_MAX_ROWS}"
_THEATRES_SQL = f"SELECT theatre_id, name FROM catalog_theatres LIMIT {_MAX_ROWS}"


@dataclass(frozen=True)
class CatalogDisplay:
    title: str
    venue: str


_UNAVAILABLE = "Unavailable"


class DbCatalog:
    """Both tables cached for ``ttl_seconds``. Unknown refs show "Unavailable"; nothing is invented.

    If a refresh fails, the last good data is kept; with none, every ref shows "Unavailable".
    """

    def __init__(
        self,
        connect: Callable[[], Any],
        *,
        ttl_seconds: float = 30.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._connect = connect
        self._ttl = ttl_seconds
        self._clock = clock
        self._lock = threading.Lock()
        self._movies: dict[str, str] = {}
        self._theatres: dict[str, str] = {}
        self._loaded_at: float | None = None

    def resolve_meetup(self, movie_id: str, theatre_id: str) -> CatalogDisplay:
        with self._lock:
            now = self._clock()
            if self._loaded_at is None or now - self._loaded_at >= self._ttl:
                self._refresh(now)
            return CatalogDisplay(
                self._movies.get(movie_id, _UNAVAILABLE),
                self._theatres.get(theatre_id, _UNAVAILABLE),
            )

    def _refresh(self, now: float) -> None:
        conn = None
        try:
            conn = self._connect()
            movies = conn.execute(_MOVIES_SQL).fetchall()
            theatres = conn.execute(_THEATRES_SQL).fetchall()
        except Exception:
            self._loaded_at = now  # back off for one TTL instead of retrying on every call
            return
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
        self._movies = dict(movies)
        self._theatres = dict(theatres)
        self._loaded_at = now
