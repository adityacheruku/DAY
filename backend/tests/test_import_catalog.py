"""Issue #30: CSV files -> one SQL transaction for the movie and theatre lists."""

from __future__ import annotations

from pathlib import Path

import pytest

from import_catalog import main

MOVIES = "movie_id,title,active\nm-1,Glass Comet,true\nm-2,\"Ravi's Day, Part 2\",false\n"
THEATRES = "theatre_id,name,timezone,active\nt-1,\"Lantern Hall, Kukatpally\",Asia/Kolkata,true\n"


def _run(tmp_path: Path, *, movies: str | None = None, theatres: str | None = None) -> tuple[int, Path]:
    out = tmp_path / "catalog.sql"
    args = ["--checked-on", "2026-12-12", "--out", str(out)]
    for flag, text in (("--movies", movies), ("--theatres", theatres)):
        if text is not None:
            path = tmp_path / f"{flag[2:]}.csv"
            path.write_text(text, encoding="utf-8", newline="")
            args += [flag, str(path)]
    return main(args), out


def test_valid_files_write_one_transaction(tmp_path) -> None:
    code, out = _run(tmp_path, movies=MOVIES, theatres=THEATRES)
    sql = out.read_text(encoding="utf-8")
    assert code == 0
    lines = sql.splitlines()
    assert lines.count("BEGIN;") == lines.count("COMMIT;") == 1
    assert "SET LOCAL standard_conforming_strings = on;" in lines
    assert "2026-12-12" in sql
    assert "('m-2', 'Ravi''s Day, Part 2', false)" in sql
    assert "('t-1', 'Lantern Hall, Kukatpally', 'Asia/Kolkata', true)" in sql
    assert "DELETE" not in sql.upper()


def test_one_list_alone_and_an_excel_byte_order_mark_are_accepted(tmp_path) -> None:
    code, out = _run(tmp_path, movies="﻿" + MOVIES)
    assert code == 0
    assert "catalog_theatres" not in out.read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("kind", "row", "message"),
    [
        ("movies", "m-3,,true", "title"),
        ("movies", "m-3,   ,true", "title"),
        ("movies", ",Film,true", "movie_id"),
        ("movies", " m-3,Film,true", "movie_id"),
        ("movies", "x" * 129 + ",Film,true", "movie_id"),
        ("movies", "m-3," + "x" * 201 + ",true", "title"),
        ("movies", "m-3,Fi\x00lm,true", "title"),
        ("movies", "m-1,Other,true", "repeated"),
        ("movies", "m-3,Film,yes", "active"),
        ("movies", "m-3,Film", "columns"),
        ("movies", "m-3,Film,true,extra", "columns"),
        ("theatres", "t-2,,Asia/Kolkata,true", "name"),
        ("theatres", "t-2,Hall,Asia/Nowhere,true", "timezone"),
        ("theatres", "t-2,Hall,,true", "timezone"),
        ("theatres", "t-1,Hall,Asia/Kolkata,true", "repeated"),
    ],
)
def test_one_bad_row_writes_nothing(tmp_path, capsys, kind, row, message) -> None:
    files = {"movies": MOVIES, "theatres": THEATRES}
    files[kind] += row + "\n"
    code, out = _run(tmp_path, **files)
    assert code == 1
    assert not out.exists()
    error = capsys.readouterr().err
    assert message in error
    assert f"{kind}.csv" in error


@pytest.mark.parametrize("text", ["", "movie_id,title\nm-1,Film\n", "movie_id,title,active\n"])
def test_wrong_header_or_empty_file_writes_nothing(tmp_path, text) -> None:
    code, out = _run(tmp_path, movies=text)
    assert code == 1
    assert not out.exists()


def test_a_file_that_is_not_utf8_writes_nothing(tmp_path, capsys) -> None:
    path = tmp_path / "movies.csv"
    path.write_bytes(b"movie_id,title,active\nm-1,Caf\xe9,true\n")
    out = tmp_path / "catalog.sql"
    assert main(["--movies", str(path), "--checked-on", "2026-12-12", "--out", str(out)]) == 1
    assert not out.exists()
    assert "UTF-8" in capsys.readouterr().err


@pytest.mark.parametrize("args", [[], ["--checked-on", "2026-12-12"], ["--checked-on", "12-12-2026"]])
def test_needs_a_file_and_a_real_check_date(tmp_path, args) -> None:
    out = tmp_path / "catalog.sql"
    with pytest.raises(SystemExit):
        main([*args, "--out", str(out)])
    assert not out.exists()


def test_excel_upper_case_booleans_are_accepted(tmp_path) -> None:
    code, out = _run(tmp_path, movies="movie_id,title,active\nm-1,Film,TRUE\nm-2,Other,False\n")
    assert code == 0
    sql = out.read_text(encoding="utf-8")
    assert "('m-1', 'Film', true)" in sql and "('m-2', 'Other', false)" in sql


def test_success_message_gives_the_stop_on_error_psql_command(tmp_path, capsys) -> None:
    _, out = _run(tmp_path, movies=MOVIES)
    assert f'psql -X -v ON_ERROR_STOP=1 -f "{out}"' in capsys.readouterr().out


def test_failed_run_warns_that_an_older_output_file_is_stale(tmp_path, capsys) -> None:
    _, out = _run(tmp_path, movies=MOVIES)
    old = out.read_bytes()
    code, _ = _run(tmp_path, movies=MOVIES + "m-1,Again,true\n")
    assert code == 1
    assert out.read_bytes() == old
    assert "from an earlier run" in capsys.readouterr().err


@pytest.mark.parametrize("name", ["movies.csv", "other.csv"])
def test_output_must_be_a_sql_file_so_a_csv_is_never_overwritten(tmp_path, name) -> None:
    movies = tmp_path / "movies.csv"
    movies.write_text(MOVIES, encoding="utf-8")
    (tmp_path / "other.csv").write_text(THEATRES, encoding="utf-8")
    before = (tmp_path / name).read_bytes()
    with pytest.raises(SystemExit):
        main(["--movies", str(movies), "--checked-on", "2026-12-12", "--out", str(tmp_path / name)])
    assert (tmp_path / name).read_bytes() == before


def test_names_and_timezones_of_existing_ids_are_guarded_unless_allowed(tmp_path) -> None:
    _, out = _run(tmp_path, movies=MOVIES, theatres=THEATRES)
    sql = out.read_text(encoding="utf-8")
    for column in ("title", "name", "timezone"):
        assert f"{column} = CASE WHEN" in sql
    assert "active = EXCLUDED.active" in sql

    code = main(["--movies", str(tmp_path / "movies.csv"), "--checked-on", "2026-12-12",
                 "--out", str(out), "--allow-changes"])
    sql = out.read_text(encoding="utf-8")
    assert code == 0 and "CASE" not in sql and "title = EXCLUDED.title" in sql
