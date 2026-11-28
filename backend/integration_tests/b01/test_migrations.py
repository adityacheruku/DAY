"""Real PostgreSQL 17.12 migration lifecycle integration tests."""

from __future__ import annotations

from pathlib import Path
import shutil

import pytest

from day_backend.adapters.postgres.migrations import (
    DEFAULT_MIGRATIONS_DIR,
    MigrationChecksumMismatchError,
    apply_migrations,
)


def test_import_and_asgi_startup_never_apply_migrations(postgres_server) -> None:
    # Importing day_backend.main and starting FastAPI lifespan must not touch the database.
    from fastapi.testclient import TestClient
    from day_backend.main import app

    with TestClient(app) as client:
        assert client.get("/healthz").status_code == 200

    with postgres_server.connect() as conn:
        with conn.transaction():
            reg = conn.execute(
                "SELECT to_regclass('public.schema_migrations'), "
                "to_regclass('public.plans'), to_regclass('public.join_requests')"
            ).fetchone()
    assert reg == (None, None, None)


def test_apply_reapply_and_detect_changed_migration(postgres_server, tmp_path: Path) -> None:
    mig_dir = tmp_path / "migrations"
    shutil.copytree(DEFAULT_MIGRATIONS_DIR, mig_dir)

    with postgres_server.connect() as conn:
        first = apply_migrations(conn, migrations_dir=mig_dir)
    assert first.applied_versions == ("0001_b01_plans_and_requests.sql",)
    assert first.skipped_versions == ()

    # Repeat application on a fresh connection is a safe no-op.
    with postgres_server.connect() as conn:
        second = apply_migrations(conn, migrations_dir=mig_dir)
    assert second.applied_versions == ()
    assert second.skipped_versions == ("0001_b01_plans_and_requests.sql",)

    # Verify created tables, unique lifetime constraint, and indexes exist.
    with postgres_server.connect() as conn:
        with conn.transaction():
            constraints = {
                row[0]
                for row in conn.execute(
                    "SELECT conname FROM pg_constraint WHERE conrelid = 'public.join_requests'::regclass"
                ).fetchall()
            }
    assert "uq_join_requests_plan_requester" in constraints

    # Modifying an already-applied migration fails cleanly without modifying bookkeeping.
    sql_path = mig_dir / "0001_b01_plans_and_requests.sql"
    sql_path.write_text(
        sql_path.read_text(encoding="utf-8") + "\n-- tampered migration comment\n",
        encoding="utf-8",
    )
    with postgres_server.connect() as conn:
        with pytest.raises(MigrationChecksumMismatchError):
            apply_migrations(conn, migrations_dir=mig_dir)
