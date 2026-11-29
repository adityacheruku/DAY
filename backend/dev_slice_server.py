"""Development-only local FastAPI server for the B01 connected slice.

Provides signed opaque dev Bearer tokens (never caller-controlled actor headers)
and dev-only fixture seeding for local/emulator testing. Supports an explicitly
selected disposable PostgreSQL DSN (--dsn / --env-dsn) or an explicitly opted-in
DEV_ONLY_IN_MEMORY store (--in-memory; never a substitute for PostgreSQL proof).
"""

from __future__ import annotations

import argparse
from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime, timedelta, timezone
import hmac
import hashlib
import json
import os
from pathlib import Path
import secrets
import sys
import threading

from fastapi import APIRouter
import uvicorn

from day_backend.application.models import StoredPlan, StoredRequest
from day_backend.application.services import MeetupParticipationService
from day_backend.domain.request_transitions import RequestStatus
from day_backend.transport.app import create_slice_app
from day_backend.transport.auth import (
    AuthenticatedActor,
    AuthenticationRequiredError,
    VerificationState,
    parse_bearer_token,
)


class DevTokenAuthenticator:
    """Development/test HMAC-verified opaque Bearer token authenticator."""

    def __init__(self, actors_by_token: dict[str, AuthenticatedActor]) -> None:
        self._secret = secrets.token_bytes(32)
        self._macs: dict[str, AuthenticatedActor] = {}
        self.tokens_by_actor_id: dict[str, str] = {}
        for token, actor in actors_by_token.items():
            digest = hmac.new(self._secret, token.encode("utf-8"), hashlib.sha256).hexdigest()
            self._macs[digest] = actor
            self.tokens_by_actor_id[actor.actor_id] = token

    def authenticate(self, authorization_header: str | None) -> AuthenticatedActor:
        token = parse_bearer_token(authorization_header)
        digest = hmac.new(self._secret, token.encode("utf-8"), hashlib.sha256).hexdigest()
        for stored_digest, actor in self._macs.items():
            if hmac.compare_digest(digest, stored_digest):
                return actor
        raise AuthenticationRequiredError("Invalid bearer token.")


class _DevMemoryState:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.plans: dict[str, StoredPlan] = {}
        self.requests: dict[str, StoredRequest] = {}
        self.fail_next_withdraw_commit_uncertain = False
        self.fail_next_persist_commit = True

    def reset_fixtures(self) -> None:
        now = datetime.now(timezone.utc)
        with self.lock:
            self.plans.clear()
            self.requests.clear()
            self.fail_next_withdraw_commit_uncertain = False
            self.fail_next_persist_commit = True
            self.plans["the-glass-comet"] = StoredPlan(
                plan_id="the-glass-comet",
                organizer_id="org-mira-1",
                movie_id="movie-glass-comet",
                theatre_id="theatre-lantern-hall",
                theatre_timezone="Asia/Kolkata",
                starts_at=now + timedelta(days=5),
                capacity=8,
                cancelled=False,
                cancelled_at=None,
                version=1,
                created_at=now,
                updated_at=now,
            )
            self.plans["silent-atlas"] = StoredPlan(
                plan_id="silent-atlas",
                organizer_id="org-arjun-1",
                movie_id="movie-silent-atlas",
                theatre_id="theatre-meridian",
                theatre_timezone="Asia/Kolkata",
                starts_at=now + timedelta(days=7),
                capacity=6,
                cancelled=False,
                cancelled_at=None,
                version=1,
                created_at=now,
                updated_at=now,
            )
            self.plans["paper-harbour"] = StoredPlan(
                plan_id="paper-harbour",
                organizer_id="org-kavya-1",
                movie_id="movie-paper-harbour",
                theatre_id="theatre-old-cinema",
                theatre_timezone="Asia/Kolkata",
                starts_at=now + timedelta(days=9),
                capacity=1,
                cancelled=False,
                cancelled_at=None,
                version=1,
                created_at=now,
                updated_at=now,
            )


class _DevMemoryWriteTx:
    def __init__(self, state: _DevMemoryState) -> None:
        self._state = state
        self._plans = dict(state.plans)
        self._requests = dict(state.requests)
        self._wrote = False

    def lock_plan(self, plan_id: str) -> StoredPlan | None:
        return self._plans.get(plan_id)

    def lock_request_by_id(self, plan_id: str, request_id: str) -> StoredRequest | None:
        req = self._requests.get(request_id)
        if req is None or req.plan_id != plan_id:
            return None
        return req

    def lock_request_by_pair(self, plan_id: str, requester_id: str) -> StoredRequest | None:
        for req in self._requests.values():
            if req.plan_id == plan_id and req.requester_id == requester_id:
                return req
        return None

    def count_approved_requests(self, plan_id: str) -> int:
        return sum(
            1
            for req in self._requests.values()
            if req.plan_id == plan_id and req.status is RequestStatus.APPROVED
        )

    def read_clock(self) -> datetime:
        return datetime.now(timezone.utc)

    def insert_request(self, *, request_id: str, plan_id: str, requester_id: str, status: RequestStatus, created_at: datetime) -> StoredRequest:
        self._wrote = True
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

    def update_request_status(self, *, request_id: str, status: RequestStatus, decided_at: datetime | None, withdrawn_at: datetime | None, updated_at: datetime) -> StoredRequest:
        self._wrote = True
        row = replace(
            self._requests[request_id],
            status=status,
            decided_at=decided_at,
            withdrawn_at=withdrawn_at,
            updated_at=updated_at,
        )
        self._requests[request_id] = row
        return row

    def advance_plan(self, *, plan_id: str, updated_at: datetime, new_capacity: int | None = None, cancelled_at: datetime | None = None) -> StoredPlan:
        self._wrote = True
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
        from day_backend.application.ports import CommitUncertainError

        if self._wrote and self._state.fail_next_withdraw_commit_uncertain:
            persist = self._state.fail_next_persist_commit
            self._state.fail_next_withdraw_commit_uncertain = False
            self._state.fail_next_persist_commit = True
            if persist:
                self._state.plans = self._plans
                self._state.requests = self._requests
            raise CommitUncertainError("Simulated lost commit acknowledgment")
        self._state.plans = self._plans
        self._state.requests = self._requests


class _DevMemoryReadTx:
    def __init__(self, state: _DevMemoryState) -> None:
        self._state = state

    def get_plan(self, plan_id: str) -> StoredPlan | None:
        return self._state.plans.get(plan_id)

    def list_plans(self) -> tuple[StoredPlan, ...]:
        return tuple(sorted(self._state.plans.values(), key=lambda p: (p.starts_at, p.plan_id)))

    def get_request_by_pair(self, plan_id: str, requester_id: str) -> StoredRequest | None:
        for req in self._state.requests.values():
            if req.plan_id == plan_id and req.requester_id == requester_id:
                return req
        return None

    def list_requests_for_requester(self, requester_id: str) -> tuple[StoredRequest, ...]:
        rows = [r for r in self._state.requests.values() if r.requester_id == requester_id]
        rows.sort(key=lambda r: (r.created_at, r.request_id), reverse=True)
        return tuple(rows)

    def list_requests_for_plan(self, plan_id: str) -> tuple[StoredRequest, ...]:
        rows = [r for r in self._state.requests.values() if r.plan_id == plan_id]
        rows.sort(key=lambda r: (r.created_at, r.request_id))
        return tuple(rows)

    def count_approved_requests(self, plan_id: str) -> int:
        return sum(
            1
            for req in self._state.requests.values()
            if req.plan_id == plan_id and req.status is RequestStatus.APPROVED
        )

    def list_approved_counts(self) -> dict[str, int]:
        counts: dict[str, int] = {}
        for req in self._state.requests.values():
            if req.status is RequestStatus.APPROVED:
                counts[req.plan_id] = counts.get(req.plan_id, 0) + 1
        return counts

    def read_clock(self) -> datetime:
        return datetime.now(timezone.utc)


class _DevMemoryUoW:
    def __init__(self, state: _DevMemoryState) -> None:
        self._state = state

    @contextmanager
    def write_transaction(self):
        with self._state.lock:
            tx = _DevMemoryWriteTx(self._state)
            yield tx
            tx.commit()

    @contextmanager
    def read_transaction(self):
        with self._state.lock:
            yield _DevMemoryReadTx(self._state)


def build_dev_actors() -> dict[str, AuthenticatedActor]:
    return {
        f"dev-guest-{secrets.token_hex(12)}": AuthenticatedActor(
            actor_id="guest-demo-1",
            display_name="Aarav Mehta",
            declared_age=28,
            mobile_verified=True,
            adult_declaration_accepted=True,
            verification_state=VerificationState.ELIGIBLE,
        ),
        f"dev-org-{secrets.token_hex(12)}": AuthenticatedActor(
            actor_id="org-mira-1",
            display_name="Mira Sol",
            declared_age=31,
            mobile_verified=True,
            adult_declaration_accepted=True,
            verification_state=VerificationState.ELIGIBLE,
        ),
        f"dev-org2-{secrets.token_hex(12)}": AuthenticatedActor(
            actor_id="org-arjun-1",
            display_name="Arjun Sen",
            declared_age=29,
            mobile_verified=True,
            adult_declaration_accepted=True,
            verification_state=VerificationState.ELIGIBLE,
        ),
    }


def _build_dev_app(*, dsn: str | None, in_memory: bool, session_file: Path | None):
    actors = build_dev_actors()
    auth = DevTokenAuthenticator(actors)
    dev_router = APIRouter(prefix="/dev-only", tags=["dev-only-fixture"])

    if in_memory:
        mem_state = _DevMemoryState()
        mem_state.reset_fixtures()
        service = MeetupParticipationService(_DevMemoryUoW(mem_state))

        @dev_router.post("/fixtures/reset")
        def reset_dev_fixtures() -> dict[str, str]:
            mem_state.reset_fixtures()
            return {"mode": "DEV_ONLY_IN_MEMORY", "status": "reset"}

        @dev_router.post("/fixtures/fail-next-commit-uncertain")
        def fail_next_commit_uncertain(persist: bool = True) -> dict[str, str]:
            with mem_state.lock:
                mem_state.fail_next_withdraw_commit_uncertain = True
                mem_state.fail_next_persist_commit = persist
            return {"status": "armed", "persist": str(persist).lower()}
    else:
        assert dsn is not None
        import psycopg
        from day_backend.adapters.postgres.migrations import apply_migrations
        from day_backend.adapters.postgres.repository import (
            PostgresMeetupUnitOfWork,
            provision_fixture_plan,
        )

        def connect() -> psycopg.Connection:
            return psycopg.connect(dsn, connect_timeout=3, options="-c statement_timeout=3000")

        with connect() as mig_conn:
            apply_migrations(mig_conn)
            with mig_conn.transaction():
                now = mig_conn.execute("SELECT clock_timestamp()").fetchone()[0].astimezone(timezone.utc)
                existing = mig_conn.execute("SELECT COUNT(*) FROM plans").fetchone()[0]
            if existing == 0:
                for pid, org, mov, th, cap, days in (
                    ("the-glass-comet", "org-mira-1", "movie-glass-comet", "theatre-lantern-hall", 8, 5),
                    ("silent-atlas", "org-arjun-1", "movie-silent-atlas", "theatre-meridian", 6, 7),
                    ("paper-harbour", "org-kavya-1", "movie-paper-harbour", "theatre-old-cinema", 1, 9),
                ):
                    provision_fixture_plan(
                        mig_conn,
                        plan_id=pid,
                        organizer_id=org,
                        movie_id=mov,
                        theatre_id=th,
                        theatre_timezone="Asia/Kolkata",
                        starts_at=now + timedelta(days=days),
                        capacity=cap,
                    )
        service = MeetupParticipationService(PostgresMeetupUnitOfWork(connect))

    if session_file is not None:
        session_file.parent.mkdir(parents=True, exist_ok=True)
        session_file.write_text(
            json.dumps(
                {
                    "mode": "DEV_ONLY_IN_MEMORY" if in_memory else "POSTGRES",
                    "tokens": auth.tokens_by_actor_id,
                },
                indent=2,
            ),
            encoding="utf-8",
        )

    return create_slice_app(
        service=service,
        access_boundary=auth,
        dev_fixture_router=dev_router,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Run local dev-only B01 connected-slice server.")
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--dsn", help="Disposable PostgreSQL DSN.")
    mode.add_argument("--env-dsn", help="Env var holding disposable PostgreSQL DSN.")
    mode.add_argument(
        "--in-memory",
        action="store_true",
        help="Explicit DEV_ONLY_IN_MEMORY mode for UI/HTTP dev when Docker PostgreSQL is unavailable.",
    )
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--session-file", type=Path, default=None)
    args = parser.parse_args(argv)

    dsn = args.dsn
    if args.env_dsn:
        dsn = os.environ.get(args.env_dsn, "").strip()
        if not dsn:
            raise SystemExit(f"Env var {args.env_dsn!r} is empty or unset.")

    app = _build_dev_app(dsn=dsn, in_memory=args.in_memory, session_file=args.session_file)
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
