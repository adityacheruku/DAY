"""Repeatable local B01 persistence & service demonstration on a disposable database.

Requires an explicitly selected disposable PostgreSQL 17.12 database via
``--dsn`` or ``--env-dsn`` and the opt-in ``postgres`` dependency group.
Fixture plan creation here is development/demo support only, not an approved
public plan-posting workflow.
"""

from __future__ import annotations

import argparse
from datetime import timedelta, timezone
import json
import os
import sys
import uuid

import psycopg

from day_backend.adapters.postgres.migrations import apply_migrations
from day_backend.adapters.postgres.repository import (
    PostgresMeetupUnitOfWork,
    provision_fixture_plan,
)
from day_backend.application.services import MeetupParticipationService


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Demonstrate B01 migrations, services, and committed reads on a disposable PostgreSQL DB."
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--dsn", help="PostgreSQL DSN for the disposable local database.")
    group.add_argument(
        "--env-dsn",
        help="Environment variable name holding the disposable PostgreSQL DSN.",
    )
    parser.add_argument("--lock-timeout-ms", type=int, default=2000)
    parser.add_argument("--statement-timeout-ms", type=int, default=3000)
    parser.add_argument(
        "--plan-id",
        default=None,
        help="Optional synthetic plan ID (defaults to a unique demo-<uuid> ID).",
    )
    return parser.parse_args(argv)


def _resolve_dsn(args: argparse.Namespace) -> str:
    if args.dsn:
        return str(args.dsn)
    value = os.environ.get(args.env_dsn, "").strip()
    if not value:
        raise SystemExit(f"Environment variable {args.env_dsn!r} is empty or unset.")
    return value


def main(argv: list[str] | None = None) -> int:
    args = _parse_args(argv)
    dsn = _resolve_dsn(args)
    plan_id = args.plan_id or f"demo-plan-{uuid.uuid4().hex[:8]}"

    def connect() -> psycopg.Connection:
        return psycopg.connect(
            dsn,
            connect_timeout=3,
            options=f"-c statement_timeout={args.statement_timeout_ms}",
        )

    # 1. Explicit migration application (never automatic on import/startup).
    with connect() as mig_conn:
        migration_report = apply_migrations(mig_conn)

    # 2. Fictional fixture plan provisioning (development support only).
    with connect() as seed_conn:
        with seed_conn.transaction():
            db_now = (
                seed_conn.execute("SELECT clock_timestamp()")
                .fetchone()[0]
                .astimezone(timezone.utc)
            )
        fixture_plan = provision_fixture_plan(
            seed_conn,
            plan_id=plan_id,
            organizer_id="org-demo-1",
            movie_id="movie-demo-1",
            theatre_id="theatre-demo-1",
            theatre_timezone="Asia/Kolkata",
            starts_at=db_now + timedelta(hours=4),
            capacity=2,
        )

    # 3. Execute accepted B01 service flows via PostgreSQL UnitOfWork.
    uow = PostgresMeetupUnitOfWork(
        connect,
        lock_timeout_ms=args.lock_timeout_ms,
        statement_timeout_ms=args.statement_timeout_ms,
    )
    service = MeetupParticipationService(uow)

    created_1 = service.create_interest(plan_id=plan_id, actor_id="guest-demo-1")
    created_2 = service.create_interest(plan_id=plan_id, actor_id="guest-demo-2")
    assert created_1.request is not None

    approved_1 = service.approve_request(
        plan_id=plan_id,
        request_id=created_1.request.request_id,
        actor_id="org-demo-1",
    )
    withdrawn_1 = service.withdraw_request(
        plan_id=plan_id,
        request_id=created_1.request.request_id,
        actor_id="guest-demo-1",
    )
    resubmit_rejected = service.create_interest(plan_id=plan_id, actor_id="guest-demo-1")
    resized = service.resize_capacity(
        plan_id=plan_id,
        actor_id="org-demo-1",
        expected_version=withdrawn_1.plan_version,  # type: ignore[arg-type]
        new_capacity=4,
    )
    cancelled = service.cancel_plan(
        plan_id=plan_id,
        actor_id="org-demo-1",
        expected_version=resized.plan_version,  # type: ignore[arg-type]
    )

    # 4. Read committed state via a brand-new database connection + scoped read service.
    with connect() as verify_conn:
        with verify_conn.transaction():
            committed_plan = verify_conn.execute(
                "SELECT id, capacity, status, version FROM plans WHERE id = %s",
                (plan_id,),
            ).fetchone()
            committed_occupancy = verify_conn.execute(
                "SELECT COUNT(*)::integer FROM join_requests WHERE plan_id = %s AND status = 'approved'",
                (plan_id,),
            ).fetchone()[0]
            committed_requests = verify_conn.execute(
                "SELECT requester_id, status FROM join_requests WHERE plan_id = %s ORDER BY created_at ASC, id ASC",
                (plan_id,),
            ).fetchall()

    organizer_view = service.list_organizer_requests(plan_id=plan_id, actor_id="org-demo-1")
    guest1_view = service.get_requester_request_status(plan_id=plan_id, actor_id="guest-demo-1")

    summary = {
        "fixture_plan_id": fixture_plan.plan_id,
        "migrations": {
            "applied": list(migration_report.applied_versions),
            "skipped": list(migration_report.skipped_versions),
        },
        "service_steps": {
            "create_1": created_1.outcome.value,
            "create_2": created_2.outcome.value,
            "approve_1": approved_1.outcome.value,
            "withdraw_1": withdrawn_1.outcome.value,
            "resubmit_rejected": {
                "outcome": resubmit_rejected.outcome.value,
                "reason": resubmit_rejected.reason.value if resubmit_rejected.reason else None,
            },
            "resize_capacity": {
                "outcome": resized.outcome.value,
                "capacity": resized.capacity,
                "version": resized.plan_version,
            },
            "cancel_plan": {
                "outcome": cancelled.outcome.value,
                "cancelled": cancelled.cancelled,
                "version": cancelled.plan_version,
            },
        },
        "fresh_connection_readback": {
            "plan": {
                "id": committed_plan[0],
                "capacity": committed_plan[1],
                "status": committed_plan[2],
                "version": committed_plan[3],
            },
            "derived_approved_occupancy": committed_occupancy,
            "requests": [{"requester_id": r[0], "status": r[1]} for r in committed_requests],
        },
        "scoped_reads": {
            "organizer_request_count": len(organizer_view.requests),
            "guest_1_status": guest1_view.request.status.value if guest1_view.request else None,
        },
    }
    print(json.dumps(summary, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
