"""PostgreSQL 17 integration tests for persistent auth, onboarding, recovery, and meetups."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta, timezone
import threading
import time
import uuid

from fastapi.testclient import TestClient
import pytest

from day_backend.adapters.postgres.auth_repository import PgAuthUnitOfWork
from day_backend.adapters.postgres.migrations import apply_migrations
from day_backend.adapters.postgres.repository import PostgresMeetupUnitOfWork, provision_fixture_plan
from day_backend.application.auth_ports import AuthStateConflictError, GoogleIdentity, GoogleVerificationError
from day_backend.application.auth_services import AuthOutcome, AuthPolicyConfig, AuthReason, AuthService
from day_backend.application.models import MutationOutcome
from day_backend.application.services import MeetupParticipationService
from day_backend.transport.app import create_slice_app


PG_TEST_POLICY = AuthPolicyConfig(
    otp_length=6,
    otp_ttl_seconds=600,
    otp_max_attempts=3,
    otp_max_dispatch_per_window=3,
    otp_max_attempt_per_window=10,
    otp_rate_window_seconds=3600,
    session_ttl_days=90,
    nonce_ttl_seconds=300,
)


class _PgTestSms:
    def __init__(self) -> None:
        self.sent: dict[str, list[str]] = {}

    def send_otp(self, *, phone_e164: str, otp_code: str) -> None:
        self.sent.setdefault(phone_e164, []).append(otp_code)

    def last(self, phone_e164: str) -> str:
        return self.sent[phone_e164][-1]


class _PgTestGoogle:
    def verify(self, id_token: str, *, expected_nonce: str) -> GoogleIdentity:
        parts = id_token.split(":", 2)
        if len(parts) != 3 or parts[0] != "pg-google" or parts[2] != expected_nonce:
            raise GoogleVerificationError("Invalid token")
        return GoogleIdentity(sub=parts[1], nonce=parts[2])


def test_postgres_auth_onboarding_signin_recovery_and_meetup_flow(pg_connection, postgres_server) -> None:
    apply_migrations(pg_connection)
    with pg_connection.transaction():
        now = pg_connection.execute("SELECT clock_timestamp()").fetchone()[0].astimezone(timezone.utc)
    provision_fixture_plan(
        pg_connection,
        plan_id="pg-auth-plan-1",
        organizer_id="org-mira-1",
        movie_id="movie-glass-comet",
        theatre_id="theatre-lantern-hall",
        theatre_timezone="Asia/Kolkata",
        starts_at=now + timedelta(days=5),
        capacity=3,
    )

    sms = _PgTestSms()
    pepper = b"pg-integration-test-pepper-32bytes"
    auth_svc = AuthService(
        PgAuthUnitOfWork(postgres_server.connect),
        secret_pepper=pepper,
        policy=PG_TEST_POLICY,
        sms_provider=sms,
        google_verifier=_PgTestGoogle(),
    )
    meetup_svc = MeetupParticipationService(PostgresMeetupUnitOfWork(postgres_server.connect))
    app = create_slice_app(service=meetup_svc, auth_service=auth_svc, include_auth_routes=True)

    with TestClient(app) as client:
        # 1. Onboarding start -> phone OTP -> recovery codes -> acknowledge -> Discover + interest
        s1 = client.post(
            "/auth/v1/onboarding/start",
            json={"display_name": "Ananya", "declared_dob": "1996-08-12", "adult_declaration_accepted": True},
        )
        assert s1.status_code == 201
        tok = s1.json()["session_token"]
        h = {"Authorization": f"Bearer {tok}"}

        assert client.get("/slice/v1/meetups", headers=h).status_code == 403
        assert client.post("/auth/v1/onboarding/phone/request-otp", json={"phone_e164": "+919833300001"}, headers=h).status_code == 200
        assert client.post("/auth/v1/onboarding/phone/verify-otp", json={"phone_e164": "+919833300001", "otp_code": sms.last("+919833300001")}, headers=h).status_code == 200

        gen1 = client.post("/auth/v1/onboarding/backup/recovery-codes/generate", headers=h).json()
        codes = gen1["recovery_codes"]
        assert client.get("/slice/v1/meetups", headers=h).status_code == 403
        assert (
            client.post(
                "/auth/v1/onboarding/backup/recovery-codes/acknowledge",
                json={"set_id": gen1["set_id"]},
                headers=h,
            ).status_code
            == 200
        )

        # Meetups unlocked & request persisted in Postgres
        assert client.post("/slice/v1/meetups/pg-auth-plan-1/interest", headers=h).status_code == 201

        # 2. New-device sign-in: SMS alone stays blocked; backup code promotes session
        assert client.post("/auth/v1/signin/request-otp", json={"phone_e164": "+919833300001"}).status_code == 200
        si = client.post("/auth/v1/signin/verify-otp", json={"phone_e164": "+919833300001", "otp_code": sms.last("+919833300001")})
        assert si.status_code == 200
        assert si.json()["backup_verification_required"] is True
        h_new = {"Authorization": f"Bearer {si.json()['session_token']}"}
        assert client.get("/slice/v1/meetups", headers=h_new).status_code == 403
        assert client.post("/auth/v1/signin/new-device/verify-backup", json={"recovery_code": codes[0]}, headers=h_new).status_code == 200
        assert client.get("/slice/v1/meetups", headers=h_new).status_code == 200

        # 3. Recovery restricted session cannot access meetups, replaces phone cleanly
        rec = client.post(
            "/auth/v1/recovery/start",
            json={"method": "recovery_codes", "phone_e164": "+919833300001", "recovery_code": codes[1]},
        )
        assert rec.status_code == 200
        h_rec = {"Authorization": f"Bearer {rec.json()['session_token']}"}
        assert client.get("/slice/v1/meetups", headers=h_rec).status_code == 403
        assert client.post("/auth/v1/recovery/phone-replace/request-otp", json={"new_phone_e164": "+919833300099"}, headers=h_rec).status_code == 200
        rep = client.post("/auth/v1/recovery/phone-replace", json={"new_phone_e164": "+919833300099", "otp_code": sms.last("+919833300099")}, headers=h_rec)
        assert rep.status_code == 200

        # Prior sessions revoked when phone replaced; new session accesses persisted request
        assert client.get("/slice/v1/meetups", headers=h).status_code == 401
        assert client.get("/slice/v1/meetups", headers=h_new).status_code == 401
        h_final = {"Authorization": f"Bearer {rep.json()['session_token']}"}
        disc = client.get("/slice/v1/meetups", headers=h_final)
        assert disc.status_code == 200
        assert disc.json()["meetups"][0]["my_request"]["status"] == "pending"


def test_postgres_r1_r4_r5_regressions(pg_connection, postgres_server) -> None:
    apply_migrations(pg_connection)
    with pg_connection.transaction():
        now = pg_connection.execute("SELECT clock_timestamp()").fetchone()[0].astimezone(timezone.utc)
    provision_fixture_plan(
        pg_connection,
        plan_id="pg-cap1-plan",
        organizer_id="org-mira-pg",
        movie_id="movie-glass-comet",
        theatre_id="theatre-lantern-hall",
        theatre_timezone="Asia/Kolkata",
        starts_at=now + timedelta(days=6),
        capacity=1,
    )

    sms = _PgTestSms()
    auth_svc = AuthService(
        PgAuthUnitOfWork(postgres_server.connect),
        secret_pepper=b"pg-integration-test-pepper-32bytes",
        policy=PG_TEST_POLICY,
        sms_provider=sms,
        google_verifier=_PgTestGoogle(),
    )
    meetup_svc = MeetupParticipationService(PostgresMeetupUnitOfWork(postgres_server.connect))
    app = create_slice_app(service=meetup_svc, auth_service=auth_svc, include_auth_routes=True)

    with TestClient(app) as client:
        # PR22-R1: multiple onboarding sessions; completing one revokes retained session
        s1 = client.post(
            "/auth/v1/onboarding/start",
            json={"display_name": "Tara", "declared_dob": "1995-07-20", "adult_declaration_accepted": True},
        )
        assert s1.status_code == 201
        h1 = {"Authorization": f"Bearer {s1.json()['session_token']}"}
        phone1 = "+919866600001"
        assert client.post("/auth/v1/onboarding/phone/request-otp", json={"phone_e164": phone1}, headers=h1).status_code == 200
        assert client.post("/auth/v1/onboarding/phone/verify-otp", json={"phone_e164": phone1, "otp_code": sms.last(phone1)}, headers=h1).status_code == 200
        assert client.post("/auth/v1/onboarding/phone/request-otp", json={"phone_e164": "+919866600099"}, headers=h1).status_code == 409

        assert client.post("/auth/v1/signin/request-otp", json={"phone_e164": phone1}).status_code == 200
        retained = client.post("/auth/v1/signin/verify-otp", json={"phone_e164": phone1, "otp_code": sms.last(phone1)})
        assert retained.status_code == 200
        assert retained.json()["next_step"] == "backup_setup"
        h_retained = {"Authorization": f"Bearer {retained.json()['session_token']}"}
        assert client.get("/auth/v1/account/status", headers=h_retained).json()["session_scope"] == "onboarding"
        # Prior onboarding session (h1) was immediately revoked on issuing new onboarding session
        assert client.get("/auth/v1/account/status", headers=h1).status_code == 401

        gen1 = client.post("/auth/v1/onboarding/backup/recovery-codes/generate", headers=h_retained).json()
        assert client.post("/auth/v1/onboarding/backup/recovery-codes/acknowledge", json={"set_id": gen1["set_id"]}, headers=h_retained).status_code == 200
        assert client.get("/auth/v1/account/status", headers=h1).status_code == 401

        # PR22-R5: unacknowledged regeneration preserves gen1 active set until gen2 set_id acknowledged
        gen2 = client.post("/auth/v1/onboarding/backup/recovery-codes/generate", headers=h_retained).json()
        assert client.post("/auth/v1/signin/request-otp", json={"phone_e164": phone1}).status_code == 200
        si_a = client.post("/auth/v1/signin/verify-otp", json={"phone_e164": phone1, "otp_code": sms.last(phone1)})
        ha = {"Authorization": f"Bearer {si_a.json()['session_token']}"}
        assert client.post("/auth/v1/signin/new-device/verify-backup", json={"recovery_code": gen1["recovery_codes"][0]}, headers=ha).status_code == 200

        assert client.post("/auth/v1/onboarding/backup/recovery-codes/acknowledge", json={"set_id": gen2["set_id"]}, headers=h_retained).status_code == 200
        # After acknowledging gen2, gen1 is superseded and gen2 is active (verified via recovery/start)
        assert (
            client.post(
                "/auth/v1/recovery/start",
                json={"method": "recovery_codes", "phone_e164": phone1, "recovery_code": gen1["recovery_codes"][1]},
            ).status_code
            == 401
        )
        assert (
            client.post(
                "/auth/v1/recovery/start",
                json={"method": "recovery_codes", "phone_e164": phone1, "recovery_code": gen2["recovery_codes"][0]},
            ).status_code
            == 200
        )

        # PR22-R4: account deletion withdraws approved request, frees capacity, cancels hosted upcoming plans
        req = client.post("/slice/v1/meetups/pg-cap1-plan/interest", headers=h_retained).json()["request"]
        req_id = req["request_id"]
        with pg_connection.transaction():
            pg_connection.execute(
                "UPDATE join_requests SET status = 'approved', decided_at = clock_timestamp(), updated_at = clock_timestamp() WHERE id = %s",
                (req_id,),
            )
            pg_connection.execute("UPDATE plans SET version = version + 1 WHERE id = 'pg-cap1-plan'")
            v_before = pg_connection.execute("SELECT version FROM plans WHERE id = 'pg-cap1-plan'").fetchone()[0]

        host_id = client.get("/auth/v1/account/status", headers=h_retained).json()["account_id"]
        provision_fixture_plan(
            pg_connection,
            plan_id="pg-hosted-plan",
            organizer_id=host_id,
            movie_id="movie-hosted",
            theatre_id="theatre-hosted",
            theatre_timezone="Asia/Kolkata",
            starts_at=now + timedelta(days=4),
            capacity=2,
        )

        assert client.post("/auth/v1/account/delete", headers=h_retained).status_code == 200
        with pg_connection.transaction():
            r_status = pg_connection.execute("SELECT status FROM join_requests WHERE id = %s", (req_id,)).fetchone()[0]
            v_after = pg_connection.execute("SELECT version FROM plans WHERE id = 'pg-cap1-plan'").fetchone()[0]
            hosted_status = pg_connection.execute("SELECT status FROM plans WHERE id = 'pg-hosted-plan'").fetchone()[0]
        assert r_status == "withdrawn"
        assert v_after == v_before + 1
        assert hosted_status == "cancelled"

        # Seat freed by withdrawn deletion allows a second user to be approved under capacity=1
        s2 = client.post(
            "/auth/v1/onboarding/start",
            json={"display_name": "Vikram", "declared_dob": "1994-11-11", "adult_declaration_accepted": True},
        ).json()["session_token"]
        h2 = {"Authorization": f"Bearer {s2}"}
        phone2 = "+919866600002"
        client.post("/auth/v1/onboarding/phone/request-otp", json={"phone_e164": phone2}, headers=h2)
        client.post("/auth/v1/onboarding/phone/verify-otp", json={"phone_e164": phone2, "otp_code": sms.last(phone2)}, headers=h2)
        g2 = client.post("/auth/v1/onboarding/backup/recovery-codes/generate", headers=h2).json()
        client.post("/auth/v1/onboarding/backup/recovery-codes/acknowledge", json={"set_id": g2["set_id"]}, headers=h2)
        r2 = client.post("/slice/v1/meetups/pg-cap1-plan/interest", headers=h2)
        assert r2.status_code == 201
        res_approve = meetup_svc.approve_request(
            actor_id="org-mira-pg",
            plan_id="pg-cap1-plan",
            request_id=r2.json()["request"]["request_id"],
        )
        assert res_approve.outcome.value == "applied"


def test_postgres_concurrent_r1_r4_r5_races(pg_connection, postgres_server) -> None:
    """Real multi-threaded PostgreSQL 17 race & rollback verification for PR22-R1, R4, R5."""
    apply_migrations(pg_connection)
    sms = _PgTestSms()
    pepper = b"pg-race-test-pepper-32-bytes!!!!"
    uow = PgAuthUnitOfWork(postgres_server.connect)
    auth_svc = AuthService(
        uow,
        secret_pepper=pepper,
        policy=PG_TEST_POLICY,
        sms_provider=sms,
        google_verifier=_PgTestGoogle(),
    )
    meetup_svc = MeetupParticipationService(PostgresMeetupUnitOfWork(postgres_server.connect))

    # 1. PR22-R1: Two concurrent phone verifications for different phones serialize cleanly; at most 1 succeeds.
    acc_r1 = auth_svc.start_onboarding(
        display_name="RaceOne", declared_dob=pg_connection.execute("SELECT CURRENT_DATE - INTERVAL '25 years'").fetchone()[0].date(), adult_declaration_accepted=True
    )
    assert acc_r1.outcome is AuthOutcome.APPLIED and acc_r1.account_id is not None
    p1, p2 = "+919877700001", "+919877700002"
    assert auth_svc.request_onboarding_phone_otp(account_id=acc_r1.account_id, session_scope="onboarding", phone_e164=p1).outcome is AuthOutcome.APPLIED
    assert auth_svc.request_onboarding_phone_otp(account_id=acc_r1.account_id, session_scope="onboarding", phone_e164=p2).outcome is AuthOutcome.APPLIED
    otp1, otp2 = sms.last(p1), sms.last(p2)

    barrier_r1 = threading.Barrier(2)

    def _verify(ph: str, code: str):
        barrier_r1.wait(timeout=5)
        return auth_svc.verify_onboarding_phone_otp(
            account_id=acc_r1.account_id, session_scope="onboarding", phone_e164=ph, otp_code=code
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_verify, p1, otp1)
        f2 = pool.submit(_verify, p2, otp2)
        r_a, r_b = f1.result(timeout=10), f2.result(timeout=10)

    outcomes_r1 = [r_a.outcome, r_b.outcome]
    assert outcomes_r1.count(AuthOutcome.APPLIED) == 1
    assert outcomes_r1.count(AuthOutcome.REJECTED) == 1
    rejected_r1 = r_a if r_a.outcome is AuthOutcome.REJECTED else r_b
    assert rejected_r1.reason is AuthReason.PHONE_ALREADY_VERIFIED

    # 2. PR22-R5: Concurrent generate + acknowledge never leaves account with zero active sets,
    #    and failed acknowledge_recovery_set rolls back supersession in Postgres!
    gen_init = auth_svc.generate_recovery_codes(account_id=acc_r1.account_id, session_scope="onboarding")
    assert gen_init.set_id and acc_r1.session_id
    ack_init = auth_svc.acknowledge_recovery_codes(
        account_id=acc_r1.account_id, session_id=acc_r1.session_id, session_scope="onboarding", set_id=gen_init.set_id
    )
    assert ack_init.outcome is AuthOutcome.APPLIED

    # Generate pending set2, then race generate(set3) vs acknowledge(set2)
    gen_pend = auth_svc.generate_recovery_codes(account_id=acc_r1.account_id, session_scope="full")
    assert gen_pend.set_id
    barrier_r5 = threading.Barrier(2)

    def _race_ack():
        barrier_r5.wait(timeout=5)
        return auth_svc.acknowledge_recovery_codes(
            account_id=acc_r1.account_id, session_id=acc_r1.session_id, session_scope="full", set_id=gen_pend.set_id
        )

    def _race_gen():
        barrier_r5.wait(timeout=5)
        return auth_svc.generate_recovery_codes(account_id=acc_r1.account_id, session_scope="full")

    with ThreadPoolExecutor(max_workers=2) as pool:
        f_ack = pool.submit(_race_ack)
        f_gen = pool.submit(_race_gen)
        ack_res, gen_res = f_ack.result(timeout=10), f_gen.result(timeout=10)
    assert gen_res.outcome is AuthOutcome.APPLIED
    with postgres_server.connect() as chk:
        active_sets = chk.execute(
            "SELECT set_id FROM recovery_code_sets WHERE account_id = %s::uuid AND acknowledged = true AND superseded_at IS NULL",
            (acc_r1.account_id,),
        ).fetchall()
    # Exactly ONE active acknowledged recovery set MUST exist cleanly after the race!
    assert len(active_sets) == 1
    if ack_res.outcome is AuthOutcome.REJECTED:
        assert str(active_sets[0][0]) == gen_init.set_id
    else:
        assert str(active_sets[0][0]) == gen_pend.set_id

    # Also verify SQL rollback directly if target set gets superseded before acknowledge_recovery_set runs
    gen_extra = auth_svc.generate_recovery_codes(account_id=acc_r1.account_id, session_scope="full")
    assert gen_extra.set_id
    with postgres_server.connect() as conn_sup:
        with conn_sup.transaction():
            conn_sup.execute(
                "UPDATE recovery_code_sets SET superseded_at = clock_timestamp() WHERE set_id = %s::uuid",
                (gen_extra.set_id,),
            )
    ack_sup = auth_svc.acknowledge_recovery_codes(
        account_id=acc_r1.account_id, session_id=acc_r1.session_id, session_scope="full", set_id=gen_extra.set_id
    )
    assert ack_sup.outcome is AuthOutcome.REJECTED
    with postgres_server.connect() as chk2:
        active_after_rollback = chk2.execute(
            "SELECT COUNT(*) FROM recovery_code_sets WHERE account_id = %s::uuid AND acknowledged = true AND superseded_at IS NULL",
            (acc_r1.account_id,),
        ).fetchone()[0]
    assert active_after_rollback == 1

    # 3. PR22-R4: Concurrent create_interest + delete_account leaves ZERO orphaned requests!
    now = pg_connection.execute("SELECT clock_timestamp()").fetchone()[0].astimezone(timezone.utc)
    race_plan_id = f"pg-race-{uuid.uuid4()}"
    provision_fixture_plan(
        pg_connection,
        plan_id=race_plan_id,
        organizer_id="org-race-pg",
        movie_id="movie-race",
        theatre_id="theatre-race",
        theatre_timezone="Asia/Kolkata",
        starts_at=now + timedelta(days=5),
        capacity=2,
    )
    barrier_r4 = threading.Barrier(2)

    def _create_int():
        barrier_r4.wait(timeout=5)
        return meetup_svc.create_interest(
            plan_id=race_plan_id, actor_id=acc_r1.account_id, require_active_account=True
        )

    def _delete_acc():
        barrier_r4.wait(timeout=5)
        return auth_svc.delete_account(account_id=acc_r1.account_id, session_scope="full")

    with ThreadPoolExecutor(max_workers=2) as pool:
        fi = pool.submit(_create_int)
        fd = pool.submit(_delete_acc)
        res_int, res_del = fi.result(timeout=10), fd.result(timeout=10)

    assert res_del.outcome is AuthOutcome.APPLIED
    with postgres_server.connect() as chk3:
        open_reqs = chk3.execute(
            "SELECT COUNT(*) FROM join_requests WHERE requester_id = %s AND status IN ('pending', 'approved')",
            (acc_r1.account_id,),
        ).fetchone()[0]
        acc_count = chk3.execute(
            "SELECT COUNT(*) FROM accounts WHERE account_id = %s::uuid",
            (acc_r1.account_id,),
        ).fetchone()[0]
    assert open_reqs == 0
    assert acc_count == 0

    # 4. PR22-R4 Part B: Plan starting WHILE delete_account waits on plan lock is NOT wrongly cancelled!
    acc_host = auth_svc.start_onboarding(
        display_name="HostClock",
        declared_dob=pg_connection.execute("SELECT CURRENT_DATE - INTERVAL '25 years'").fetchone()[0].date(),
        adult_declaration_accepted=True,
    )
    assert acc_host.account_id
    soon_plan_id = f"pg-soon-{uuid.uuid4()}"
    with postgres_server.connect() as seed_conn:
        with seed_conn.transaction():
            db_now = seed_conn.execute("SELECT clock_timestamp()").fetchone()[0].astimezone(timezone.utc)
        provision_fixture_plan(
            seed_conn,
            plan_id=soon_plan_id,
            organizer_id=acc_host.account_id,
            movie_id="movie-soon",
            theatre_id="theatre-soon",
            theatre_timezone="Asia/Kolkata",
            starts_at=db_now + timedelta(milliseconds=900),
            capacity=3,
        )

    lock_acquired = threading.Event()
    release_lock = threading.Event()

    def _hold_plan_lock():
        with postgres_server.connect() as lock_conn:
            with lock_conn.transaction():
                lock_conn.execute("SELECT id FROM plans WHERE id = %s FOR UPDATE", (soon_plan_id,)).fetchone()
                lock_acquired.set()
                release_lock.wait(timeout=5)

    with ThreadPoolExecutor(max_workers=2) as pool:
        f_holder = pool.submit(_hold_plan_lock)
        assert lock_acquired.wait(timeout=5)
        f_del_host = pool.submit(auth_svc.delete_account, account_id=acc_host.account_id, session_scope="full")
        time.sleep(1.3)  # Wait past starts_at while delete_account is blocked waiting for plan lock!
        release_lock.set()
        f_holder.result(timeout=5)
        del_host_res = f_del_host.result(timeout=10)

    assert del_host_res.outcome is AuthOutcome.APPLIED
    with postgres_server.connect() as chk4:
        soon_status = chk4.execute("SELECT status FROM plans WHERE id = %s", (soon_plan_id,)).fetchone()[0]
    assert soon_status == "active"
