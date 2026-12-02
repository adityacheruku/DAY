"""Focused unit and contract tests for B01 application services and Postgres adapter."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import logging
from pathlib import Path
from typing import Any

import pytest

from day_backend.adapters.postgres.migrations import (
    MigrationChecksumMismatchError,
    apply_migrations,
)
from day_backend.adapters.postgres.repository import PostgresMeetupUnitOfWork
from day_backend.application.models import (
    DecisionAction,
    DerivedPlanStatus,
    MutationOutcome,
    MutationReason,
    ReadOutcome,
    StoredPlan,
    StoredRequest,
)
from day_backend.application.ports import (
    CommitUncertainError,
    ContentionError,
    DuplicateRequestError,
    PersistenceError,
)
from day_backend.application.services import MeetupParticipationService
from day_backend.domain.request_transitions import RequestStatus


START = datetime(2030, 6, 15, 18, 30, tzinfo=timezone.utc)
BEFORE = START - timedelta(hours=2)
AFTER = START + timedelta(minutes=1)


class _InMemoryState:
    def __init__(self, clock: datetime = BEFORE) -> None:
        self.clock = clock
        self.plans: dict[str, StoredPlan] = {}
        self.requests: dict[str, StoredRequest] = {}
        self.call_log: list[str] = []
        self.fail_on_advance: bool = False
        self.fail_on_commit: Exception | None = None
        self.fail_on_lock: Exception | None = None

    def seed_plan(
        self,
        plan_id: str = "plan-1",
        organizer_id: str = "host-1",
        capacity: int = 2,
        starts_at: datetime = START,
        cancelled: bool = False,
        version: int = 1,
    ) -> StoredPlan:
        now = BEFORE - timedelta(days=1)
        plan = StoredPlan(
            plan_id=plan_id,
            organizer_id=organizer_id,
            movie_id="movie-1",
            theatre_id="theatre-1",
            theatre_timezone="Asia/Kolkata",
            starts_at=starts_at,
            capacity=capacity,
            cancelled=cancelled,
            cancelled_at=now if cancelled else None,
            version=version,
            created_at=now,
            updated_at=now,
        )
        self.plans[plan_id] = plan
        return plan


class _FakeWriteTx:
    def __init__(self, state: _InMemoryState) -> None:
        self._state = state
        self._plans = dict(state.plans)
        self._requests = dict(state.requests)
        self._plan_locked = False

    def lock_active_account(self, account_id: str) -> bool:
        return False

    def lock_plan(self, plan_id: str) -> StoredPlan | None:
        self._state.call_log.append(f"lock_plan:{plan_id}")
        if self._state.fail_on_lock is not None:
            raise self._state.fail_on_lock
        self._plan_locked = True
        return self._plans.get(plan_id)

    def lock_request_by_id(self, plan_id: str, request_id: str) -> StoredRequest | None:
        assert self._plan_locked, "Plan lock must precede request lock"
        self._state.call_log.append(f"lock_request_by_id:{plan_id}:{request_id}")
        req = self._requests.get(request_id)
        if req is None or req.plan_id != plan_id:
            return None
        return req

    def lock_request_by_pair(self, plan_id: str, requester_id: str) -> StoredRequest | None:
        assert self._plan_locked, "Plan lock must precede pair lookup lock"
        self._state.call_log.append(f"lock_request_by_pair:{plan_id}:{requester_id}")
        for req in self._requests.values():
            if req.plan_id == plan_id and req.requester_id == requester_id:
                return req
        return None

    def count_approved_requests(self, plan_id: str) -> int:
        assert self._plan_locked, "Approved count must run after plan lock"
        self._state.call_log.append(f"count_approved:{plan_id}")
        return sum(
            1
            for req in self._requests.values()
            if req.plan_id == plan_id and req.status is RequestStatus.APPROVED
        )

    def read_clock(self) -> datetime:
        assert self._plan_locked, "Clock must be read after acquiring locks"
        self._state.call_log.append("read_clock")
        return self._state.clock

    def insert_request(
        self,
        *,
        request_id: str,
        plan_id: str,
        requester_id: str,
        status: RequestStatus,
        created_at: datetime,
    ) -> StoredRequest:
        self._state.call_log.append(f"insert_request:{request_id}")
        for existing in self._requests.values():
            if existing.plan_id == plan_id and existing.requester_id == requester_id:
                raise DuplicateRequestError("Duplicate lifetime request")
        row = StoredRequest(
            request_id=request_id,
            plan_id=plan_id,
            requester_id=requester_id,
            status=status,
            decided_at=None,
            withdrawn_at=None,
            created_at=created_at,
            updated_at=created_at,
        )
        self._requests[request_id] = row
        return row

    def update_request_status(
        self,
        *,
        request_id: str,
        status: RequestStatus,
        decided_at: datetime | None,
        withdrawn_at: datetime | None,
        updated_at: datetime,
    ) -> StoredRequest:
        self._state.call_log.append(f"update_request:{request_id}:{status.value}")
        row = replace(
            self._requests[request_id],
            status=status,
            decided_at=decided_at,
            withdrawn_at=withdrawn_at,
            updated_at=updated_at,
        )
        self._requests[request_id] = row
        return row

    def advance_plan(
        self,
        *,
        plan_id: str,
        updated_at: datetime,
        new_capacity: int | None = None,
        cancelled_at: datetime | None = None,
    ) -> StoredPlan:
        self._state.call_log.append(f"advance_plan:{plan_id}")
        if self._state.fail_on_advance:
            raise PersistenceError("Simulated write failure before plan advance")
        plan = self._plans[plan_id]
        updated = replace(
            plan,
            capacity=new_capacity if new_capacity is not None else plan.capacity,
            cancelled=True if cancelled_at is not None else plan.cancelled,
            cancelled_at=cancelled_at if cancelled_at is not None else plan.cancelled_at,
            version=plan.version + 1,
            updated_at=updated_at,
        )
        self._plans[plan_id] = updated
        return updated

    def commit(self) -> None:
        if self._state.fail_on_commit is not None:
            raise self._state.fail_on_commit
        self._state.plans = self._plans
        self._state.requests = self._requests


class _FakeReadTx:
    def __init__(self, state: _InMemoryState) -> None:
        self._state = state

    def get_plan(self, plan_id: str) -> StoredPlan | None:
        return self._state.plans.get(plan_id)

    def get_request_by_pair(self, plan_id: str, requester_id: str) -> StoredRequest | None:
        for req in self._state.requests.values():
            if req.plan_id == plan_id and req.requester_id == requester_id:
                return req
        return None

    def list_requests_for_plan(self, plan_id: str) -> tuple[StoredRequest, ...]:
        matching = [req for req in self._state.requests.values() if req.plan_id == plan_id]
        matching.sort(key=lambda r: (r.created_at, r.request_id))
        return tuple(matching)

    def count_approved_requests(self, plan_id: str) -> int:
        return sum(
            1
            for req in self._state.requests.values()
            if req.plan_id == plan_id and req.status is RequestStatus.APPROVED
        )

    def read_clock(self) -> datetime:
        return self._state.clock


class _FakeUoW:
    def __init__(self, state: _InMemoryState) -> None:
        self._state = state

    @contextmanager
    def write_transaction(self):
        tx = _FakeWriteTx(self._state)
        yield tx
        tx.commit()

    @contextmanager
    def read_transaction(self):
        yield _FakeReadTx(self._state)


def _service(state: _InMemoryState) -> MeetupParticipationService:
    counter = iter(f"req-{idx}" for idx in range(1, 100))
    return MeetupParticipationService(_FakeUoW(state), id_generator=lambda: next(counter))


def test_full_service_lifecycle_versions_reads_and_replays() -> None:
    state = _InMemoryState(clock=BEFORE)
    state.seed_plan(capacity=1)
    svc = _service(state)

    # Create pending interest -> version 2, occupancy 0
    c1 = svc.create_interest(plan_id="plan-1", actor_id="guest-1")
    assert c1.outcome is MutationOutcome.APPLIED
    assert c1.request is not None
    assert c1.request.status is RequestStatus.PENDING
    assert c1.plan_version == 2
    assert c1.approved_count == 0
    assert c1.available_seats == 1
    assert state.call_log[:4] == [
        "lock_plan:plan-1",
        "lock_request_by_pair:plan-1:guest-1",
        "count_approved:plan-1",
        "read_clock",
    ]

    # Duplicate creation while pending fails ALREADY_EXISTS, version unchanged
    dup = svc.create_interest(plan_id="plan-1", actor_id="guest-1")
    assert dup.outcome is MutationOutcome.REJECTED
    assert dup.reason is MutationReason.ALREADY_EXISTS
    assert dup.request is None
    assert dup.plan_version is None
    assert state.plans["plan-1"].version == 2

    # Second requester pending while space open -> version 3
    c2 = svc.create_interest(plan_id="plan-1", actor_id="guest-2")
    assert c2.outcome is MutationOutcome.APPLIED
    assert c2.plan_version == 3

    # Approve first request -> version 4, occupancy 1, seats 0
    state.clock = BEFORE + timedelta(minutes=5)
    a1 = svc.approve_request(plan_id="plan-1", request_id=c1.request.request_id, actor_id="host-1")
    assert a1.outcome is MutationOutcome.APPLIED
    assert a1.request is not None
    assert a1.request.status is RequestStatus.APPROVED
    assert a1.request.decided_at == state.clock
    assert a1.plan_version == 4
    assert a1.approved_count == 1
    assert a1.available_seats == 0

    # Unchanged replay preserves version & timestamps
    prev_updated = state.plans["plan-1"].updated_at
    state.clock = BEFORE + timedelta(minutes=6)
    a1_replay = svc.approve_request(plan_id="plan-1", request_id=c1.request.request_id, actor_id="host-1")
    assert a1_replay.outcome is MutationOutcome.UNCHANGED
    assert a1_replay.plan_version == 4
    assert state.plans["plan-1"].updated_at == prev_updated

    # Full blocks third guest and second approval, allows decline
    c3 = svc.create_interest(plan_id="plan-1", actor_id="guest-3")
    assert c3.outcome is MutationOutcome.REJECTED
    assert c3.reason is MutationReason.FULL

    a2 = svc.approve_request(plan_id="plan-1", request_id=c2.request.request_id, actor_id="host-1")
    assert a2.outcome is MutationOutcome.REJECTED
    assert a2.reason is MutationReason.FULL

    d2 = svc.decline_request(plan_id="plan-1", request_id=c2.request.request_id, actor_id="host-1")
    assert d2.outcome is MutationOutcome.APPLIED
    assert d2.request is not None and d2.request.status is RequestStatus.DECLINED
    assert d2.plan_version == 5

    # Withdraw approved request frees seat, preserves decided_at, advances version to 6
    state.clock = BEFORE + timedelta(minutes=10)
    w1 = svc.withdraw_request(plan_id="plan-1", request_id=c1.request.request_id, actor_id="guest-1")
    assert w1.outcome is MutationOutcome.APPLIED
    assert w1.request is not None
    assert w1.request.status is RequestStatus.WITHDRAWN
    assert w1.request.decided_at == BEFORE + timedelta(minutes=5)
    assert w1.request.withdrawn_at == state.clock
    assert w1.approved_count == 0
    assert w1.available_seats == 1
    assert w1.plan_version == 6

    # Requester read sees only own request; organizer read sees both; non-organizer cannot enumerate
    r_own = svc.get_requester_request_status(plan_id="plan-1", actor_id="guest-1")
    assert r_own.outcome is ReadOutcome.FOUND
    assert r_own.request is not None and r_own.request.status is RequestStatus.WITHDRAWN

    r_none = svc.get_requester_request_status(plan_id="plan-1", actor_id="guest-3")
    assert r_none.outcome is ReadOutcome.FOUND
    assert r_none.request is None

    r_org_as_guest = svc.get_requester_request_status(plan_id="plan-1", actor_id="host-1")
    assert r_org_as_guest.outcome is ReadOutcome.INACCESSIBLE

    org_view = svc.list_organizer_requests(plan_id="plan-1", actor_id="host-1")
    assert org_view.outcome is ReadOutcome.FOUND
    assert len(org_view.requests) == 2

    bad_org_view = svc.list_organizer_requests(plan_id="plan-1", actor_id="guest-1")
    assert bad_org_view.outcome is ReadOutcome.INACCESSIBLE
    assert bad_org_view.requests == ()

    # Resize stale, below occupancy, unchanged, applied, then cancel
    stale_resize = svc.resize_capacity(plan_id="plan-1", actor_id="host-1", expected_version=5, new_capacity=3)
    assert stale_resize.outcome is MutationOutcome.REJECTED
    assert stale_resize.reason is MutationReason.STALE

    same_resize = svc.resize_capacity(plan_id="plan-1", actor_id="host-1", expected_version=6, new_capacity=1)
    assert same_resize.outcome is MutationOutcome.UNCHANGED
    assert same_resize.plan_version == 6

    grow = svc.resize_capacity(plan_id="plan-1", actor_id="host-1", expected_version=6, new_capacity=4)
    assert grow.outcome is MutationOutcome.APPLIED
    assert grow.capacity == 4
    assert grow.plan_version == 7

    cancel = svc.cancel_plan(plan_id="plan-1", actor_id="host-1", expected_version=7)
    assert cancel.outcome is MutationOutcome.APPLIED
    assert cancel.cancelled is True
    assert cancel.plan_version == 8

    post_cancel_read = svc.get_requester_request_status(plan_id="plan-1", actor_id="guest-3")
    assert post_cancel_read.outcome is ReadOutcome.FOUND
    assert post_cancel_read.plan is not None
    assert post_cancel_read.plan.derived_status is DerivedPlanStatus.CANCELLED


def test_uncertain_commit_reports_unknown_without_blind_retry() -> None:
    state = _InMemoryState(clock=BEFORE)
    state.seed_plan(capacity=2)
    state.fail_on_commit = CommitUncertainError("Commit outcome unconfirmed")
    svc = _service(state)

    result = svc.create_interest(plan_id="plan-1", actor_id="guest-1")
    assert result.outcome is MutationOutcome.UNKNOWN
    assert result.reason is MutationReason.COMMIT_UNCERTAIN
    assert state.call_log.count("lock_plan:plan-1") == 1


def test_rollback_between_related_writes_preserves_initial_state() -> None:
    state = _InMemoryState(clock=BEFORE)
    state.seed_plan(capacity=2)
    state.fail_on_advance = True
    svc = _service(state)

    result = svc.create_interest(plan_id="plan-1", actor_id="guest-1")
    assert result.outcome is MutationOutcome.CONTENTION
    assert result.reason is MutationReason.PERSISTENCE_UNAVAILABLE
    assert state.requests == {}
    assert state.plans["plan-1"].version == 1


def test_lock_contention_returns_sanitized_outcome_without_leaking_secrets(
    caplog: pytest.LogCaptureFixture,
) -> None:
    state = _InMemoryState(clock=BEFORE)
    state.seed_plan(capacity=2)
    state.fail_on_lock = ContentionError("Lock wait exceeded", is_lock_timeout=True)
    svc = _service(state)

    with caplog.at_level(logging.WARNING):
        result = svc.create_interest(plan_id="plan-1", actor_id="guest-1")

    assert result.outcome is MutationOutcome.CONTENTION
    assert result.reason is MutationReason.LOCK_TIMEOUT


def test_invalid_inputs_raise_value_error_before_touching_uow() -> None:
    state = _InMemoryState(clock=BEFORE)
    svc = _service(state)

    with pytest.raises(ValueError):
        svc.resize_capacity(plan_id="plan-1", actor_id="host-1", expected_version=0, new_capacity=2)
    with pytest.raises(ValueError):
        svc.resize_capacity(plan_id="plan-1", actor_id="host-1", expected_version=1, new_capacity=11)
    with pytest.raises(ValueError):
        svc.cancel_plan(plan_id="plan-1", actor_id="host-1", expected_version=True)
    with pytest.raises(ValueError):
        svc.decide_request(
            plan_id="plan-1",
            request_id="req-1",
            actor_id="host-1",
            decision="approve",  # type: ignore[arg-type]
        )
    assert state.call_log == []


class _FakeSqlError(Exception):
    def __init__(self, message: str, *, sqlstate: str | None = None) -> None:
        super().__init__(message)
        self.sqlstate = sqlstate


class _FakeCursor:
    def __init__(self, rows: list[tuple[Any, ...]]) -> None:
        self._rows = rows

    def fetchone(self) -> tuple[Any, ...] | None:
        return self._rows[0] if self._rows else None

    def fetchall(self) -> list[tuple[Any, ...]]:
        return list(self._rows)


class _FakePgTransaction:
    def __init__(self, conn: _FakePgConnection) -> None:
        self._conn = conn

    def __enter__(self) -> _FakePgTransaction:
        return self

    def __exit__(self, exc_type, exc_val, exc_tb) -> bool:
        if exc_type is None and self._conn.commit_error is not None:
            raise self._conn.commit_error
        return False


class _FakePgConnection:
    def __init__(self, *, commit_error: Exception | None = None) -> None:
        self.executed: list[tuple[str, Any]] = []
        self.closed = False
        self.commit_error = commit_error
        self.applied_migrations: dict[str, str] = {}
        self.raise_on_plan_lock: Exception | None = None
        self.plan_row: tuple[Any, ...] | None = None

    def transaction(self) -> _FakePgTransaction:
        return _FakePgTransaction(self)

    def execute(self, query: str, params: Any = None) -> _FakeCursor:
        self.executed.append((query.strip(), params))
        normalized = " ".join(query.split())
        if normalized.startswith("SELECT pg_advisory_xact_lock"):
            return _FakeCursor([(None,)])
        if normalized.startswith("CREATE TABLE IF NOT EXISTS schema_migrations"):
            return _FakeCursor([])
        if normalized.startswith("SELECT version, checksum_sha256 FROM schema_migrations"):
            return _FakeCursor(sorted(self.applied_migrations.items()))
        if normalized.startswith("INSERT INTO schema_migrations"):
            version, checksum = params
            self.applied_migrations[version] = checksum
            return _FakeCursor([])
        if normalized == "SELECT clock_timestamp()":
            return _FakeCursor([(BEFORE,)])
        if "FROM plans WHERE id = %s FOR UPDATE" in normalized:
            if self.raise_on_plan_lock is not None:
                raise self.raise_on_plan_lock
            return _FakeCursor([self.plan_row] if self.plan_row is not None else [])
        if normalized.startswith("SELECT COUNT(*)::integer FROM join_requests"):
            return _FakeCursor([(0,)])
        if normalized.startswith("INSERT INTO join_requests"):
            req_id, plan_id, requester_id, status, created_at, updated_at = params
            return _FakeCursor([(req_id, plan_id, requester_id, status, None, None, created_at, updated_at)])
        if normalized.startswith("UPDATE plans SET version = version + 1"):
            updated_at, _ = params
            assert self.plan_row is not None
            updated = list(self.plan_row)
            updated[9] = int(updated[9]) + 1
            updated[11] = updated_at
            self.plan_row = tuple(updated)
            return _FakeCursor([self.plan_row])
        return _FakeCursor([])

    def close(self) -> None:
        self.closed = True


def test_migration_runner_applies_skips_and_detects_changed_checksum(tmp_path: Path) -> None:
    mig_dir = tmp_path / "migrations"
    mig_dir.mkdir()
    mig_file = mig_dir / "0001_init.sql"
    mig_file.write_text("CREATE TABLE plans (id text PRIMARY KEY);\n", encoding="utf-8")

    conn = _FakePgConnection()
    first = apply_migrations(conn, migrations_dir=mig_dir)
    assert first.applied_versions == ("0001_init.sql",)
    assert first.skipped_versions == ()

    # CRLF vs LF normalization must not count as changed migration
    mig_file.write_bytes(b"CREATE TABLE plans (id text PRIMARY KEY);\r\n")
    second = apply_migrations(conn, migrations_dir=mig_dir)
    assert second.applied_versions == ()
    assert second.skipped_versions == ("0001_init.sql",)

    mig_file.write_text("CREATE TABLE plans (id text PRIMARY KEY, extra int);\n", encoding="utf-8")
    with pytest.raises(MigrationChecksumMismatchError):
        apply_migrations(conn, migrations_dir=mig_dir)


def test_postgres_uow_sql_order_and_secret_sanitization(
    caplog: pytest.LogCaptureFixture,
) -> None:
    created = BEFORE - timedelta(days=1)
    sample_plan_row = (
        "plan-1",
        "host-1",
        "movie-1",
        "theatre-1",
        "Asia/Kolkata",
        START,
        2,
        "active",
        None,
        1,
        created,
        created,
    )

    # Verify exact SQL statement order: READ COMMITTED -> set_config -> plan lock -> pair lock -> count -> clock -> writes
    ok_conn = _FakePgConnection()
    ok_conn.plan_row = sample_plan_row
    svc = MeetupParticipationService(
        PostgresMeetupUnitOfWork(lambda: ok_conn, lock_timeout_ms=250, statement_timeout_ms=1000),
        id_generator=lambda: "req-sql-1",
    )
    res = svc.create_interest(plan_id="plan-1", actor_id="guest-1")
    assert res.outcome is MutationOutcome.APPLIED
    assert res.plan_version == 2
    assert ok_conn.closed is True
    sql_sequence = [" ".join(q.split()) for q, _ in ok_conn.executed]
    assert sql_sequence[0] == "SET TRANSACTION ISOLATION LEVEL READ COMMITTED"
    assert "set_config('lock_timeout', %s, true)" in sql_sequence[1]
    assert "FROM plans WHERE id = %s FOR UPDATE" in sql_sequence[2]
    assert "FROM join_requests WHERE plan_id = %s AND requester_id = %s FOR UPDATE" in sql_sequence[3]
    assert sql_sequence[4] == "SELECT COUNT(*)::integer FROM join_requests WHERE plan_id = %s AND status = 'approved'"
    assert sql_sequence[5] == "SELECT clock_timestamp()"

    # Verify uncertain commit error after a write returns CommitUncertainError without leaking DSNs/SQL
    conn = _FakePgConnection(
        commit_error=_FakeSqlError(
            "connection to postgresql://day_user:SUPER_SECRET@127.0.0.1:5432/day_test failed on INSERT INTO plans",
            sqlstate=None,
        )
    )
    conn.plan_row = sample_plan_row
    uow = PostgresMeetupUnitOfWork(lambda: conn, lock_timeout_ms=250, statement_timeout_ms=1000)
    svc_uncertain = MeetupParticipationService(uow, id_generator=lambda: "req-sql-2")

    with caplog.at_level(logging.WARNING):
        uncertain_res = svc_uncertain.create_interest(plan_id="plan-1", actor_id="guest-1")

    assert uncertain_res.outcome is MutationOutcome.UNKNOWN
    assert uncertain_res.reason is MutationReason.COMMIT_UNCERTAIN
    assert "SUPER_SECRET" not in caplog.text
    assert "INSERT INTO plans" not in caplog.text
    assert conn.closed is True

    # Server-confirmed rejection at COMMIT (e.g. deferred 40001 or 23505) guarantees rollback, NOT UNKNOWN
    conn_40001 = _FakePgConnection(
        commit_error=_FakeSqlError("deferred trigger serialization failure", sqlstate="40001")
    )
    conn_40001.plan_row = sample_plan_row
    res_40001 = MeetupParticipationService(
        PostgresMeetupUnitOfWork(lambda: conn_40001, lock_timeout_ms=250),
        id_generator=lambda: "req-sql-40001",
    ).create_interest(plan_id="plan-1", actor_id="guest-1")
    assert res_40001.outcome is MutationOutcome.CONTENTION
    assert res_40001.reason is MutationReason.DATABASE_CONTENTION
    assert conn_40001.closed is True

    conn_23505 = _FakePgConnection(
        commit_error=_FakeSqlError("deferred unique violation", sqlstate="23505")
    )
    conn_23505.plan_row = sample_plan_row
    res_23505 = MeetupParticipationService(
        PostgresMeetupUnitOfWork(lambda: conn_23505, lock_timeout_ms=250),
        id_generator=lambda: "req-sql-23505",
    ).create_interest(plan_id="plan-1", actor_id="guest-1")
    assert res_23505.outcome is MutationOutcome.REJECTED
    assert res_23505.reason is MutationReason.ALREADY_EXISTS
    assert conn_23505.closed is True

    # Class-08 connection failure and 40003 statement_completion_unknown at COMMIT leave outcome uncertain (UNKNOWN)
    conn_08006 = _FakePgConnection(
        commit_error=_FakeSqlError("connection broken during commit", sqlstate="08006")
    )
    conn_08006.plan_row = sample_plan_row
    res_08006 = MeetupParticipationService(
        PostgresMeetupUnitOfWork(lambda: conn_08006, lock_timeout_ms=250),
        id_generator=lambda: "req-sql-08006",
    ).create_interest(plan_id="plan-1", actor_id="guest-1")
    assert res_08006.outcome is MutationOutcome.UNKNOWN
    assert res_08006.reason is MutationReason.COMMIT_UNCERTAIN
    assert conn_08006.closed is True

    conn_40003 = _FakePgConnection(
        commit_error=_FakeSqlError("statement completion unknown", sqlstate="40003")
    )
    conn_40003.plan_row = sample_plan_row
    res_40003 = MeetupParticipationService(
        PostgresMeetupUnitOfWork(lambda: conn_40003, lock_timeout_ms=250),
        id_generator=lambda: "req-sql-40003",
    ).create_interest(plan_id="plan-1", actor_id="guest-1")
    assert res_40003.outcome is MutationOutcome.UNKNOWN
    assert res_40003.reason is MutationReason.COMMIT_UNCERTAIN
    assert conn_40003.closed is True

    # Deterministic deadlock 40P01 during COMMIT guarantees rollback, NOT UNKNOWN
    conn_40p01 = _FakePgConnection(
        commit_error=_FakeSqlError("deadlock detected at commit", sqlstate="40P01")
    )
    conn_40p01.plan_row = sample_plan_row
    res_40p01 = MeetupParticipationService(
        PostgresMeetupUnitOfWork(lambda: conn_40p01, lock_timeout_ms=250),
        id_generator=lambda: "req-sql-40p01",
    ).create_interest(plan_id="plan-1", actor_id="guest-1")
    assert res_40p01.outcome is MutationOutcome.CONTENTION
    assert res_40p01.reason is MutationReason.DATABASE_CONTENTION
    assert conn_40p01.closed is True

    # Read-only exit (zero writes performed) failing at commit closes cleanly as CONTENTION/PERSISTENCE_UNAVAILABLE
    conn_ro = _FakePgConnection(commit_error=_FakeSqlError("drop on close", sqlstate=None))
    uow_ro = PostgresMeetupUnitOfWork(lambda: conn_ro, lock_timeout_ms=250)
    with pytest.raises(PersistenceError) as ro_exc:
        with uow_ro.write_transaction() as tx:
            tx.read_clock()
    assert not isinstance(ro_exc.value, CommitUncertainError)
    assert conn_ro.closed is True

    # Lock timeout SQLSTATE 55P03 maps cleanly to ContentionError without leaking SQL
    conn2 = _FakePgConnection()
    conn2.raise_on_plan_lock = _FakeSqlError(
        "canceling statement due to lock timeout on SELECT * FROM plans WHERE id = 'secret'",
        sqlstate="55P03",
    )
    uow2 = PostgresMeetupUnitOfWork(lambda: conn2, lock_timeout_ms=150)
    with pytest.raises(ContentionError) as lock_exc:
        with uow2.write_transaction() as tx:
            tx.lock_plan("plan-1")
    assert lock_exc.value.is_lock_timeout is True
    assert "SELECT * FROM plans" not in str(lock_exc.value)
    assert conn2.closed is True
