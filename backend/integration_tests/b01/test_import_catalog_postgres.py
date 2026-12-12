"""Issue #30: the generated SQL on real PostgreSQL."""

from __future__ import annotations

import uuid

import psycopg
import pytest

from day_backend.adapters.postgres.migrations import apply_migrations
from import_catalog import main


@pytest.fixture
def migrated(postgres_server):
    with postgres_server.connect() as conn:
        apply_migrations(conn)
    return postgres_server


def _generate(tmp_path, movies: str, theatres: str) -> str:
    (tmp_path / "movies.csv").write_text("movie_id,title,active\n" + movies, encoding="utf-8")
    (tmp_path / "theatres.csv").write_text("theatre_id,name,timezone,active\n" + theatres, encoding="utf-8")
    out = tmp_path / "catalog.sql"
    assert main([
        "--movies", str(tmp_path / "movies.csv"), "--theatres", str(tmp_path / "theatres.csv"),
        "--checked-on", "2026-12-12", "--out", str(out),
    ]) == 0
    return out.read_text(encoding="utf-8")


def _apply(server, sql: str) -> None:
    with server.connect() as conn:
        conn.autocommit = True  # the script brings its own BEGIN and COMMIT
        conn.execute(sql)


def _rows(server, tag: str):
    with server.connect() as conn:
        return (
            conn.execute(
                "SELECT movie_id, title, active FROM catalog_movies WHERE movie_id LIKE %s ORDER BY 1",
                (f"%{tag}",),
            ).fetchall(),
            conn.execute(
                "SELECT theatre_id, name, timezone, active FROM catalog_theatres WHERE theatre_id LIKE %s ORDER BY 1",
                (f"%{tag}",),
            ).fetchall(),
        )


def test_load_then_reload_updates_and_keeps_missing_rows(migrated, tmp_path) -> None:
    tag = uuid.uuid4().hex[:8]
    _apply(migrated, _generate(
        tmp_path,
        f"a-{tag},Ravi's \\ Day; --,true\nb-{tag},Old,true\n",
        f"t-{tag},Hall,Asia/Kolkata,true\n",
    ))
    _apply(migrated, _generate(
        tmp_path, f"b-{tag},Old,false\n", f"t-{tag},New Hall,Asia/Dubai,true\n"
    ))
    movies, theatres = _rows(migrated, tag)
    assert movies == [(f"a-{tag}", "Ravi's \\ Day; --", True), (f"b-{tag}", "Old", False)]
    assert theatres == [(f"t-{tag}", "New Hall", "Asia/Dubai", True)]


def test_a_statement_that_fails_leaves_both_tables_unchanged(migrated, tmp_path) -> None:
    tag = uuid.uuid4().hex[:8]
    sql = _generate(tmp_path, f"a-{tag},Film,true\n", f"t-{tag},Hall,Asia/Kolkata,true\n")
    broken = sql.replace("COMMIT;", "SELECT 1/0;\nCOMMIT;")
    with pytest.raises(psycopg.errors.DivisionByZero):
        _apply(migrated, broken)
    assert _rows(migrated, tag) == ([], [])
