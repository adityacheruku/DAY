"""Reviewed meetup catalog read from the ``catalog_meetups`` table (migration 0006)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
import threading
import time
from typing import Any

_MAX_ROWS = 5000
_SQL = f"SELECT movie_id, theatre_id, title, venue FROM catalog_meetups LIMIT {_MAX_ROWS}"


@dataclass(frozen=True)
class CatalogDisplay:
    title: str
    venue: str


_UNAVAILABLE = CatalogDisplay("Unavailable", "Unavailable")


class DbCatalog:
    """Whole table cached for ``ttl_seconds``. Unknown refs show "Unavailable"; nothing is invented.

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
        self._rows: dict[tuple[str, str], CatalogDisplay] = {}
        self._loaded_at: float | None = None

    def resolve_meetup(self, movie_id: str, theatre_id: str) -> CatalogDisplay:
        with self._lock:
            now = self._clock()
            if self._loaded_at is None or now - self._loaded_at >= self._ttl:
                self._refresh(now)
            return self._rows.get((movie_id, theatre_id), _UNAVAILABLE)

    def _refresh(self, now: float) -> None:
        conn = None
        try:
            conn = self._connect()
            rows = conn.execute(_SQL).fetchall()
        except Exception:
            self._loaded_at = now  # back off for one TTL instead of retrying on every call
            return
        finally:
            if conn is not None:
                try:
                    conn.close()
                except Exception:
                    pass
        self._rows = {(m, t): CatalogDisplay(title, venue) for m, t, title, venue in rows}
        self._loaded_at = now
