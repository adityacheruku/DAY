"""PostgreSQL persistence adapter for accepted B01 meetup operations.

Uses structural DB-API/Psycopg-compatible protocols so application imports work
without requiring optional PostgreSQL binaries at import time. Callers supply
real Psycopg connections (e.g. ``psycopg.connect``) for database execution.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime, timezone
import logging
from typing import Any, Protocol
import uuid
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from day_backend.application.models import (
    StoredPlan,
    StoredRequest,
    require_capacity,
    require_identifier,
    require_utc,
)
from day_backend.application.ports import (
    CommitUncertainError,
    ContentionError,
    DuplicateRequestError,
    MeetupReadTransaction,
    MeetupTransaction,
    PersistenceError,
)
from day_backend.domain.request_transitions import RequestStatus


_LOGGER = logging.getLogger(__name__)

_SQLSTATE_UNIQUE_VIOLATION = "23505"
_SQLSTATE_LOCK_NOT_AVAILABLE = "55P03"
_SQLSTATE_QUERY_CANCELED = "57014"
_SQLSTATE_DEADLOCK_DETECTED = "40P01"
_SQLSTATE_SERIALIZATION_FAILURE = "40001"

_PLAN_COLUMNS = (
    "id, organizer_id, movie_id, theatre_id, theatre_timezone, "
    "starts_at, capacity, status, cancelled_at, version, created_at, updated_at"
)
_REQUEST_COLUMNS = (
    "id, plan_id, requester_id, status, decided_at, withdrawn_at, created_at, updated_at"
)


class PgCursor(Protocol):
    def fetchone(self) -> tuple[Any, ...] | None: ...
    def fetchall(self) -> list[tuple[Any, ...]]: ...


class PgConnection(Protocol):
    def transaction(self) -> Any: ...
    def execute(self, query: str, params: Any = None) -> PgCursor: ...
    def close(self) -> None: ...


def _to_utc(value: datetime) -> datetime:
    if not isinstance(value, datetime) or value.tzinfo is None:
        raise PersistenceError("Expected timezone-aware database timestamp")
    return value.astimezone(timezone.utc)


def _row_to_plan(row: tuple[Any, ...]) -> StoredPlan:
    (
        plan_id,
        organizer_id,
        movie_id,
        theatre_id,
        theatre_timezone,
        starts_at,
        capacity,
        status,
        cancelled_at,
        version,
        created_at,
        updated_at,
    ) = row
    return StoredPlan(
        plan_id=str(plan_id),
        organizer_id=str(organizer_id),
        movie_id=str(movie_id),
        theatre_id=str(theatre_id),
        theatre_timezone=str(theatre_timezone),
        starts_at=_to_utc(starts_at),
        capacity=int(capacity),
        cancelled=(str(status) == "cancelled"),
        cancelled_at=_to_utc(cancelled_at) if cancelled_at is not None else None,
        version=int(version),
        created_at=_to_utc(created_at),
        updated_at=_to_utc(updated_at),
    )


def _row_to_request(row: tuple[Any, ...]) -> StoredRequest:
    (
        request_id,
        plan_id,
        requester_id,
        status,
        decided_at,
        withdrawn_at,
        created_at,
        updated_at,
    ) = row
    return StoredRequest(
        request_id=str(request_id),
        plan_id=str(plan_id),
        requester_id=str(requester_id),
        status=RequestStatus(str(status)),
        decided_at=_to_utc(decided_at) if decided_at is not None else None,
        withdrawn_at=_to_utc(withdrawn_at) if withdrawn_at is not None else None,
        created_at=_to_utc(created_at),
        updated_at=_to_utc(updated_at),
    )


_UNCERTAIN_COMMIT_SQLSTATES = ("40003", "57P01", "57P02")


def _is_uncertain_commit_sqlstate(sqlstate: str | None) -> bool:
    return (
        not sqlstate
        or sqlstate.startswith("08")
        or sqlstate in _UNCERTAIN_COMMIT_SQLSTATES
    )


def _map_db_exception(exc: Exception, *, commit_stage: bool) -> PersistenceError:
    sqlstate = getattr(exc, "sqlstate", None)
    # Never log raw exception strings because driver errors may contain DSNs or SQL text.
    _LOGGER.warning(
        "PostgreSQL operation failure (commit_stage=%s, sqlstate=%s)",
        commit_stage,
        sqlstate or "none",
    )
    # Unacknowledged, class-08 connection failures, 40003 (statement_completion_unknown),
    # and 57P01/57P02 server shutdowns at COMMIT leave outcome unknown;
    # deterministic server SQLSTATE rejections (e.g. 40001, 40P01, 23505) guarantee rollback.
    if commit_stage and _is_uncertain_commit_sqlstate(sqlstate):
        return CommitUncertainError("Transaction commit outcome is uncertain")
    if sqlstate == _SQLSTATE_UNIQUE_VIOLATION:
        return DuplicateRequestError("Duplicate lifetime request")
    if sqlstate == _SQLSTATE_LOCK_NOT_AVAILABLE:
        return ContentionError("Database lock wait exceeded", is_lock_timeout=True)
    if sqlstate in (
        _SQLSTATE_QUERY_CANCELED,
        _SQLSTATE_DEADLOCK_DETECTED,
        _SQLSTATE_SERIALIZATION_FAILURE,
    ):
        return ContentionError("Database contention or timeout", is_lock_timeout=False)
    return PersistenceError("Database operation failed")


class _PostgresMeetupTransaction(MeetupTransaction):
    def __init__(
        self,
        conn: PgConnection,
        *,
        after_request_write: Callable[[], None] | None = None,
    ) -> None:
        self._conn = conn
        self._after_request_write = after_request_write
        self.wrote = False

    def lock_active_account(self, account_id: str) -> bool:
        try:
            uuid.UUID(account_id)
        except ValueError:
            return False
        has_accounts = self._conn.execute("SELECT to_regclass('public.accounts')").fetchone()
        if not has_accounts or has_accounts[0] is None:
            return False
        row = self._conn.execute(
            "SELECT account_id FROM accounts WHERE account_id = %s::uuid AND age_restricted = false FOR SHARE",
            (account_id,),
        ).fetchone()
        return row is not None

    # Create-meetup methods (issue #27, application/creation.py).

    def lock_organizer(self, account_id: str) -> bool:
        """Exclusive lock: one organizer's creates run one at a time (accounts before plans)."""
        try:
            uuid.UUID(account_id)
        except ValueError:
            return False
        has_accounts = self._conn.execute("SELECT to_regclass('public.accounts')").fetchone()
        if not has_accounts or has_accounts[0] is None:
            return False
        row = self._conn.execute(
            "SELECT account_id FROM accounts WHERE account_id = %s::uuid AND age_restricted = false FOR UPDATE",
            (account_id,),
        ).fetchone()
        return row is not None

    def get_plan(self, plan_id: str) -> StoredPlan | None:
        row = self._conn.execute(
            f"SELECT {_PLAN_COLUMNS} FROM plans WHERE id = %s", (plan_id,)
        ).fetchone()
        return _row_to_plan(row) if row is not None else None

    def get_catalog_timezone(self, movie_id: str, theatre_id: str) -> str | None:
        row = self._conn.execute(
            "SELECT t.timezone FROM catalog_theatres t, catalog_movies m "
            "WHERE t.theatre_id = %s AND t.active AND m.movie_id = %s AND m.active",
            (theatre_id, movie_id),
        ).fetchone()
        return str(row[0]) if row is not None else None

    def list_upcoming_plans(self, organizer_id: str, now: datetime) -> tuple[StoredPlan, ...]:
        rows = self._conn.execute(
            f"SELECT {_PLAN_COLUMNS} FROM plans "
            "WHERE organizer_id = %s AND status = 'active' AND starts_at > %s "
            "ORDER BY starts_at, id",
            (organizer_id, now),
        ).fetchall()
        return tuple(_row_to_plan(row) for row in rows)

    def insert_plan(
        self,
        *,
        plan_id: str,
        organizer_id: str,
        movie_id: str,
        theatre_id: str,
        theatre_timezone: str,
        starts_at: datetime,
        capacity: int,
        created_at: datetime,
    ) -> StoredPlan | None:
        row = self._conn.execute(
            f"""
            INSERT INTO plans (
                id, organizer_id, movie_id, theatre_id, theatre_timezone,
                starts_at, capacity, status, cancelled_at, version, created_at, updated_at
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, 'active', NULL, 1, %s, %s)
            ON CONFLICT (id) DO NOTHING
            RETURNING {_PLAN_COLUMNS}
            """,
            (plan_id, organizer_id, movie_id, theatre_id, theatre_timezone,
             starts_at, capacity, created_at, created_at),
        ).fetchone()
        if row is None:
            return None
        self.wrote = True
        if self._after_request_write is not None:
            self._after_request_write()
        return _row_to_plan(row)

    def lock_plan(self, plan_id: str) -> StoredPlan | None:
        row = self._conn.execute(
            f"SELECT {_PLAN_COLUMNS} FROM plans WHERE id = %s FOR UPDATE",
            (plan_id,),
        ).fetchone()
        return _row_to_plan(row) if row is not None else None

    def lock_request_by_id(self, plan_id: str, request_id: str) -> StoredRequest | None:
        row = self._conn.execute(
            f"SELECT {_REQUEST_COLUMNS} FROM join_requests WHERE id = %s AND plan_id = %s FOR UPDATE",
            (request_id, plan_id),
        ).fetchone()
        return _row_to_request(row) if row is not None else None

    def lock_request_by_pair(self, plan_id: str, requester_id: str) -> StoredRequest | None:
        row = self._conn.execute(
            f"SELECT {_REQUEST_COLUMNS} FROM join_requests WHERE plan_id = %s AND requester_id = %s FOR UPDATE",
            (plan_id, requester_id),
        ).fetchone()
        return _row_to_request(row) if row is not None else None

    def count_approved_requests(self, plan_id: str) -> int:
        row = self._conn.execute(
            "SELECT COUNT(*)::integer FROM join_requests WHERE plan_id = %s AND status = 'approved'",
            (plan_id,),
        ).fetchone()
        assert row is not None
        return int(row[0])

    def read_clock(self) -> datetime:
        row = self._conn.execute("SELECT clock_timestamp()").fetchone()
        assert row is not None
        return _to_utc(row[0])

    def insert_request(
        self,
        *,
        request_id: str,
        plan_id: str,
        requester_id: str,
        status: RequestStatus,
        created_at: datetime,
    ) -> StoredRequest:
        self.wrote = True
        row = self._conn.execute(
            f"""
            INSERT INTO join_requests (
                id, plan_id, requester_id, status, decided_at, withdrawn_at, created_at, updated_at
            )
            VALUES (%s, %s, %s, %s, NULL, NULL, %s, %s)
            RETURNING {_REQUEST_COLUMNS}
            """,
            (request_id, plan_id, requester_id, status.value, created_at, created_at),
        ).fetchone()
        assert row is not None
        if self._after_request_write is not None:
            self._after_request_write()
        return _row_to_request(row)

    def update_request_status(
        self,
        *,
        request_id: str,
        status: RequestStatus,
        decided_at: datetime | None,
        withdrawn_at: datetime | None,
        updated_at: datetime,
    ) -> StoredRequest:
        self.wrote = True
        row = self._conn.execute(
            f"""
            UPDATE join_requests
            SET status = %s,
                decided_at = %s,
                withdrawn_at = %s,
                updated_at = %s
            WHERE id = %s
            RETURNING {_REQUEST_COLUMNS}
            """,
            (status.value, decided_at, withdrawn_at, updated_at, request_id),
        ).fetchone()
        assert row is not None
        if self._after_request_write is not None:
            self._after_request_write()
        return _row_to_request(row)

    def advance_plan(
        self,
        *,
        plan_id: str,
        updated_at: datetime,
        new_capacity: int | None = None,
        cancelled_at: datetime | None = None,
    ) -> StoredPlan:
        self.wrote = True
        if cancelled_at is not None:
            row = self._conn.execute(
                f"""
                UPDATE plans
                SET status = 'cancelled',
                    cancelled_at = %s,
                    version = version + 1,
                    updated_at = %s
                WHERE id = %s
                RETURNING {_PLAN_COLUMNS}
                """,
                (cancelled_at, updated_at, plan_id),
            ).fetchone()
        elif new_capacity is not None:
            row = self._conn.execute(
                f"""
                UPDATE plans
                SET capacity = %s,
                    version = version + 1,
                    updated_at = %s
                WHERE id = %s
                RETURNING {_PLAN_COLUMNS}
                """,
                (new_capacity, updated_at, plan_id),
            ).fetchone()
        else:
            row = self._conn.execute(
                f"""
                UPDATE plans
                SET version = version + 1,
                    updated_at = %s
                WHERE id = %s
                RETURNING {_PLAN_COLUMNS}
                """,
                (updated_at, plan_id),
            ).fetchone()
        assert row is not None
        return _row_to_plan(row)


class _PostgresMeetupReadTransaction(MeetupReadTransaction):
    def __init__(self, conn: PgConnection) -> None:
        self._conn = conn

    def list_active_catalog(self):
        """Create-meetup choices (issue #27): active rows only, sorted by name."""
        movies = self._conn.execute(
            "SELECT movie_id, title FROM catalog_movies WHERE active ORDER BY title, movie_id"
        ).fetchall()
        theatres = self._conn.execute(
            "SELECT theatre_id, name, timezone FROM catalog_theatres WHERE active ORDER BY name, theatre_id"
        ).fetchall()
        return tuple(tuple(row) for row in movies), tuple(tuple(row) for row in theatres)

    def get_plan(self, plan_id: str) -> StoredPlan | None:
        row = self._conn.execute(
            f"SELECT {_PLAN_COLUMNS} FROM plans WHERE id = %s",
            (plan_id,),
        ).fetchone()
        return _row_to_plan(row) if row is not None else None

    def list_plans(self) -> tuple[StoredPlan, ...]:
        rows = self._conn.execute(
            f"SELECT {_PLAN_COLUMNS} FROM plans ORDER BY starts_at ASC, id ASC"
        ).fetchall()
        return tuple(_row_to_plan(row) for row in rows)

    def get_request_by_pair(self, plan_id: str, requester_id: str) -> StoredRequest | None:
        row = self._conn.execute(
            f"SELECT {_REQUEST_COLUMNS} FROM join_requests WHERE plan_id = %s AND requester_id = %s",
            (plan_id, requester_id),
        ).fetchone()
        return _row_to_request(row) if row is not None else None

    def list_requests_for_requester(self, requester_id: str) -> tuple[StoredRequest, ...]:
        rows = self._conn.execute(
            f"""
            SELECT {_REQUEST_COLUMNS}
            FROM join_requests
            WHERE requester_id = %s
            ORDER BY created_at DESC, id DESC
            """,
            (requester_id,),
        ).fetchall()
        return tuple(_row_to_request(row) for row in rows)

    def list_requests_for_plan(self, plan_id: str) -> tuple[StoredRequest, ...]:
        rows = self._conn.execute(
            f"""
            SELECT {_REQUEST_COLUMNS}
            FROM join_requests
            WHERE plan_id = %s
            ORDER BY created_at ASC, id ASC
            """,
            (plan_id,),
        ).fetchall()
        return tuple(_row_to_request(row) for row in rows)

    def count_approved_requests(self, plan_id: str) -> int:
        row = self._conn.execute(
            "SELECT COUNT(*)::integer FROM join_requests WHERE plan_id = %s AND status = 'approved'",
            (plan_id,),
        ).fetchone()
        assert row is not None
        return int(row[0])

    def list_approved_counts(self) -> dict[str, int]:
        rows = self._conn.execute(
            "SELECT plan_id, COUNT(*)::integer FROM join_requests WHERE status = 'approved' GROUP BY plan_id"
        ).fetchall()
        return {str(plan_id): int(count) for plan_id, count in rows}

    def read_clock(self) -> datetime:
        row = self._conn.execute("SELECT clock_timestamp()").fetchone()
        assert row is not None
        return _to_utc(row[0])


class PostgresMeetupUnitOfWork:
    """PostgreSQL UnitOfWork opening bounded READ COMMITTED write transactions."""

    def __init__(
        self,
        connect: Callable[[], PgConnection],
        *,
        lock_timeout_ms: int = 2000,
        statement_timeout_ms: int = 3000,
        after_request_write: Callable[[], None] | None = None,
    ) -> None:
        if type(lock_timeout_ms) is not int or lock_timeout_ms < 1:
            raise ValueError("lock_timeout_ms must be a positive integer")
        if type(statement_timeout_ms) is not int or statement_timeout_ms < 1:
            raise ValueError("statement_timeout_ms must be a positive integer")
        self._connect = connect
        self._lock_timeout_ms = lock_timeout_ms
        self._statement_timeout_ms = statement_timeout_ms
        self._after_request_write = after_request_write

    @contextmanager
    def write_transaction(self) -> Iterator[MeetupTransaction]:
        conn: PgConnection | None = None
        try:
            conn = self._connect()
        except Exception as exc:
            raise _map_db_exception(exc, commit_stage=False) from None

        commit_stage = False
        try:
            with conn.transaction():
                conn.execute("SET TRANSACTION ISOLATION LEVEL READ COMMITTED")
                conn.execute(
                    "SELECT set_config('lock_timeout', %s, true), set_config('statement_timeout', %s, true)",
                    (f"{self._lock_timeout_ms}ms", f"{self._statement_timeout_ms}ms"),
                )
                tx = _PostgresMeetupTransaction(
                    conn, after_request_write=self._after_request_write
                )
                yield tx
                commit_stage = tx.wrote
        except PersistenceError:
            raise
        except Exception as exc:
            raise _map_db_exception(exc, commit_stage=commit_stage) from None
        finally:
            try:
                conn.close()
            except Exception:
                pass

    @contextmanager
    def read_transaction(self) -> Iterator[MeetupReadTransaction]:
        conn: PgConnection | None = None
        try:
            conn = self._connect()
        except Exception as exc:
            raise _map_db_exception(exc, commit_stage=False) from None

        try:
            with conn.transaction():
                conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
                conn.execute(
                    "SELECT set_config('statement_timeout', %s, true)",
                    (f"{self._statement_timeout_ms}ms",),
                )
                yield _PostgresMeetupReadTransaction(conn)
        except PersistenceError:
            raise
        except Exception as exc:
            raise _map_db_exception(exc, commit_stage=False) from None
        finally:
            try:
                conn.close()
            except Exception:
                pass


def provision_fixture_plan(
    conn: PgConnection,
    *,
    plan_id: str,
    organizer_id: str,
    movie_id: str,
    theatre_id: str,
    theatre_timezone: str,
    starts_at: datetime,
    capacity: int,
    created_at: datetime | None = None,
) -> StoredPlan:
    """Development/test fixture helper ONLY; not an approved public plan workflow."""
    plan_id = require_identifier(plan_id, "plan_id")
    organizer_id = require_identifier(organizer_id, "organizer_id")
    movie_id = require_identifier(movie_id, "movie_id")
    theatre_id = require_identifier(theatre_id, "theatre_id")
    theatre_timezone = require_identifier(theatre_timezone, "theatre_timezone")
    try:
        ZoneInfo(theatre_timezone)
    except ZoneInfoNotFoundError as exc:
        raise ValueError("Invalid IANA theatre_timezone") from exc
    starts_at = require_utc(starts_at, "starts_at")
    capacity = require_capacity(capacity)
    if created_at is not None:
        created_at = require_utc(created_at, "created_at")

    with conn.transaction():
        if created_at is None:
            now_row = conn.execute("SELECT clock_timestamp()").fetchone()
            assert now_row is not None
            created_at = _to_utc(now_row[0])
        row = conn.execute(
            f"""
            INSERT INTO plans (
                id, organizer_id, movie_id, theatre_id, theatre_timezone,
                starts_at, capacity, status, cancelled_at, version, created_at, updated_at
            )
            VALUES (%s, %s, %s, %s, %s, %s, %s, 'active', NULL, 1, %s, %s)
            RETURNING {_PLAN_COLUMNS}
            """,
            (
                plan_id,
                organizer_id,
                movie_id,
                theatre_id,
                theatre_timezone,
                starts_at,
                capacity,
                created_at,
                created_at,
            ),
        ).fetchone()
        assert row is not None
        return _row_to_plan(row)
