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

    with migrated_postgres.connect() as conn:
        with conn.transaction():
            approved_count = conn.execute(
                "SELECT COUNT(*) FROM join_requests WHERE plan_id = %s AND status = 'approved'",
                (plan_id,),
            ).fetchone()[0]
            version = conn.execute("SELECT version FROM plans WHERE id = %s", (plan_id,)).fetchone()[0]
    assert approved_count == 1
    assert version == 4  # 1 initial + 2 creates + 1 winning approval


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

    with migrated_postgres.connect() as conn:
        with conn.transaction():
            cap = conn.execute("SELECT capacity FROM plans WHERE id = %s", (plan_id,)).fetchone()[0]
            occ = conn.execute("SELECT COUNT(*) FROM join_requests WHERE plan_id = %s AND status = 'approved'", (plan_id,)).fetchone()[0]
    assert occ <= cap
    assert not (res_app.outcome is MutationOutcome.APPLIED and res_shr.outcome is MutationOutcome.APPLIED)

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

    # Cancel either won first (app CLOSED) or lost version (STALE)
    if r_can.outcome is MutationOutcome.APPLIED:
        assert r_app.outcome is MutationOutcome.REJECTED and r_app.reason is MutationReason.CLOSED
    else:
        assert r_can.outcome is MutationOutcome.REJECTED and r_can.reason is MutationReason.STALE
        assert r_app.outcome is MutationOutcome.APPLIED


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
    if ra.outcome is MutationOutcome.APPLIED:
        # Approval ran first, then approved withdrawal freed the seat
        assert rw.approved_count == 0
    else:
        assert ra.outcome is MutationOutcome.REJECTED and ra.reason is MutationReason.INVALID_TRANSITION

    # Parallel duplicate creation for same (plan, guest) leaves one lifetime row
    lock_held.clear()
    release_lock.clear()
    with ThreadPoolExecutor(max_workers=3) as pool:
        holder_fut = pool.submit(hold_plan_lock, plan_id)
        assert lock_held.wait(timeout=3.0)
        fc1 = pool.submit(_new_service(migrated_postgres).create_interest, plan_id=plan_id, actor_id="guest-dup")
        fc2 = pool.submit(_new_service(migrated_postgres).create_interest, plan_id=plan_id, actor_id="guest-dup")
        _wait_until_lock_waiters(migrated_postgres, expected_waiters=2)
        release_lock.set()
        holder_fut.result()
        c_res = [fc1.result(), fc2.result()]

    assert sum(1 for r in c_res if r.outcome is MutationOutcome.APPLIED) == 1
    assert sum(1 for r in c_res if r.reason is MutationReason.ALREADY_EXISTS) == 1


def test_lock_waiter_crossing_screening_cutoff_fails_closed(migrated_postgres) -> None:
    plan_id = _seed_plan(migrated_postgres, capacity=2, starts_delta=timedelta(milliseconds=450))
    svc = _new_service(migrated_postgres)
    req_id = svc.create_interest(plan_id=plan_id, actor_id="guest-1").request.request_id

    with ThreadPoolExecutor(max_workers=1) as pool:
        with migrated_postgres.connect() as holder:
            with holder.transaction():
                starts_at = holder.execute(
                    "SELECT starts_at FROM plans WHERE id = %s FOR UPDATE", (plan_id,)
                ).fetchone()[0]

                fut = pool.submit(
                    _new_service(migrated_postgres, lock_timeout_ms=5000).approve_request,
                    plan_id=plan_id,
                    request_id=req_id,
                    actor_id="host-1",
                )
                _wait_until_lock_waiters(migrated_postgres, expected_waiters=1)
                # Hold the lock until the database clock reaches or passes starts_at.
                while True:
                    db_now = holder.execute("SELECT clock_timestamp()").fetchone()[0]
                    if db_now >= starts_at:
                        break
                    time.sleep(0.03)
            # Transaction exited and lock released AFTER db_now >= starts_at.
            outcome = fut.result()
    assert outcome.outcome is MutationOutcome.REJECTED
    assert outcome.reason is MutationReason.CLOSED

    with migrated_postgres.connect() as conn:
        with conn.transaction():
            req_status = conn.execute("SELECT status FROM join_requests WHERE id = %s", (req_id,)).fetchone()[0]
            version = conn.execute("SELECT version FROM plans WHERE id = %s", (plan_id,)).fetchone()[0]
    assert req_status == RequestStatus.PENDING.value
    assert version == 2
