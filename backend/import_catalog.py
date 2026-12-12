"""Turn the movie and theatre CSV files into one SQL transaction (issue #30).

It never connects to a database: review the .sql file, then run it with
    psql -X -v ON_ERROR_STOP=1 -f catalog.sql
One bad row means no file is written. Rows that are not in the CSV are left alone,
and nothing is deleted (hide a row with active=false).

Past meetups show the current catalog names, so for an existing id only "active"
may change. A different title, name or timezone stops the whole load with a
"null value in column" error. Use a new id for a different film or theatre; pass
--allow-changes only to correct a mistake.

    uv run --locked python import_catalog.py --movies movies.csv --theatres theatres.csv \\
        --checked-on 2026-12-12 --out catalog.sql

movies.csv:   movie_id,title,active
theatres.csv: theatre_id,name,timezone,active
"""

from __future__ import annotations

import argparse
import csv
from datetime import date
from pathlib import Path
import sys
import unicodedata
from zoneinfo import available_timezones

_MAX_LENGTH = {"movie_id": 128, "theatre_id": 128, "title": 200, "name": 200, "timezone": 64}
_MOVIES = ("catalog_movies", ("movie_id", "title", "active"))
_THEATRES = ("catalog_theatres", ("theatre_id", "name", "timezone", "active"))


def _problem(column: str, value: str, zones: set[str]) -> str | None:
    if column == "active":
        return None if value in ("true", "false") else "active must be true or false"
    if not value or value != value.strip():
        return f"{column} is blank or has spaces at the start or end"
    if len(value) > _MAX_LENGTH[column]:
        return f"{column} is longer than {_MAX_LENGTH[column]} characters"
    if any(unicodedata.category(c) == "Cc" for c in value):
        return f"{column} has a control character"
    if column == "timezone" and value not in zones:
        return f"unknown timezone {value!r}"
    return None


def _read(path: Path, columns: tuple[str, ...], errors: list[str]) -> list[list[str]]:
    zones = available_timezones()
    rows: list[list[str]] = []
    seen: set[str] = set()
    try:
        with path.open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.reader(handle, strict=True)
            if next(reader, None) != list(columns):
                errors.append(f"{path}: the first line must be {','.join(columns)}")
                return rows
            for row in reader:
                if not row:
                    continue
                where = f"{path}:{reader.line_num}"
                if len(row) == len(columns) and columns[-1] == "active":
                    row[-1] = row[-1].lower()  # Excel saves TRUE and FALSE
                if len(row) != len(columns):
                    errors.append(f"{where}: expected {len(columns)} columns, got {len(row)}")
                    continue
                errors.extend(
                    f"{where}: {problem}"
                    for column, value in zip(columns, row)
                    if (problem := _problem(column, value, zones))
                )
                if row[0] in seen:
                    errors.append(f"{where}: repeated {columns[0]} {row[0]!r}")
                seen.add(row[0])
                rows.append(row)
    except UnicodeDecodeError:
        errors.append(f"{path}: save the file as UTF-8")
    except (OSError, csv.Error) as exc:
        errors.append(f"{path}: {exc}")
    else:
        if not rows:
            errors.append(f"{path}: no rows")
    return rows


def _literal(column: str, value: str) -> str:
    if column == "active":
        return value
    return "'" + value.replace("'", "''") + "'"


def _upsert(table: str, columns: tuple[str, ...], rows: list[list[str]], allow_changes: bool) -> str:
    values = ",\n".join(
        "    (" + ", ".join(map(_literal, columns, row)) + ")" for row in rows
    )
    # A CASE with no ELSE gives NULL, which the NOT NULL column refuses: the load aborts.
    updates = ", ".join(
        f"{column} = EXCLUDED.{column}"
        if allow_changes or column == "active"
        else f"{column} = CASE WHEN {table}.{column} = EXCLUDED.{column} THEN EXCLUDED.{column} END"
        for column in columns[1:]
    )
    return (
        f"INSERT INTO {table} ({', '.join(columns)}) VALUES\n{values}\n"
        f"ON CONFLICT ({columns[0]}) DO UPDATE SET {updates};\n"
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Catalog CSV files -> one SQL transaction.")
    parser.add_argument("--movies", type=Path)
    parser.add_argument("--theatres", type=Path)
    parser.add_argument("--checked-on", type=date.fromisoformat, required=True,
                        help="Date the owner checked these rows (YYYY-MM-DD).")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--allow-changes", action="store_true",
                        help="Also change the names and timezones of existing ids.")
    args = parser.parse_args(argv)
    inputs = [(args.movies, _MOVIES), (args.theatres, _THEATRES)]
    if not any(path for path, _ in inputs):
        parser.error("give --movies, --theatres or both")
    if args.out.suffix.lower() != ".sql":
        parser.error("--out must be a .sql file, so a CSV is never overwritten")

    errors: list[str] = []
    statements = []
    for path, (table, columns) in inputs:
        if path is not None:
            statements.append(_upsert(table, columns, _read(path, columns, errors), args.allow_changes))
    if errors:
        stale = f" {args.out} is from an earlier run; do not use it." if args.out.exists() else ""
        print("\n".join(errors), "Nothing was written." + stale, sep="\n", file=sys.stderr)
        return 1

    args.out.write_text(
        f"-- Catalog rows checked by the owner on {args.checked_on.isoformat()}.\n"
        "SET client_encoding = 'UTF8';\n"
        "BEGIN;\n"
        "SET LOCAL standard_conforming_strings = on;\n"
        + "".join(statements)
        + "COMMIT;\n",
        encoding="utf-8",
        newline="\n",
    )
    print(f"Wrote {args.out}. Nothing changes until you run it, with your connection options:")
    print(f'    psql -X -v ON_ERROR_STOP=1 -f "{args.out}"')
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
