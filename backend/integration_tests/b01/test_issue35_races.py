"""Issue #35: races not covered by the other PostgreSQL suites.

Already covered elsewhere: last-seat approvals, approval vs resize/cancel, withdrawal vs approval,
duplicate interest, lock-waiter at screening cutoff, rollback after an injected failure, same-account
phone verification, recovery-set generate/acknowledge, nonce budgets.

Added here: the same phone claimed by two accounts, the same recovery code used twice, the same Google
account linked to two accounts, approve vs decline of one request, and new interest vs cancellation.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
import threading
import uuid

import pytest

from day_backend.adapters.postgres.auth_repository import PgAuthUnitOfWork
from day_backend.adapters.postgres.migrations import apply_migrations
from day_backend.application.auth_services import AuthOutcome, AuthReason, AuthService
from day_backend.application.models import MutationOutcome
from integration_tests.b01.test_auth_postgres import PG_TEST_POLICY, _PgTestGoogle, _PgTestSms
from integration_tests.b01.test_meetup_concurrency import (
    _new_service,
    _read_fresh_plan_and_requests,
    _seed_plan,
)

ADULT_DOB = date.today() - timedelta(days=365 * 25)


@pytest.fixture
def migrated(postgres_server):
    with postgres_server.connect() as conn:
        apply_migrations(conn)
    return postgres_server


def _auth(server) -> tuple[AuthService, _PgTestSms]:
    sms = _PgTestSms()
    svc = AuthService(
        PgAuthUnitOfWork(server.connect),
        secret_pepper=b"pg-issue35-test-pepper-32-bytes!",
        policy=PG_TEST_POLICY,
        sms_provider=sms,
        google_verifier=_PgTestGoogle(),
    )
    return svc, sms


def _start(svc: AuthService, name: str):
    res = svc.start_onboarding(display_name=name, declared_dob=ADULT_DOB, adult_declaration_accepted=True)
    assert res.outcome is AuthOutcome.APPLIED
    return res


def _verify_phone(svc: AuthService, sms: _PgTestSms, account_id: str, phone: str) -> None:
    assert svc.request_onboarding_phone_otp(
        account_id=account_id, session_scope="onboarding", phone_e164=phone
    ).outcome is AuthOutcome.APPLIED
    assert svc.verify_onboarding_phone_otp(
        account_id=account_id, session_scope="onboarding", phone_e164=phone, otp_code=sms.last(phone)
    ).outcome is AuthOutcome.APPLIED


def _count(server, sql: str, params=()) -> int:
    with server.connect() as conn:
        return conn.execute(sql, params).fetchone()[0]


def _race(*calls):
    barrier = threading.Barrier(len(calls))

    def run(call):
        barrier.wait(timeout=5)
        return call()

    with ThreadPoolExecutor(max_workers=len(calls)) as pool:
        futures = [pool.submit(run, c) for c in calls]
        return [f.result(timeout=15) for f in futures]


def test_same_phone_claimed_by_two_accounts_goes_to_exactly_one(migrated) -> None:
    svc, sms = _auth(migrated)
    a, b = _start(svc, "PhoneA"), _start(svc, "PhoneB")
    phone = "+919811100001"
    for acc in (a, b):
        # Both ask for a code first so both hold a valid challenge when the race starts.
        res = svc.request_onboarding_phone_otp(
            account_id=acc.account_id, session_scope="onboarding", phone_e164=phone
        )
        assert res.outcome is AuthOutcome.APPLIED
    codes = {acc.account_id: sms.last(phone) for acc in (a, b)}
    results = _race(
        *[
            (lambda acc=acc: svc.verify_onboarding_phone_otp(
                account_id=acc.account_id, session_scope="onboarding", phone_e164=phone, otp_code=codes[acc.account_id]
            ))
            for acc in (a, b)
        ]
    )
    applied = [r for r in results if r.outcome is AuthOutcome.APPLIED]
    assert len(applied) <= 1
    holders = _count(migrated, "SELECT count(*) FROM accounts WHERE phone_hash IS NOT NULL AND account_id IN (%s::uuid, %s::uuid)", (a.account_id, b.account_id))
    assert holders == len(applied) == 1
    # The loser never gets a half-set phone: hash and verified time are set together or not at all.
    assert _count(
        migrated,
        "SELECT count(*) FROM accounts WHERE account_id IN (%s::uuid, %s::uuid) "
        "AND (phone_hash IS NULL) <> (phone_verified_at IS NULL)",
        (a.account_id, b.account_id),
    ) == 0


def test_same_recovery_code_used_twice_at_once_works_once(migrated) -> None:
    svc, sms = _auth(migrated)
    acc = _start(svc, "Recover")
    phone = "+919811100002"
    _verify_phone(svc, sms, acc.account_id, phone)
    gen = svc.generate_recovery_codes(account_id=acc.account_id, session_scope="onboarding")
    assert gen.outcome is AuthOutcome.APPLIED and gen.recovery_codes
    assert svc.acknowledge_recovery_codes(
        account_id=acc.account_id, session_id=acc.session_id, session_scope="onboarding", set_id=gen.set_id
    ).outcome is AuthOutcome.APPLIED
    code = gen.recovery_codes[0]
    before = _count(migrated, "SELECT count(*) FROM sessions WHERE account_id = %s::uuid AND session_scope = 'recovery_restricted'", (acc.account_id,))

    results = _race(
        lambda: svc.start_recovery(method="recovery_codes", phone_e164=phone, recovery_code=code),
        lambda: svc.start_recovery(method="recovery_codes", phone_e164=phone, recovery_code=code),
        lambda: svc.start_recovery(method="recovery_codes", phone_e164=phone, recovery_code=code),
    )
    assert [r.outcome for r in results].count(AuthOutcome.APPLIED) == 1
    assert _count(
        migrated,
        "SELECT count(*) FROM recovery_codes c JOIN recovery_code_sets s ON s.set_id = c.set_id "
        "WHERE s.account_id = %s::uuid AND c.used_at IS NOT NULL",
        (acc.account_id,),
    ) == 1
    after = _count(migrated, "SELECT count(*) FROM sessions WHERE account_id = %s::uuid AND session_scope = 'recovery_restricted'", (acc.account_id,))
    assert after - before == 1


def test_same_google_account_linked_to_two_accounts_goes_to_exactly_one(migrated) -> None:
    svc, sms = _auth(migrated)
    a, b = _start(svc, "GoogleA"), _start(svc, "GoogleB")
    _verify_phone(svc, sms, a.account_id, "+919811100003")
    _verify_phone(svc, sms, b.account_id, "+919811100004")
    sub = "pg-google:issue35-shared-sub"
    prepared = []
    for acc in (a, b):
        nonce = svc.issue_auth_nonce(purpose="link_google", account_id=acc.account_id).nonce
        prepared.append((acc, nonce))
    results = _race(
        *[
            (lambda acc=acc, nonce=nonce: svc.link_google_backup(
                account_id=acc.account_id,
                session_id=acc.session_id,
                session_scope="onboarding",
                id_token=f"{sub}:{nonce}",
                nonce=nonce,
            ))
            for acc, nonce in prepared
        ]
    )
    assert [r.outcome for r in results].count(AuthOutcome.APPLIED) == 1
    loser = next(r for r in results if r.outcome is not AuthOutcome.APPLIED)
    assert loser.reason is AuthReason.GOOGLE_SUB_COLLISION
    assert _count(migrated, "SELECT count(*) FROM google_links WHERE google_sub = 'issue35-shared-sub'") == 1
    # Exactly one of the two accounts finished onboarding; the other has no backup method at all.
    assert _count(
        migrated,
        "SELECT count(*) FROM accounts WHERE account_id IN (%s::uuid, %s::uuid) AND onboarding_complete",
        (a.account_id, b.account_id),
    ) == 1
    assert _count(
        migrated,
        "SELECT count(*) FROM backup_methods WHERE account_id IN (%s::uuid, %s::uuid)",
        (a.account_id, b.account_id),
    ) == 1


def test_approve_vs_decline_of_one_request_has_one_winner(migrated) -> None:
    plan = _seed_plan(migrated, capacity=1)
    request_id = _new_service(migrated).create_interest(plan_id=plan, actor_id="guest-x").request.request_id

    approve, decline = _race(
        lambda: _new_service(migrated).approve_request(plan_id=plan, request_id=request_id, actor_id="host-1"),
        lambda: _new_service(migrated).decline_request(plan_id=plan, request_id=request_id, actor_id="host-1"),
    )
    outcomes = [approve.outcome, decline.outcome]
    assert outcomes.count(MutationOutcome.APPLIED) == 1
    assert outcomes.count(MutationOutcome.REJECTED) == 1
    plan_row, occupancy, by_id, _ = _read_fresh_plan_and_requests(migrated, plan)
    status = by_id[request_id][2]
    if approve.outcome is MutationOutcome.APPLIED:
        assert (status, occupancy) == ("approved", 1)
    else:
        assert (status, occupancy) == ("declined", 0)
    # One create + one decision, never two: the plan version moved exactly twice from 1.
    assert plan_row[3] == 3


def test_new_interest_vs_cancellation_never_leaves_a_request_on_a_cancelled_plan(migrated) -> None:
    plan = _seed_plan(migrated, capacity=2)
    interest, cancel = _race(
        lambda: _new_service(migrated).create_interest(plan_id=plan, actor_id="guest-y"),
        lambda: _new_service(migrated).cancel_plan(plan_id=plan, actor_id="host-1", expected_version=1),
    )
    plan_row, _, by_id, rows = _read_fresh_plan_and_requests(migrated, plan)
    status = plan_row[1]
    if cancel.outcome is MutationOutcome.APPLIED:
        # Cancelled first: the late interest must have been refused and stored nothing.
        assert status == "cancelled"
        assert interest.outcome is MutationOutcome.REJECTED
        assert rows == []
    else:
        # Interest won first: the plan version moved, so the cancel with the old version is stale.
        assert interest.outcome is MutationOutcome.APPLIED
        assert status == "active"
        assert len(rows) == 1


def test_database_itself_refuses_two_concurrent_claims_on_one_phone_hash(migrated) -> None:
    """The service also guards this, so check the unique index on its own with raw concurrent inserts."""
    import psycopg

    phone_hash = "p" * 64
    ids = [str(uuid.uuid4()) for _ in range(2)]
    start = threading.Barrier(2)

    def claim(account_id: str) -> str:
        with migrated.connect() as conn:
            with conn.transaction():
                conn.execute(
                    "INSERT INTO accounts (account_id, display_name, declared_dob, declaration_accepted_at) "
                    "VALUES (%s::uuid, 'Claimant', '1995-05-05', now())",
                    (account_id,),
                )
                start.wait(timeout=5)
                try:
                    conn.execute(
                        "UPDATE accounts SET phone_hash = %s, phone_verified_at = now() WHERE account_id = %s::uuid",
                        (phone_hash, account_id),
                    )
                except psycopg.errors.UniqueViolation:
                    return "refused"
            return "claimed"

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = [f.result(timeout=15) for f in [pool.submit(claim, i) for i in ids]]
    assert sorted(results) == ["claimed", "refused"]
    assert _count(migrated, "SELECT count(*) FROM accounts WHERE phone_hash = %s", (phone_hash,)) == 1
