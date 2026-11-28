"""Real PostgreSQL 17.12 concurrency integration tests for B01 lock ordering and clock cutoff."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta, timezone
import threading
import time
import uuid

import pytest

from day_backend.adapters.postgres.migrations import apply_migrations
from day_backend.adapters.postgres.repository import (
    PostgresMeetupUnitOfWork,
    provision_fixture_plan,
)
from day_backend.application.models import MutationOutcome, MutationReason
from day_backend.application.services import MeetupParticipationService
from day_backend.domain.request_transitions import RequestStatus


@pytest.fixture
def migrated_postgres(postgres_server):
    with postgres_server.connect() as conn:
        apply_migrations(conn)
    return postgres_server


def _new_service(server, *, lock_timeout_ms: int = 5000) -> MeetupParticipationService:
    return MeetupParticipationService(
        PostgresMeetupUnitOfWork(server.connect, lock_timeout_ms=lock_timeout_ms)
    )


def _seed_plan(server, *, capacity: int = 1, starts_delta: timedelta = timedelta(hours=2)) -> str:
    plan_id = f"plan-{uuid.uuid4()}"
    with server.connect() as conn:
        with conn.transaction():
            now = conn.execute("SELECT clock_timestamp()").fetchone()[0].astimezone(timezone.utc)
        provision_fixture_plan(
            conn,
            plan_id=plan_id,
            organizer_id="host-1",
            movie_id="movie-1",
            theatre_id="theatre-1",
            theatre_timezone="Asia/Kolkata",
            starts_at=now + starts_delta,
            capacity=capacity,
        )
    return plan_id


def _wait_until_lock_waiters(server, *, expected_waiters: int, timeout_s: float = 4.0) -> None:
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        with server.connect() as conn:
            with conn.transaction():
                waiters = conn.execute(
                    "SELECT COUNT(*) FROM pg_stat_activity "
                    "WHERE datname = current_database() "
                    "AND pid <> pg_backend_pid() "
                    "AND wait_event_type = 'Lock'"
                ).fetchone()[0]
        if waiters >= expected_waiters:
            return
        time.sleep(0.02)
    pytest.fail(f"Expected at least {expected_waiters} active PostgreSQL lock waiters")


def _read_fresh_plan_and_requests(server, plan_id: str):
    with server.connect() as conn:
        with conn.transaction():
            plan_row = conn.execute(
                "SELECT capacity, status, cancelled_at, version, updated_at "
                "FROM plans WHERE id = %s",
                (plan_id,),
            ).fetchone()
            occ = conn.execute(
                "SELECT COUNT(*)::integer FROM join_requests "
                "WHERE plan_id = %s AND status = 'approved'",
                (plan_id,),
            ).fetchone()[0]
            req_rows = conn.execute(
                "SELECT id, requester_id, status, decided_at, withdrawn_at, created_at, updated_at "
                "FROM join_requests WHERE plan_id = %s ORDER BY created_at ASC, id ASC",
                (plan_id,),
            ).fetchall()
    return plan_row, occ, {row[0]: row for row in req_rows}, req_rows


def test_parallel_last_seat_approvals_only_one_wins(migrated_postgres) -> None:
    plan_id = _seed_plan(migrated_postgres, capacity=1)
    svc = _new_service(migrated_postgres)
    r1 = svc.create_interest(plan_id=plan_id, actor_id="guest-1").request.request_id
    r2 = svc.create_interest(plan_id=plan_id, actor_id="guest-2").request.request_id

    lock_held = threading.Event()
    release_lock = threading.Event()

    def hold_plan_lock() -> None:
        with migrated_postgres.connect() as holder:
            with holder.transaction():
                holder.execute("SELECT 1 FROM plans WHERE id = %s FOR UPDATE", (plan_id,))
                lock_held.set()
                assert release_lock.wait(timeout=5.0)

    with ThreadPoolExecutor(max_workers=3) as pool:
        holder_fut = pool.submit(hold_plan_lock)
        assert lock_held.wait(timeout=3.0)
        f1 = pool.submit(_new_service(migrated_postgres).approve_request, plan_id=plan_id, request_id=r1, actor_id="host-1")
        f2 = pool.submit(_new_service(migrated_postgres).approve_request, plan_id=plan_id, request_id=r2, actor_id="host-1")
        _wait_until_lock_waiters(migrated_postgres, expected_waiters=2)
        release_lock.set()
        holder_fut.result()
        outcomes = [f1.result(), f2.result()]

    applied = [o for o in outcomes if o.outcome is MutationOutcome.APPLIED]
    rejected = [o for o in outcomes if o.outcome is MutationOutcome.REJECTED]
    assert len(applied) == 1
    assert len(rejected) == 1
    assert rejected[0].reason is MutationReason.FULL

    winner = applied[0]
    assert winner.plan_version == 4
    assert winner.approved_count == 1
    assert winner.available_seats == 0

    plan_row, occ, req_by_id, _ = _read_fresh_plan_and_requests(migrated_postgres, plan_id)
    cap, status, cancelled_at, version, plan_updated_at = plan_row
    assert (cap, status, cancelled_at, version, occ) == (1, "active", None, 4, 1)

    win_id = winner.request.request_id
    lose_id = r2 if win_id == r1 else r1
    assert req_by_id[win_id][2] == "approved"
    assert req_by_id[win_id][3] is not None
    assert req_by_id[win_id][4] is None
    assert req_by_id[win_id][6] == plan_updated_at
    assert req_by_id[lose_id][2] == "pending"
    assert req_by_id[lose_id][3] is None
    assert req_by_id[lose_id][6] == req_by_id[lose_id][5]


def test_parallel_approval_vs_resize_and_cancel_serialize_validly(migrated_postgres) -> None:
    # Approval vs shrink below new occupancy candidate
    plan_id = _seed_plan(migrated_postgres, capacity=2)
    svc = _new_service(migrated_postgres)
    r1 = svc.create_interest(plan_id=plan_id, actor_id="guest-1").request.request_id
    svc.approve_request(plan_id=plan_id, request_id=r1, actor_id="host-1")
    r2 = svc.create_interest(plan_id=plan_id, actor_id="guest-2").request.request_id
    # Current version is 4 (1 + create + approve + create)

    lock_held = threading.Event()
    release_lock = threading.Event()

    def hold_plan_lock(pid: str) -> None:
        with migrated_postgres.connect() as holder:
            with holder.transaction():
                holder.execute("SELECT 1 FROM plans WHERE id = %s FOR UPDATE", (pid,))
                lock_held.set()
                assert release_lock.wait(timeout=5.0)

    with ThreadPoolExecutor(max_workers=3) as pool:
        holder_fut = pool.submit(hold_plan_lock, plan_id)
        assert lock_held.wait(timeout=3.0)
        f_approve = pool.submit(_new_service(migrated_postgres).approve_request, plan_id=plan_id, request_id=r2, actor_id="host-1")
        f_shrink = pool.submit(_new_service(migrated_postgres).resize_capacity, plan_id=plan_id, actor_id="host-1", expected_version=4, new_capacity=1)
        _wait_until_lock_waiters(migrated_postgres, expected_waiters=2)
        release_lock.set()
        holder_fut.result()
        res_app = f_approve.result()
        res_shr = f_shrink.result()

    plan_row, occ, req_by_id, _ = _read_fresh_plan_and_requests(migrated_postgres, plan_id)
    cap, status, cancelled_at, version, plan_updated_at = plan_row
    assert occ <= cap
    assert (status, cancelled_at, version) == ("active", None, 5)
    assert req_by_id[r1][2] == "approved"

    if res_app.outcome is MutationOutcome.APPLIED:
        # Order A: approval won first (version -> 5), shrink failed STALE
        assert res_shr.outcome is MutationOutcome.REJECTED and res_shr.reason is MutationReason.STALE
        assert (cap, occ) == (2, 2)
        assert req_by_id[r2][2] == "approved"
        assert req_by_id[r2][3] is not None
        assert req_by_id[r2][6] == plan_updated_at
    else:
        # Order B: shrink won first (capacity -> 1, version -> 5), approval failed FULL
        assert res_shr.outcome is MutationOutcome.APPLIED and res_shr.plan_version == 5
        assert res_app.outcome is MutationOutcome.REJECTED and res_app.reason is MutationReason.FULL
        assert (cap, occ) == (1, 1)
        assert plan_updated_at == res_shr.updated_at
        assert req_by_id[r2][2] == "pending"
        assert req_by_id[r2][3] is None
        assert req_by_id[r2][6] == req_by_id[r2][5]

    # Approval vs cancellation race
    plan_c = _seed_plan(migrated_postgres, capacity=2)
    rc = _new_service(migrated_postgres).create_interest(plan_id=plan_c, actor_id="guest-c").request.request_id
    lock_held.clear()
    release_lock.clear()
    with ThreadPoolExecutor(max_workers=3) as pool:
        holder_fut = pool.submit(hold_plan_lock, plan_c)
        assert lock_held.wait(timeout=3.0)
        f_app = pool.submit(_new_service(migrated_postgres).approve_request, plan_id=plan_c, request_id=rc, actor_id="host-1")
        f_can = pool.submit(_new_service(migrated_postgres).cancel_plan, plan_id=plan_c, actor_id="host-1", expected_version=2)
        _wait_until_lock_waiters(migrated_postgres, expected_waiters=2)
        release_lock.set()
        holder_fut.result()
        r_app = f_app.result()
        r_can = f_can.result()

    plan_c_row, occ_c, req_c_by_id, _ = _read_fresh_plan_and_requests(migrated_postgres, plan_c)
    cap_c, status_c, cancelled_at_c, version_c, updated_c = plan_c_row
    assert (cap_c, version_c) == (2, 3)

    if r_can.outcome is MutationOutcome.APPLIED:
        assert r_app.outcome is MutationOutcome.REJECTED and r_app.reason is MutationReason.CLOSED
        assert (status_c, cancelled_at_c, occ_c) == ("cancelled", r_can.cancelled_at, 0)
        assert updated_c == r_can.updated_at
        assert req_c_by_id[rc][2] == "pending"
        assert req_c_by_id[rc][3] is None
        assert req_c_by_id[rc][6] == req_c_by_id[rc][5]
    else:
        assert r_can.outcome is MutationOutcome.REJECTED and r_can.reason is MutationReason.STALE
        assert r_app.outcome is MutationOutcome.APPLIED and r_app.plan_version == 3
        assert (status_c, cancelled_at_c, occ_c) == ("active", None, 1)
        assert req_c_by_id[rc][2] == "approved"
        assert req_c_by_id[rc][3] is not None
        assert req_c_by_id[rc][6] == updated_c


def test_parallel_withdrawal_vs_approval_and_duplicate_creates(migrated_postgres) -> None:
    plan_id = _seed_plan(migrated_postgres, capacity=2)
    svc = _new_service(migrated_postgres)
    req_id = svc.create_interest(plan_id=plan_id, actor_id="guest-1").request.request_id

    lock_held = threading.Event()
    release_lock = threading.Event()

    def hold_plan_lock(pid: str) -> None:
        with migrated_postgres.connect() as holder:
            with holder.transaction():
                holder.execute("SELECT 1 FROM plans WHERE id = %s FOR UPDATE", (pid,))
                lock_held.set()
                assert release_lock.wait(timeout=5.0)

    with ThreadPoolExecutor(max_workers=3) as pool:
        holder_fut = pool.submit(hold_plan_lock, plan_id)
        assert lock_held.wait(timeout=3.0)
        f_w = pool.submit(_new_service(migrated_postgres).withdraw_request, plan_id=plan_id, request_id=req_id, actor_id="guest-1")
        f_a = pool.submit(_new_service(migrated_postgres).approve_request, plan_id=plan_id, request_id=req_id, actor_id="host-1")
        _wait_until_lock_waiters(migrated_postgres, expected_waiters=2)
        release_lock.set()
        holder_fut.result()
        rw = f_w.result()
        ra = f_a.result()

    assert rw.outcome is MutationOutcome.APPLIED
    assert rw.approved_count == 0

    plan_row, occ, req_by_id, _ = _read_fresh_plan_and_requests(migrated_postgres, plan_id)
    cap, status, cancelled_at, version, plan_updated_at = plan_row
    row_w = req_by_id[req_id]
    assert (cap, status, cancelled_at, occ) == (2, "active", None, 0)
    assert row_w[2] == "withdrawn"
    assert row_w[4] is not None  # withdrawn_at
    assert row_w[6] == row_w[4] == plan_updated_at

    if ra.outcome is MutationOutcome.APPLIED:
        # Approval ran first (version -> 3), then approved withdrawal freed the seat (version -> 4)
        assert ra.plan_version == 3
        assert rw.plan_version == 4
        assert version == 4
        assert row_w[3] is not None  # decided_at preserved from earlier approval
        assert row_w[4] >= row_w[3]
    else:
        # Pending withdrawal ran first (version -> 3), then stale/replayed approval failed INVALID_TRANSITION
        assert ra.outcome is MutationOutcome.REJECTED and ra.reason is MutationReason.INVALID_TRANSITION
        assert rw.plan_version == 3
        assert version == 3
        assert row_w[3] is None  # never approved or declined

    # Parallel duplicate creation for same (plan, guest) leaves one lifetime row and version == 2
    plan_dup = _seed_plan(migrated_postgres, capacity=2)
    lock_held.clear()
    release_lock.clear()
    with ThreadPoolExecutor(max_workers=3) as pool:
        holder_fut = pool.submit(hold_plan_lock, plan_dup)
        assert lock_held.wait(timeout=3.0)
        fc1 = pool.submit(_new_service(migrated_postgres).create_interest, plan_id=plan_dup, actor_id="guest-dup")
        fc2 = pool.submit(_new_service(migrated_postgres).create_interest, plan_id=plan_dup, actor_id="guest-dup")
        _wait_until_lock_waiters(migrated_postgres, expected_waiters=2)
        release_lock.set()
        holder_fut.result()
        c_res = [fc1.result(), fc2.result()]

    applied_c = [r for r in c_res if r.outcome is MutationOutcome.APPLIED]
    rejected_c = [r for r in c_res if r.outcome is MutationOutcome.REJECTED]
    assert len(applied_c) == 1
    assert len(rejected_c) == 1
    assert rejected_c[0].reason is MutationReason.ALREADY_EXISTS
    assert rejected_c[0].request is None and rejected_c[0].plan_version is None
    assert applied_c[0].plan_version == 2

    dup_plan_row, dup_occ, _, dup_rows = _read_fresh_plan_and_requests(migrated_postgres, plan_dup)
    assert (dup_plan_row[0], dup_plan_row[1], dup_plan_row[3], dup_occ) == (2, "active", 2, 0)
    assert len(dup_rows) == 1
    assert dup_rows[0][1] == "guest-dup"
    assert dup_rows[0][2] == "pending"
    assert dup_rows[0][3] is None and dup_rows[0][4] is None
    assert dup_rows[0][6] == dup_rows[0][5] == dup_plan_row[4]


def test_lock_waiter_crossing_screening_cutoff_fails_closed(migrated_postgres) -> None:
    # Use a generous 2.5s lead window and assert the waiter is blocked on PostgreSQL
    # strictly BEFORE starts_at so slow container startup cannot cause false passes.
    plan_id = _seed_plan(migrated_postgres, capacity=2, starts_delta=timedelta(seconds=2.5))
    svc = _new_service(migrated_postgres)
    create_res = svc.create_interest(plan_id=plan_id, actor_id="guest-1")
    assert create_res.outcome is MutationOutcome.APPLIED
    req_id = create_res.request.request_id

    with ThreadPoolExecutor(max_workers=1) as pool:
        with migrated_postgres.connect() as holder:
            with holder.transaction():
                starts_at, pre_lock_version, pre_lock_updated = holder.execute(
                    "SELECT starts_at, version, updated_at FROM plans WHERE id = %s FOR UPDATE",
                    (plan_id,),
                ).fetchone()

                fut = pool.submit(
                    _new_service(migrated_postgres, lock_timeout_ms=10000).approve_request,
                    plan_id=plan_id,
                    request_id=req_id,
                    actor_id="host-1",
                )
                _wait_until_lock_waiters(migrated_postgres, expected_waiters=1)
                blocked_before_cutoff = holder.execute(
                    "SELECT clock_timestamp() < %s", (starts_at,)
                ).fetchone()[0]
                assert blocked_before_cutoff is True, (
                    "Contender must already be blocked on the plan lock before screening cutoff"
                )

                # Hold the lock until the database clock reaches or passes starts_at.
                while True:
                    db_now = holder.execute("SELECT clock_timestamp()").fetchone()[0]
                    if db_now >= starts_at:
                        break
                    time.sleep(0.02)
            # Transaction exited and lock released strictly AFTER db_now >= starts_at.
            outcome = fut.result()

    assert outcome.outcome is MutationOutcome.REJECTED
    assert outcome.reason is MutationReason.CLOSED

    plan_row, occ, req_by_id, _ = _read_fresh_plan_and_requests(migrated_postgres, plan_id)
    assert (plan_row[1], plan_row[3], plan_row[4], occ) == ("active", pre_lock_version, pre_lock_updated, 0)
    assert req_by_id[req_id][2] == RequestStatus.PENDING.value
    assert req_by_id[req_id][3] is None
    assert req_by_id[req_id][6] == req_by_id[req_id][5]
