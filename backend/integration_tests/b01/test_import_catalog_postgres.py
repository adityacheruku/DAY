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


def _generate(tmp_path, movies: str, theatres: str, *extra: str) -> str:
    (tmp_path / "movies.csv").write_text("movie_id,title,active\n" + movies, encoding="utf-8")
    (tmp_path / "theatres.csv").write_text("theatre_id,name,timezone,active\n" + theatres, encoding="utf-8")
    out = tmp_path / "catalog.sql"
    assert main([
        "--movies", str(tmp_path / "movies.csv"), "--theatres", str(tmp_path / "theatres.csv"),
        "--checked-on", "2026-12-12", "--out", str(out), *extra,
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
        tmp_path, f"b-{tag},Old,false\n", f"t-{tag},New Hall,Asia/Dubai,true\n", "--allow-changes"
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


@pytest.mark.parametrize(
    ("movie", "theatre"),
    [
        ("Other Film,true", "Hall,Asia/Kolkata,true"),
        ("Film,true", "Other Hall,Asia/Kolkata,true"),
        ("Film,true", "Hall,Asia/Dubai,true"),
    ],
)
def test_reload_cannot_rename_an_existing_id_without_the_flag(migrated, tmp_path, movie, theatre) -> None:
    tag = uuid.uuid4().hex[:8]
    _apply(migrated, _generate(tmp_path, f"a-{tag},Film,true\n", f"t-{tag},Hall,Asia/Kolkata,true\n"))
    with pytest.raises(psycopg.errors.NotNullViolation):
        _apply(migrated, _generate(
            tmp_path, f"n-{tag},New,true\na-{tag},{movie}\n", f"t-{tag},{theatre}\n"
        ))
    assert _rows(migrated, tag) == (
        [(f"a-{tag}", "Film", True)], [(f"t-{tag}", "Hall", "Asia/Kolkata", True)]
    )


def test_reload_can_hide_a_row_without_the_flag(migrated, tmp_path) -> None:
    tag = uuid.uuid4().hex[:8]
    _apply(migrated, _generate(tmp_path, f"a-{tag},Film,true\n", f"t-{tag},Hall,Asia/Kolkata,true\n"))
    _apply(migrated, _generate(tmp_path, f"a-{tag},Film,false\n", f"t-{tag},Hall,Asia/Kolkata,false\n"))
    movies, theatres = _rows(migrated, tag)
    assert movies[0][2] is False and theatres[0][3] is False
