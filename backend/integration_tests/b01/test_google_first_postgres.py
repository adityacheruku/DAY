"""Issue #61 (D-046): Google-first sign-in and deferred profile against real PostgreSQL."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import date, timedelta, timezone
import threading
import uuid

from fastapi.testclient import TestClient
import psycopg
import pytest

from day_backend.adapters.postgres.auth_repository import PgAuthUnitOfWork
from day_backend.adapters.postgres.migrations import apply_migrations
from day_backend.adapters.postgres.repository import PostgresMeetupUnitOfWork, provision_fixture_plan
from day_backend.application.auth_services import AuthOutcome, AuthService
from day_backend.application.services import MeetupParticipationService
from day_backend.transport.app import create_slice_app
from integration_tests.b01.test_auth_postgres import PG_TEST_POLICY, _PgTestGoogle

PILOT = replace(PG_TEST_POLICY, phone_verification_required=False)
PEPPER = b"pg-integration-test-pepper-32bytes"


@pytest.fixture
def migrated(postgres_server):
    with postgres_server.connect() as conn:
        apply_migrations(conn)
    return postgres_server


def _service(server) -> AuthService:
    return AuthService(
        PgAuthUnitOfWork(server.connect),
        secret_pepper=PEPPER,
        policy=PILOT,
        google_verifier=_PgTestGoogle(),
    )


def _signin(svc: AuthService, sub: str, ip: str = "198.51.100.9"):
    nonce = svc.issue_auth_nonce(purpose="google_signin", client_ip=ip).nonce
    return svc.signin_with_google(id_token=f"pg-google:{sub}:{nonce}", nonce=nonce)


def _count(server, sql: str, params=()) -> int:
    with server.connect() as conn:
        return conn.execute(sql, params).fetchone()[0]


def test_profile_columns_are_all_or_none(migrated) -> None:
    with migrated.connect() as conn:
        conn.execute("INSERT INTO accounts (account_id) VALUES (%s::uuid)", (str(uuid.uuid4()),))
        conn.commit()
        for name, dob, at in (
            ("Ravi", None, None),
            (None, "1995-05-05", None),
            ("Ravi", "1995-05-05", None),
            (None, None, "2026-12-12T00:00:00Z"),
        ):
            with pytest.raises(psycopg.errors.CheckViolation):
                conn.execute(
                    "INSERT INTO accounts (account_id, display_name, declared_dob, declaration_accepted_at) "
                    "VALUES (%s::uuid, %s, %s, %s)",
                    (str(uuid.uuid4()), name, dob, at),
                )
            conn.rollback()
        conn.execute(
            "INSERT INTO accounts (account_id, display_name, declared_dob, declaration_accepted_at) "
            "VALUES (%s::uuid, 'Ravi', '1995-05-05', now())",
            (str(uuid.uuid4()),),
        )
        conn.commit()


def test_google_signup_profile_and_second_signin_on_postgres(migrated) -> None:
    svc = _service(migrated)
    first = _signin(svc, "pg-sub-1")
    assert first.outcome is AuthOutcome.APPLIED and first.new_account is True
    with migrated.connect() as conn:
        row = conn.execute(
            "SELECT display_name, declared_dob, declaration_accepted_at, onboarding_complete, phone_hash "
            "FROM accounts WHERE account_id = %s::uuid",
            (first.account_id,),
        ).fetchone()
        assert row == (None, None, None, True, None)
        assert conn.execute(
            "SELECT method FROM backup_methods WHERE account_id = %s::uuid", (first.account_id,)
        ).fetchone() == ("google",)

    done = svc.complete_profile(
        account_id=first.account_id,
        session_scope="full",
        display_name="Ravi",
        declared_dob=date(1995, 5, 5),
        adult_declaration_accepted=True,
    )
    assert done.outcome is AuthOutcome.APPLIED
    twice = svc.complete_profile(
        account_id=first.account_id,
        session_scope="full",
        display_name="Other",
        declared_dob=date(1990, 1, 1),
        adult_declaration_accepted=True,
    )
    assert twice.outcome is AuthOutcome.REJECTED

    again = _signin(svc, "pg-sub-1")
    assert again.outcome is AuthOutcome.APPLIED and again.new_account is False
    assert again.account_id == first.account_id
    assert _count(migrated, "SELECT count(*) FROM google_links WHERE google_sub = 'pg-sub-1'") == 1
    assert _count(
        migrated,
        "SELECT count(*) FROM accounts WHERE account_id = %s::uuid AND display_name = 'Ravi'",
        (first.account_id,),
    ) == 1


def test_nonce_cannot_be_replayed_and_signin_nonce_rows_are_anonymous(migrated) -> None:
    svc = _service(migrated)
    nonce = svc.issue_auth_nonce(purpose="google_signin", client_ip="198.51.100.20").nonce
    assert _count(
        migrated,
        "SELECT count(*) FROM auth_nonces WHERE nonce = %s AND account_id IS NULL AND purpose = 'google_signin'",
        (nonce,),
    ) == 1
    token = f"pg-google:pg-sub-replay:{nonce}"
    assert svc.signin_with_google(id_token=token, nonce=nonce).outcome is AuthOutcome.APPLIED
    assert svc.signin_with_google(id_token=token, nonce=nonce).outcome is AuthOutcome.REJECTED
    assert _count(migrated, "SELECT count(*) FROM google_links WHERE google_sub = 'pg-sub-replay'") == 1


def test_two_first_signins_with_same_google_sub_leave_exactly_one_account(migrated) -> None:
    orphans = (
        "SELECT count(*) FROM accounts a WHERE a.display_name IS NULL "
        "AND NOT EXISTS (SELECT 1 FROM google_links g WHERE g.account_id = a.account_id) "
        "AND a.phone_hash IS NULL"
    )
    orphans_before = _count(migrated, orphans)
    svc = _service(migrated)
    nonces = [
        svc.issue_auth_nonce(purpose="google_signin", client_ip=f"198.51.100.{30 + i}").nonce
        for i in range(2)
    ]
    barrier = threading.Barrier(2)

    def attempt(nonce: str):
        barrier.wait()
        return svc.signin_with_google(id_token=f"pg-google:pg-sub-race:{nonce}", nonce=nonce)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, nonces))
    assert all(r.outcome in (AuthOutcome.APPLIED, AuthOutcome.CONTENTION) for r in results)
    assert any(r.outcome is AuthOutcome.APPLIED for r in results)
    assert _count(migrated, "SELECT count(*) FROM google_links WHERE google_sub = 'pg-sub-race'") == 1
    # No orphan profile-less account is left behind by the loser.
    assert _count(migrated, orphans) == orphans_before


def test_signin_nonce_budget_uses_its_own_scope_on_postgres(migrated) -> None:
    svc = AuthService(
        PgAuthUnitOfWork(migrated.connect),
        secret_pepper=PEPPER,
        policy=replace(PILOT, google_signin_nonce_max_per_ip_window=2),
        google_verifier=_PgTestGoogle(),
    )
    ip = "198.51.100.77"
    outcomes = [svc.issue_auth_nonce(purpose="google_signin", client_ip=ip).outcome for _ in range(3)]
    assert outcomes == [AuthOutcome.APPLIED, AuthOutcome.APPLIED, AuthOutcome.REJECTED]
    assert _count(migrated, "SELECT count(*) FROM otp_abuse_limits WHERE scope_kind = 'nonce_signin'") >= 1


def test_http_browse_then_join_after_profile_on_postgres(migrated) -> None:
    with migrated.connect() as conn:
        with conn.transaction():
            now = conn.execute("SELECT clock_timestamp()").fetchone()[0].astimezone(timezone.utc)
        provision_fixture_plan(
            conn,
            plan_id="pg-google-plan-1",
            organizer_id="org-mira-1",
            movie_id="movie-glass-comet",
            theatre_id="theatre-lantern-hall",
            theatre_timezone="Asia/Kolkata",
            starts_at=now + timedelta(days=5),
            capacity=3,
        )
    app = create_slice_app(
        service=MeetupParticipationService(PostgresMeetupUnitOfWork(migrated.connect)),
        auth_service=_service(migrated),
        include_auth_routes=True,
    )
    with TestClient(app) as client:
        nonce = client.post("/auth/v1/signin/google/nonce").json()["nonce"]
        body = client.post(
            "/auth/v1/signin/google",
            json={"id_token": f"pg-google:pg-http-sub:{nonce}", "nonce": nonce},
        ).json()
        h = {"Authorization": f"Bearer {body['session_token']}"}
        assert client.get("/slice/v1/meetups", headers=h).status_code == 200
        blocked = client.post("/slice/v1/meetups/pg-google-plan-1/interest", headers=h)
        assert blocked.status_code == 403 and blocked.json()["code"] == "profile_incomplete"
        done = client.post(
            "/auth/v1/profile/complete",
            json={"display_name": "Ravi", "declared_dob": "1995-05-05", "adult_declaration_accepted": True},
            headers=h,
        )
        assert done.status_code == 200
        assert client.get("/slice/v1/me/access", headers=h).json()["access_eligible"] is True
        assert client.post("/slice/v1/meetups/pg-google-plan-1/interest", headers=h).status_code == 201
