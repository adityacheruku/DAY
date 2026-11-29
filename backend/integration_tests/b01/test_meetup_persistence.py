"""Real PostgreSQL 17.12 integration tests for B01 application services."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
import logging
import uuid

import psycopg
import pytest

from day_backend.adapters.postgres.migrations import apply_migrations
from day_backend.adapters.postgres.repository import (
    PostgresMeetupUnitOfWork,
    provision_fixture_plan,
)
from day_backend.application.models import (
    DerivedPlanStatus,
    MutationOutcome,
    MutationReason,
    ReadOutcome,
)
from day_backend.application.services import MeetupParticipationService
from day_backend.domain.request_transitions import RequestStatus


@pytest.fixture
def migrated_postgres(postgres_server):
    with postgres_server.connect() as conn:
        apply_migrations(conn)
    return postgres_server


def _new_service(server, **uow_kwargs) -> MeetupParticipationService:
    uow = PostgresMeetupUnitOfWork(server.connect, **uow_kwargs)
    return MeetupParticipationService(uow)


def _seed_plan(
    server,
    *,
    organizer_id: str = "host-1",
    capacity: int = 2,
    delta_from_now: timedelta = timedelta(hours=3),
) -> str:
    plan_id = f"plan-{uuid.uuid4()}"
    with server.connect() as conn:
        with conn.transaction():
            db_now = conn.execute("SELECT clock_timestamp()").fetchone()[0].astimezone(timezone.utc)
        provision_fixture_plan(
            conn,
            plan_id=plan_id,
            organizer_id=organizer_id,
            movie_id="movie-1",
            theatre_id="theatre-1",
            theatre_timezone="Asia/Kolkata",
            starts_at=db_now + delta_from_now,
            capacity=capacity,
        )
    return plan_id


def test_full_service_lifecycle_fresh_connections_and_recreation(migrated_postgres) -> None:
    plan_id = _seed_plan(migrated_postgres, capacity=1)
    svc1 = _new_service(migrated_postgres)

    # Create pending interest
    c1 = svc1.create_interest(plan_id=plan_id, actor_id="guest-1")
    assert c1.outcome is MutationOutcome.APPLIED
    assert c1.plan_version == 2
    assert c1.approved_count == 0
    assert c1.available_seats == 1
    req1_id = c1.request.request_id

    # Second service instance (fresh recreation) approves
    svc2 = _new_service(migrated_postgres)
    a1 = svc2.approve_request(plan_id=plan_id, request_id=req1_id, actor_id="host-1")
    assert a1.outcome is MutationOutcome.APPLIED
    assert a1.request.status is RequestStatus.APPROVED
    assert a1.plan_version == 3
    assert a1.approved_count == 1
    assert a1.available_seats == 0

    # Unchanged replay preserves timestamps and version
    replay = svc2.approve_request(plan_id=plan_id, request_id=req1_id, actor_id="host-1")
    assert replay.outcome is MutationOutcome.UNCHANGED
    assert replay.plan_version == 3

    # Fresh DB connection verifies committed state and occupancy derivation
    with migrated_postgres.connect() as conn:
        with conn.transaction():
            row = conn.execute(
                "SELECT version, capacity, status FROM plans WHERE id = %s", (plan_id,)
            ).fetchone()
            occ = conn.execute(
                "SELECT COUNT(*) FROM join_requests WHERE plan_id = %s AND status = 'approved'",
                (plan_id,),
            ).fetchone()[0]
    assert row == (3, 1, "active")
    assert occ == 1

    # Withdraw frees seat and persists across fresh service
    svc3 = _new_service(migrated_postgres)
    w1 = svc3.withdraw_request(plan_id=plan_id, request_id=req1_id, actor_id="guest-1")
    assert w1.outcome is MutationOutcome.APPLIED
    assert w1.approved_count == 0
    assert w1.available_seats == 1
    assert w1.plan_version == 4

    # Resize, unchanged resize, and cancel
    r_same = svc3.resize_capacity(plan_id=plan_id, actor_id="host-1", expected_version=4, new_capacity=1)
    assert r_same.outcome is MutationOutcome.UNCHANGED
    r_grow = svc3.resize_capacity(plan_id=plan_id, actor_id="host-1", expected_version=4, new_capacity=3)
    assert r_grow.outcome is MutationOutcome.APPLIED
    assert r_grow.plan_version == 5
    can = svc3.cancel_plan(plan_id=plan_id, actor_id="host-1", expected_version=5)
    assert can.outcome is MutationOutcome.APPLIED
    assert can.cancelled is True
    assert can.plan_version == 6

    # Fresh reads verify scopes
    org = svc3.list_organizer_requests(plan_id=plan_id, actor_id="host-1")
    assert org.outcome is ReadOutcome.FOUND
    assert org.plan.derived_status is DerivedPlanStatus.CANCELLED
    assert len(org.requests) == 1
    assert org.requests[0].status is RequestStatus.WITHDRAWN


def test_lifetime_duplicates_rejected_across_all_four_statuses(migrated_postgres) -> None:
    plan_id = _seed_plan(migrated_postgres, capacity=5)
    svc = _new_service(migrated_postgres)

    # Pending
    g_pend = svc.create_interest(plan_id=plan_id, actor_id="guest-pending")
    assert g_pend.outcome is MutationOutcome.APPLIED
    assert svc.create_interest(plan_id=plan_id, actor_id="guest-pending").reason is MutationReason.ALREADY_EXISTS

    # Approved
    g_app = svc.create_interest(plan_id=plan_id, actor_id="guest-approved")
    assert svc.approve_request(plan_id=plan_id, request_id=g_app.request.request_id, actor_id="host-1").outcome is MutationOutcome.APPLIED
    assert svc.create_interest(plan_id=plan_id, actor_id="guest-approved").reason is MutationReason.ALREADY_EXISTS

    # Declined
    g_dec = svc.create_interest(plan_id=plan_id, actor_id="guest-declined")
    assert svc.decline_request(plan_id=plan_id, request_id=g_dec.request.request_id, actor_id="host-1").outcome is MutationOutcome.APPLIED
    assert svc.create_interest(plan_id=plan_id, actor_id="guest-declined").reason is MutationReason.ALREADY_EXISTS

    # Withdrawn
    g_wth = svc.create_interest(plan_id=plan_id, actor_id="guest-withdrawn")
    assert svc.withdraw_request(plan_id=plan_id, request_id=g_wth.request.request_id, actor_id="guest-withdrawn").outcome is MutationOutcome.APPLIED
    assert svc.create_interest(plan_id=plan_id, actor_id="guest-withdrawn").reason is MutationReason.ALREADY_EXISTS


def test_unauthorized_actors_and_mismatched_plan_request(migrated_postgres) -> None:
    plan_a = _seed_plan(migrated_postgres, organizer_id="host-a", capacity=2)
    plan_b = _seed_plan(migrated_postgres, organizer_id="host-b", capacity=2)
    svc = _new_service(migrated_postgres)

    c_a = svc.create_interest(plan_id=plan_a, actor_id="guest-1")
    assert c_a.outcome is MutationOutcome.APPLIED
    req_a = c_a.request.request_id

    # Organizer cannot self-request
    self_req = svc.create_interest(plan_id=plan_a, actor_id="host-a")
    assert self_req.reason is MutationReason.INACCESSIBLE

    # Mismatched plan/request fails INACCESSIBLE even for host-b or host-a
    assert svc.approve_request(plan_id=plan_b, request_id=req_a, actor_id="host-b").reason is MutationReason.INACCESSIBLE
    assert svc.approve_request(plan_id=plan_b, request_id=req_a, actor_id="host-a").reason is MutationReason.INACCESSIBLE
    assert svc.withdraw_request(plan_id=plan_b, request_id=req_a, actor_id="guest-1").reason is MutationReason.INACCESSIBLE

    # Wrong actor
    assert svc.approve_request(plan_id=plan_a, request_id=req_a, actor_id="guest-1").reason is MutationReason.INACCESSIBLE
    assert svc.withdraw_request(plan_id=plan_a, request_id=req_a, actor_id="host-a").reason is MutationReason.INACCESSIBLE
    assert svc.list_organizer_requests(plan_id=plan_a, actor_id="guest-1").outcome is ReadOutcome.INACCESSIBLE


def test_rollback_after_injected_failure_between_related_writes(migrated_postgres) -> None:
    plan_id = _seed_plan(migrated_postgres, capacity=2)

    def _boom() -> None:
        raise RuntimeError("injected failure between join_requests write and plan version advance")

    svc = _new_service(migrated_postgres, after_request_write=_boom)
    res = svc.create_interest(plan_id=plan_id, actor_id="guest-1")
    assert res.outcome is MutationOutcome.CONTENTION
    assert res.reason is MutationReason.PERSISTENCE_UNAVAILABLE

    # Fresh connection confirms neither request row nor plan version increment survived.
    with migrated_postgres.connect() as conn:
        with conn.transaction():
            version = conn.execute("SELECT version FROM plans WHERE id = %s", (plan_id,)).fetchone()[0]
            count = conn.execute("SELECT COUNT(*) FROM join_requests WHERE plan_id = %s", (plan_id,)).fetchone()[0]
    assert version == 1
    assert count == 0


def test_uncertain_commit_and_bounded_lock_wait_sanitize_secrets(
    migrated_postgres,
    caplog: pytest.LogCaptureFixture,
) -> None:
    plan_id = _seed_plan(migrated_postgres, capacity=2)

    class _CommitFailingConnection:
        def __init__(self, inner: psycopg.Connection) -> None:
            self._inner = inner

        def transaction(self):
            inner_tx = self._inner.transaction()

            class _TxWrapper:
                def __enter__(self_tx):
                    return inner_tx.__enter__()

                def __exit__(self_tx, exc_type, exc_val, exc_tb):
                    inner_tx.__exit__(exc_type, exc_val, exc_tb)
                    if exc_type is None:
                        raise psycopg.OperationalError(
                            "lost connection to postgres://user:SECRET_PW@127.0.0.1/day_test during COMMIT"
                        )
                    return False

            return _TxWrapper()

        def execute(self, *args, **kwargs):
            return self._inner.execute(*args, **kwargs)

        def close(self) -> None:
            self._inner.close()

    svc_uncertain = MeetupParticipationService(
        PostgresMeetupUnitOfWork(lambda: _CommitFailingConnection(migrated_postgres.connect()))
    )
    with caplog.at_level(logging.WARNING):
        res_unknown = svc_uncertain.create_interest(plan_id=plan_id, actor_id="guest-uncertain")
    assert res_unknown.outcome is MutationOutcome.UNKNOWN
    assert res_unknown.reason is MutationReason.COMMIT_UNCERTAIN
    assert "SECRET_PW" not in caplog.text

    # Fresh connection verifies lost-ack commit DID actually persist (and was not blindly retried).
    with migrated_postgres.connect() as conn:
        with conn.transaction():
            uncertain_version = conn.execute(
                "SELECT version FROM plans WHERE id = %s", (plan_id,)
            ).fetchone()[0]
            uncertain_rows = conn.execute(
                "SELECT requester_id, status FROM join_requests WHERE plan_id = %s AND requester_id = %s",
                (plan_id, "guest-uncertain"),
            ).fetchall()
    assert uncertain_version == 2
    assert uncertain_rows == [("guest-uncertain", "pending")]

    # SQLSTATE 40003 (statement_completion_unknown) at COMMIT preserves UNKNOWN/COMMIT_UNCERTAIN.
    class _StatementCompletionUnknownConn(_CommitFailingConnection):
        def transaction(self):
            inner_tx = self._inner.transaction()

            class _TxWrapper:
                def __enter__(self_tx):
                    inner_tx.__enter__()
                    return self_tx

                def __exit__(self_tx, exc_type, exc, tb):
                    inner_tx.__exit__(exc_type, exc, tb)
                    if exc_type is None:

                        class _Sql40003Error(RuntimeError):
                            sqlstate = "40003"

                        raise _Sql40003Error("statement completion unknown after commit")
                    return False

            return _TxWrapper()

    svc_40003 = MeetupParticipationService(
        PostgresMeetupUnitOfWork(lambda: _StatementCompletionUnknownConn(migrated_postgres.connect()))
    )
    res_40003 = svc_40003.create_interest(plan_id=plan_id, actor_id="guest-40003")
    assert res_40003.outcome is MutationOutcome.UNKNOWN
    assert res_40003.reason is MutationReason.COMMIT_UNCERTAIN

    # Server-confirmed deferred rejection at COMMIT (SQLSTATE 40001) returns CONTENTION, not UNKNOWN,
    # and fresh readback proves clean rollback.
    rollback_plan_id = _seed_plan(migrated_postgres, capacity=2)
    fn_name = f"pr20_r1_reject_commit_{uuid.uuid4().hex[:8]}"
    trig_name = f"trg_{fn_name}"
    with migrated_postgres.connect() as conn:
        with conn.transaction():
            conn.execute(
                f"""
                CREATE FUNCTION {fn_name}() RETURNS trigger AS $$
                BEGIN
                    IF NEW.requester_id = 'guest-rollback' THEN
                        RAISE EXCEPTION 'deferred commit serialization failure'
                            USING ERRCODE = '40001';
                    END IF;
                    RETURN NULL;
                END;
                $$ LANGUAGE plpgsql;
                """
            )
            conn.execute(
                f"""
                CREATE CONSTRAINT TRIGGER {trig_name}
                AFTER INSERT ON join_requests
                DEFERRABLE INITIALLY DEFERRED
                FOR EACH ROW
                EXECUTE FUNCTION {fn_name}();
                """
            )
    try:
        res_confirmed_rollback = _new_service(migrated_postgres).create_interest(
            plan_id=rollback_plan_id, actor_id="guest-rollback"
        )
        assert res_confirmed_rollback.outcome is MutationOutcome.CONTENTION
        assert res_confirmed_rollback.reason is MutationReason.DATABASE_CONTENTION

        with migrated_postgres.connect() as conn:
            with conn.transaction():
                rb_version = conn.execute(
                    "SELECT version FROM plans WHERE id = %s", (rollback_plan_id,)
                ).fetchone()[0]
                rb_count = conn.execute(
                    "SELECT COUNT(*) FROM join_requests WHERE plan_id = %s", (rollback_plan_id,)
                ).fetchone()[0]
        assert rb_version == 1
        assert rb_count == 0
    finally:
        with migrated_postgres.connect() as conn:
            with conn.transaction():
                conn.execute(f"DROP TRIGGER IF EXISTS {trig_name} ON join_requests")
                conn.execute(f"DROP FUNCTION IF EXISTS {fn_name}()")

    # Bounded lock wait returns CONTENTION / LOCK_TIMEOUT without leaking SQL
    with migrated_postgres.connect() as holder:
        with holder.transaction():
            holder.execute("SELECT 1 FROM plans WHERE id = %s FOR UPDATE", (plan_id,))
            bounded_svc = _new_service(migrated_postgres, lock_timeout_ms=100)
            res_locked = bounded_svc.create_interest(plan_id=plan_id, actor_id="guest-locked")
    assert res_locked.outcome is MutationOutcome.CONTENTION
    assert res_locked.reason is MutationReason.LOCK_TIMEOUT
