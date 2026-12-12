"""Real PostgreSQL 17.12 migration lifecycle integration tests."""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
import shutil
import uuid

import psycopg
from psycopg import sql
import pytest

from day_backend.adapters.postgres.migrations import (
    DEFAULT_MIGRATIONS_DIR,
    MigrationChecksumMismatchError,
    apply_migrations,
)


@contextmanager
def _isolated_empty_database(postgres_server) -> Iterator[str]:
    """Provision and clean up a brand-new empty DB inside the disposable server."""
    db_name = f"day_mig_{uuid.uuid4().hex[:12]}"
    with postgres_server.connect() as admin:
        admin.autocommit = True
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(db_name)))
    try:
        yield db_name
    finally:
        with postgres_server.connect() as admin:
            admin.autocommit = True
            admin.execute(
                sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(db_name))
            )


def _connect_isolated(
    postgres_server, dbname: str, monkeypatch: pytest.MonkeyPatch
) -> psycopg.Connection:
    monkeypatch.delenv("PGSERVICE", raising=False)
    conn = psycopg.connect(
        host="127.0.0.1",
        hostaddr="127.0.0.1",
        port=postgres_server.port,
        dbname=dbname,
        user=postgres_server.user,
        password=postgres_server.password,
        connect_timeout=2,
        sslmode="disable",
        gssencmode="disable",
        channel_binding="disable",
        require_auth="scram-sha-256",
        target_session_attrs="any",
        options="-c statement_timeout=3000",
    )
    if conn.info.server_version != 170012:
        conn.close()
        pytest.fail("Isolated fixture server must be PostgreSQL 17.12.", pytrace=False)
    return conn


def test_import_and_asgi_startup_never_apply_migrations(
    postgres_server, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _isolated_empty_database(postgres_server) as db_name:
        # Importing day_backend.main and starting FastAPI lifespan must not touch the database.
        from fastapi.testclient import TestClient
        from day_backend.main import app

        with TestClient(app) as client:
            assert client.get("/healthz").status_code == 200

        with _connect_isolated(postgres_server, db_name, monkeypatch) as conn:
            with conn.transaction():
                reg = conn.execute(
                    "SELECT to_regclass('public.schema_migrations'), "
                    "to_regclass('public.plans'), to_regclass('public.join_requests')"
                ).fetchone()
        assert reg == (None, None, None)


def test_apply_reapply_and_detect_changed_migration(
    postgres_server, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    mig_dir = tmp_path / "migrations"
    shutil.copytree(DEFAULT_MIGRATIONS_DIR, mig_dir)

    with _isolated_empty_database(postgres_server) as db_name:
        with _connect_isolated(postgres_server, db_name, monkeypatch) as conn:
            with conn.transaction():
                before = conn.execute(
                    "SELECT to_regclass('public.schema_migrations'), "
                    "to_regclass('public.plans'), to_regclass('public.join_requests')"
                ).fetchone()
            assert before == (None, None, None)
            first = apply_migrations(conn, migrations_dir=mig_dir)
        assert first.applied_versions == (
            "0001_b01_plans_and_requests.sql",
            "0002_auth_accounts.sql",
            "0003_auth_blockers.sql",
            "0004_invalidate_legacy_otps.sql",
            "0005_auth_nonce_cleanup.sql",
            "0006_catalog_meetups.sql",
            "0007_google_first_profile.sql",
            "0008_catalog_theatre_timezone.sql",
        )
        assert first.skipped_versions == ()

        # Repeat application on a fresh connection is a safe no-op.
        with _connect_isolated(postgres_server, db_name, monkeypatch) as conn:
            second = apply_migrations(conn, migrations_dir=mig_dir)
        assert second.applied_versions == ()
        assert second.skipped_versions == (
            "0001_b01_plans_and_requests.sql",
            "0002_auth_accounts.sql",
            "0003_auth_blockers.sql",
            "0004_invalidate_legacy_otps.sql",
            "0005_auth_nonce_cleanup.sql",
            "0006_catalog_meetups.sql",
            "0007_google_first_profile.sql",
            "0008_catalog_theatre_timezone.sql",
        )

        # Verify created tables and unique constraints exist on fresh connection.
        with _connect_isolated(postgres_server, db_name, monkeypatch) as conn:
            with conn.transaction():
                constraints = {
                    row[0]
                    for row in conn.execute(
                        "SELECT conname FROM pg_constraint WHERE conrelid = 'public.join_requests'::regclass"
                    ).fetchall()
                }
                auth_reg = conn.execute(
                    "SELECT to_regclass('public.accounts'), to_regclass('public.sessions'), "
                    "to_regclass('public.recovery_code_sets'), to_regclass('public.dob_correction_requests'), "
                    "to_regclass('public.otp_dispatches'), to_regclass('public.otp_abuse_limits'), "
                    "to_regclass('public.reviewer_accounts'), to_regclass('public.dob_review_audit_events')"
                ).fetchone()
        assert "uq_join_requests_plan_requester" in constraints
        assert all(tbl is not None for tbl in auth_reg)

        # Also verify additive upgrade from a 0001+0002 draft database to 0003.
        with _isolated_empty_database(postgres_server) as legacy_db:
            legacy_dir = tmp_path / "migrations_legacy"
            legacy_dir.mkdir()
            for fname in ("0001_b01_plans_and_requests.sql", "0002_auth_accounts.sql"):
                shutil.copy2(DEFAULT_MIGRATIONS_DIR / fname, legacy_dir / fname)
            with _connect_isolated(postgres_server, legacy_db, monkeypatch) as conn:
                base_res = apply_migrations(conn, migrations_dir=legacy_dir)
            assert base_res.applied_versions == (
                "0001_b01_plans_and_requests.sql",
                "0002_auth_accounts.sql",
            )
            with _connect_isolated(postgres_server, legacy_db, monkeypatch) as conn:
                upg_res = apply_migrations(conn, migrations_dir=mig_dir)
            assert upg_res.applied_versions == (
                "0003_auth_blockers.sql",
                "0004_invalidate_legacy_otps.sql",
                "0005_auth_nonce_cleanup.sql",
                "0006_catalog_meetups.sql",
                "0007_google_first_profile.sql",
                "0008_catalog_theatre_timezone.sql",
            )
            assert upg_res.skipped_versions == (
                "0001_b01_plans_and_requests.sql",
                "0002_auth_accounts.sql",
            )

        # Modifying an already-applied migration fails cleanly without modifying bookkeeping.
        sql_path = mig_dir / "0001_b01_plans_and_requests.sql"
        sql_path.write_text(
            sql_path.read_text(encoding="utf-8") + "\n-- tampered migration comment\n",
            encoding="utf-8",
        )
        with _connect_isolated(postgres_server, db_name, monkeypatch) as conn:
            with pytest.raises(MigrationChecksumMismatchError):
                apply_migrations(conn, migrations_dir=mig_dir)
