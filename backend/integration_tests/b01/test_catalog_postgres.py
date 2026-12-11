"""Issue #26: reviewed catalog table (migration 0006) and DbCatalog against real PostgreSQL."""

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


def _insert(conn, movie_id: str, theatre_id: str, title: str, venue: str) -> None:
    with conn.transaction():
        conn.execute(
            "INSERT INTO catalog_meetups (movie_id, theatre_id, title, venue) VALUES (%s, %s, %s, %s)",
            (movie_id, theatre_id, title, venue),
        )


def test_catalog_adapter_reads_rows_and_marks_unknown_unavailable(migrated) -> None:
    tag = uuid.uuid4().hex[:8]
    with migrated.connect() as conn:
        _insert(conn, f"m-{tag}", f"t-{tag}", "Reviewed Film", "Reviewed Hall")
    try:
        catalog = DbCatalog(migrated.connect)
        shown = catalog.resolve_meetup(f"m-{tag}", f"t-{tag}")
        assert (shown.title, shown.venue) == ("Reviewed Film", "Reviewed Hall")
        assert catalog.resolve_meetup("nope", "nope").title == "Unavailable"
    finally:
        with migrated.connect() as conn:
            with conn.transaction():
                conn.execute("DELETE FROM catalog_meetups WHERE movie_id = %s", (f"m-{tag}",))


@pytest.mark.parametrize(
    ("movie_id", "theatre_id", "title", "venue"),
    [
        ("m", "t", "", "V"),
        ("m", "t", "T", "  "),
        ("m", "t", "x" * 201, "V"),
        (" m", "t", "T", "V"),
        ("m", "t ", "T", "V"),
        ("", "t", "T", "V"),
    ],
)
def test_table_rejects_bad_rows(migrated, movie_id: str, theatre_id: str, title: str, venue: str) -> None:
    with migrated.connect() as conn:
        with pytest.raises(psycopg.errors.CheckViolation):
            _insert(conn, movie_id, theatre_id, title, venue)


def test_table_rejects_duplicate_refs(migrated) -> None:
    tag = uuid.uuid4().hex[:8]
    with migrated.connect() as conn:
        _insert(conn, f"m-{tag}", "t", "A", "V")
        try:
            with pytest.raises(psycopg.errors.UniqueViolation):
                _insert(conn, f"m-{tag}", "t", "B", "V")
        finally:
            with conn.transaction():
                conn.execute("DELETE FROM catalog_meetups WHERE movie_id = %s", (f"m-{tag}",))
