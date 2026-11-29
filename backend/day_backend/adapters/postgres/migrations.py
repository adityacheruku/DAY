"""Explicit, transactional SQL migration runner with checksum drift checks.

Migrations never execute automatically on application import or ASGI startup.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
from pathlib import Path
import re
from typing import Any, Protocol


DEFAULT_MIGRATIONS_DIR = Path(__file__).resolve().parents[3] / "migrations"
_MIGRATION_FILE_RE = re.compile(r"^[0-9]{4}_[a-z0-9_]+\.sql$")
# Constant advisory lock key isolating DAY migration execution per database.
_MIGRATION_LOCK_KEY = 684192001


class _PgCursor(Protocol):
    def fetchall(self) -> list[tuple[Any, ...]]: ...


class _PgConnection(Protocol):
    def transaction(self) -> Any: ...
    def execute(self, query: str, params: Any = None) -> _PgCursor: ...


class MigrationError(RuntimeError):
    """Base error for explicit migration failures."""


class MigrationChecksumMismatchError(MigrationError):
    """Raised when an already-applied migration's normalized SQL changed."""


@dataclass(frozen=True)
class MigrationReport:
    applied_versions: tuple[str, ...]
    skipped_versions: tuple[str, ...]


def _normalized_sql_and_checksum(path: Path) -> tuple[str, str]:
    raw_text = path.read_text(encoding="utf-8")
    normalized = raw_text.replace("\r\n", "\n").replace("\r", "\n")
    digest = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
    return normalized, digest


def _discover_migrations(migrations_dir: Path) -> list[tuple[str, str, str]]:
    if not migrations_dir.is_dir():
        raise MigrationError(f"Migrations directory does not exist: {migrations_dir}")
    discovered: list[tuple[str, str, str]] = []
    for path in sorted(migrations_dir.iterdir(), key=lambda p: p.name):
        if not path.is_file() or path.suffix != ".sql":
            continue
        if not _MIGRATION_FILE_RE.fullmatch(path.name):
            raise MigrationError(f"Invalid migration filename: {path.name}")
        sql_text, checksum = _normalized_sql_and_checksum(path)
        discovered.append((path.name, sql_text, checksum))
    return discovered


def apply_migrations(
    conn: _PgConnection,
    *,
    migrations_dir: Path | None = None,
) -> MigrationReport:
    """Apply pending SQL migrations in a single serialized PostgreSQL transaction."""
    target_dir = DEFAULT_MIGRATIONS_DIR if migrations_dir is None else migrations_dir
    migrations = _discover_migrations(target_dir)

    applied: list[str] = []
    skipped: list[str] = []

    with conn.transaction():
        conn.execute("SELECT pg_advisory_xact_lock(%s)", (_MIGRATION_LOCK_KEY,))
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS schema_migrations (
                version text PRIMARY KEY,
                checksum_sha256 char(64) NOT NULL,
                applied_at timestamptz NOT NULL
            )
            """
        )
        rows = conn.execute(
            "SELECT version, checksum_sha256 FROM schema_migrations ORDER BY version"
        ).fetchall()
        recorded = {str(version): str(checksum) for version, checksum in rows}

        for version, sql_text, checksum in migrations:
            if version in recorded:
                if recorded[version] != checksum:
                    raise MigrationChecksumMismatchError(
                        f"Checksum mismatch for applied migration {version}"
                    )
                skipped.append(version)
                continue

            conn.execute(sql_text)
            conn.execute(
                """
                INSERT INTO schema_migrations (version, checksum_sha256, applied_at)
                VALUES (%s, %s, clock_timestamp())
                """,
                (version, checksum),
            )
            applied.append(version)

    return MigrationReport(
        applied_versions=tuple(applied),
        skipped_versions=tuple(skipped),
    )
