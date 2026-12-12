"""Reviewed catalog tables (migration 0008) and DbCatalog against real PostgreSQL."""

from __future__ import annotations

import uuid

import psycopg
import pytest

from day_backend.adapters.postgres.catalog import DbCatalog
from day_backend.adapters.postgres.migrations import apply_migrations


@pytest.fixture
def migrated(postgres_server):
    with postgres_server.connect() as conn:
        apply_migrations(conn)
    return postgres_server


def _movie(conn, movie_id: str, title: str) -> None:
    with conn.transaction():
        conn.execute("INSERT INTO catalog_movies (movie_id, title) VALUES (%s, %s)", (movie_id, title))


def _theatre(conn, theatre_id: str, name: str) -> None:
    with conn.transaction():
        conn.execute("INSERT INTO catalog_theatres (theatre_id, name) VALUES (%s, %s)", (theatre_id, name))


def test_catalog_reads_names_and_keeps_them_after_archiving(migrated) -> None:
    tag = uuid.uuid4().hex[:8]
    with migrated.connect() as conn:
        _movie(conn, f"m-{tag}", "Reviewed Film")
        _theatre(conn, f"t-{tag}", "Reviewed Hall")
        with conn.transaction():
            conn.execute("UPDATE catalog_movies SET active = false WHERE movie_id = %s", (f"m-{tag}",))
            conn.execute("UPDATE catalog_theatres SET active = false WHERE theatre_id = %s", (f"t-{tag}",))
    catalog = DbCatalog(migrated.connect)
    shown = catalog.resolve_meetup(f"m-{tag}", f"t-{tag}")
    assert (shown.title, shown.venue) == ("Reviewed Film", "Reviewed Hall")
    assert catalog.resolve_meetup("nope", "nope").title == "Unavailable"


@pytest.mark.parametrize("add", [_movie, _theatre])
@pytest.mark.parametrize(
    ("key", "name"),
    [("ok", ""), ("ok", "  "), ("ok", "x" * 201), (" k", "N"), ("k ", "N"), ("", "N")],
)
def test_tables_reject_bad_rows(migrated, add, key: str, name: str) -> None:
    with migrated.connect() as conn:
        with pytest.raises(psycopg.errors.CheckViolation):
            add(conn, key, name)


@pytest.mark.parametrize("add", [_movie, _theatre])
def test_tables_reject_repeated_ids(migrated, add) -> None:
    key = f"k-{uuid.uuid4().hex[:8]}"
    with migrated.connect() as conn:
        add(conn, key, "A")
        with pytest.raises(psycopg.errors.UniqueViolation):
            add(conn, key, "B")
