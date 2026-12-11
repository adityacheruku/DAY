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
from day_backend.application.auth_ports import (
    AuthStateConflictError,
    GoogleIdentity,
    GoogleVerificationError,
    OtpDeliveryReceipt,
)
from day_backend.application.auth_services import AuthOutcome, AuthPolicyConfig, AuthReason, AuthService
from day_backend.application.models import MutationOutcome
from day_backend.application.review_services import DobReviewService
from day_backend.application.services import MeetupParticipationService
from day_backend.transport.app import create_slice_app


PG_TEST_POLICY = AuthPolicyConfig(
    otp_length=6,
    otp_ttl_seconds=600,
    otp_max_attempts=3,
    otp_max_dispatch_per_window=5,
    otp_max_attempt_per_window=10,
    otp_rate_window_seconds=3600,
    session_ttl_days=90,
    nonce_ttl_seconds=300,
    otp_resend_cooldown_seconds=0,
    otp_max_sends_per_challenge=4,
    otp_max_dispatch_per_ip_window=50,
    otp_max_dispatch_per_device_window=50,
    dob_correction_cooldown_days=30,
    dob_review_note_retention_days=90,
    default_otp_channel="whatsapp",
    sms_fallback_enabled=False,
)


class _PgTestSms:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.sent: dict[str, list[str]] = {}
        self.records: list[tuple[str, str, str, int]] = []

    def send_otp(
        self,
        *,
        phone_e164: str,
        otp_code: str,
        channel: str = "whatsapp",
        challenge_id: str = "",
        send_seq: int = 1,
    ) -> OtpDeliveryReceipt:
        with self._lock:
            self.sent.setdefault(phone_e164, []).append(otp_code)
            self.records.append((phone_e164, otp_code, challenge_id, send_seq))
        return OtpDeliveryReceipt(channel=channel)

    def last(self, phone_e164: str) -> str:
        with self._lock:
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

    # 1. PR22-R1: Two concurrent phone verifications on same account serialize cleanly; at most 1 succeeds.
    acc_r1 = auth_svc.start_onboarding(
        display_name="RaceOne", declared_dob=pg_connection.execute("SELECT CURRENT_DATE - INTERVAL '25 years'").fetchone()[0].date(), adult_declaration_accepted=True
    )
    assert acc_r1.outcome is AuthOutcome.APPLIED and acc_r1.account_id is not None
    p1 = "+919877700001"
    assert auth_svc.request_onboarding_phone_otp(account_id=acc_r1.account_id, session_scope="onboarding", phone_e164=p1).outcome is AuthOutcome.APPLIED
    otp1 = sms.last(p1)

    barrier_r1 = threading.Barrier(2)

    def _verify_same():
        barrier_r1.wait(timeout=5)
        return auth_svc.verify_onboarding_phone_otp(
            account_id=acc_r1.account_id, session_scope="onboarding", phone_e164=p1, otp_code=otp1
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_verify_same)
        f2 = pool.submit(_verify_same)
        r_a, r_b = f1.result(timeout=10), f2.result(timeout=10)

    outcomes_r1 = [r_a.outcome, r_b.outcome]
    assert outcomes_r1.count(AuthOutcome.APPLIED) == 1
    assert outcomes_r1.count(AuthOutcome.REJECTED) == 1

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


def test_postgres_same_challenge_resends_lockwait_expiry_and_under18_review_races(
    pg_connection, postgres_server
) -> None:
    """Real PG 17 tests for PR22-C2 concurrent resends, PR22-C3 lock-wait expiry, and DOB/meetup races."""
    apply_migrations(pg_connection)
    sms = _PgTestSms()
    pepper = b"pg-blocker-race-pepper-32bytes!!"
    policy = AuthPolicyConfig(
        otp_length=6,
        otp_ttl_seconds=60,
        otp_max_attempts=3,
        otp_max_dispatch_per_window=6,
        otp_max_attempt_per_window=10,
        otp_rate_window_seconds=3600,
        session_ttl_days=90,
        nonce_ttl_seconds=300,
        otp_resend_cooldown_seconds=0,
        otp_max_sends_per_challenge=5,
        otp_max_dispatch_per_ip_window=50,
        otp_max_dispatch_per_device_window=50,
        dob_correction_cooldown_days=30,
        dob_review_note_retention_days=90,
        default_otp_channel="whatsapp",
        sms_fallback_enabled=False,
    )
    uow = PgAuthUnitOfWork(postgres_server.connect)
    auth_svc = AuthService(
        uow,
        secret_pepper=pepper,
        policy=policy,
        otp_provider=sms,
        google_verifier=_PgTestGoogle(),
    )
    review_svc = DobReviewService(uow, secret_pepper=pepper, policy=policy)
    meetup_svc = MeetupParticipationService(PostgresMeetupUnitOfWork(postgres_server.connect))

    # Create verified adult user via onboarding + recovery codes
    onboard = auth_svc.start_onboarding(
        display_name="Aria",
        declared_dob=pg_connection.execute("SELECT CURRENT_DATE - INTERVAL '18 years'").fetchone()[0].date(),
        adult_declaration_accepted=True,
    )
    assert onboard.account_id and onboard.session_id
    phone = "+919899900011"
    assert auth_svc.request_onboarding_phone_otp(account_id=onboard.account_id, session_scope="onboarding", phone_e164=phone).outcome is AuthOutcome.APPLIED
    assert auth_svc.verify_onboarding_phone_otp(account_id=onboard.account_id, session_scope="onboarding", phone_e164=phone, otp_code=sms.last(phone)).outcome is AuthOutcome.APPLIED
    gen = auth_svc.generate_recovery_codes(account_id=onboard.account_id, session_scope="onboarding")
    assert gen.set_id
    assert auth_svc.acknowledge_recovery_codes(account_id=onboard.account_id, session_scope="onboarding", session_id=onboard.session_id, set_id=gen.set_id).outcome is AuthOutcome.APPLIED

    # 1. PR22-C2: Concurrent signin OTP resends collapse into ONE challenge and send the EXACT SAME code!
    sms.records.clear()
    b_send = threading.Barrier(2)

    def _concurrent_send():
        b_send.wait(timeout=5)
        return auth_svc.request_signin_otp(phone_e164=phone)

    with ThreadPoolExecutor(max_workers=2) as pool:
        s_a, s_b = pool.submit(_concurrent_send), pool.submit(_concurrent_send)
        res_1, res_2 = s_a.result(timeout=10), s_b.result(timeout=10)
    assert res_1.outcome is AuthOutcome.APPLIED and res_2.outcome is AuthOutcome.APPLIED
    assert res_1.challenge_id == res_2.challenge_id
    codes_sent = [r[1] for r in sms.records if r[0] == phone]
    assert len(codes_sent) == 2 and codes_sent[0] == codes_sent[1]
    with postgres_server.connect() as chk:
        active_ch = chk.execute(
            "SELECT resend_count FROM otp_challenges WHERE challenge_id = %s::uuid",
            (res_1.challenge_id,),
        ).fetchone()
        dispatch_rows = chk.execute(
            "SELECT send_seq, status FROM otp_dispatches WHERE challenge_id = %s::uuid ORDER BY send_seq",
            (res_1.challenge_id,),
        ).fetchall()
    assert active_ch == (2,)
    assert dispatch_rows == [(1, "sent"), (2, "sent")]

    # 2. PR22-C3: OTP expires DURING lock wait -> verification rejected cleanly & used_at stays NULL!
    signin_ok = auth_svc.verify_signin_otp(phone_e164=phone, otp_code=codes_sent[0])
    assert signin_ok.outcome is AuthOutcome.APPLIED

    # Issue a new onboarding challenge with short DB expires_at, hold FOR UPDATE until past expiry
    acc_exp = auth_svc.start_onboarding(
        display_name="LockWait",
        declared_dob=pg_connection.execute("SELECT CURRENT_DATE - INTERVAL '22 years'").fetchone()[0].date(),
        adult_declaration_accepted=True,
    )
    assert acc_exp.account_id
    phone_exp = "+919899900012"
    r_exp = auth_svc.request_onboarding_phone_otp(
        account_id=acc_exp.account_id, session_scope="onboarding", phone_e164=phone_exp
    )
    assert r_exp.challenge_id
    exp_code = sms.last(phone_exp)
    with postgres_server.connect() as upd:
        with upd.transaction():
            upd.execute(
                "UPDATE otp_challenges SET expires_at = clock_timestamp() + INTERVAL '500 milliseconds' WHERE challenge_id = %s::uuid",
                (r_exp.challenge_id,),
            )

    lock_ready = threading.Event()
    lock_release = threading.Event()

    def _hold_challenge():
        with postgres_server.connect() as lc:
            with lc.transaction():
                lc.execute(
                    "SELECT challenge_id FROM otp_challenges WHERE challenge_id = %s::uuid FOR UPDATE",
                    (r_exp.challenge_id,),
                ).fetchone()
                lock_ready.set()
                lock_release.wait(timeout=5)

    with ThreadPoolExecutor(max_workers=2) as pool:
        fh = pool.submit(_hold_challenge)
        assert lock_ready.wait(timeout=5)
        fv = pool.submit(
            auth_svc.verify_onboarding_phone_otp,
            account_id=acc_exp.account_id,
            session_scope="onboarding",
            phone_e164=phone_exp,
            otp_code=exp_code,
        )
        time.sleep(0.9)
        lock_release.set()
        fh.result(timeout=5)
        exp_verify = fv.result(timeout=10)
    assert exp_verify.outcome is AuthOutcome.REJECTED
    assert exp_verify.reason is AuthReason.OTP_EXPIRED

    # 3. 30-day DOB correction race & under-18 decision vs create_interest race
    b_dob = threading.Barrier(2)
    under18_dob = pg_connection.execute("SELECT CURRENT_DATE - INTERVAL '16 years'").fetchone()[0].date()

    def _submit_corr():
        b_dob.wait(timeout=5)
        return auth_svc.submit_dob_correction_request(
            account_id=onboard.account_id,
            session_scope="full",
            requested_dob=under18_dob,
            reason="Underage correction",
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        d1, d2 = pool.submit(_submit_corr), pool.submit(_submit_corr)
        dr1, dr2 = d1.result(timeout=10), d2.result(timeout=10)
    applied_dob = [r for r in (dr1, dr2) if r.outcome is AuthOutcome.APPLIED]
    rejected_dob = [r for r in (dr1, dr2) if r.outcome is AuthOutcome.REJECTED]
    assert len(applied_dob) == 1 and len(rejected_dob) == 1
    assert rejected_dob[0].reason is AuthReason.DOB_CORRECTION_RATE_LIMITED
    corr_req_id = applied_dob[0].request_id
    assert corr_req_id

    rev = review_svc.provision_reviewer_session(reviewer_label="PG Reviewer")
    now = pg_connection.execute("SELECT clock_timestamp()").fetchone()[0].astimezone(timezone.utc)
    race_u18_plan = f"pg-u18-{uuid.uuid4()}"
    provision_fixture_plan(
        pg_connection,
        plan_id=race_u18_plan,
        organizer_id="org-mira-1",
        movie_id="movie-1",
        theatre_id="theatre-1",
        theatre_timezone="Asia/Kolkata",
        starts_at=now + timedelta(days=5),
        capacity=2,
    )
    b_u18 = threading.Barrier(2)

    def _approve_u18():
        b_u18.wait(timeout=5)
        return review_svc.decide_request(
            reviewer_id=rev.reviewer_id, request_id=corr_req_id, decision="approve"
        )

    def _join_race():
        b_u18.wait(timeout=5)
        return meetup_svc.create_interest(
            plan_id=race_u18_plan, actor_id=onboard.account_id, require_active_account=True
        )

    with ThreadPoolExecutor(max_workers=2) as pool:
        fa, fj = pool.submit(_approve_u18), pool.submit(_join_race)
        dec_res, join_res = fa.result(timeout=10), fj.result(timeout=10)
    assert dec_res.outcome is AuthOutcome.APPLIED
    assert dec_res.detail is not None and dec_res.detail.account_age_restricted is True
    with postgres_server.connect() as chk_u18:
        open_count = chk_u18.execute(
            "SELECT COUNT(*) FROM join_requests WHERE requester_id = %s AND status IN ('pending', 'approved')",
            (onboard.account_id,),
        ).fetchone()[0]
        audit_count = chk_u18.execute(
            "SELECT COUNT(*) FROM dob_review_audit_events WHERE request_id = %s::uuid AND action = 'approved'",
            (corr_req_id,),
        ).fetchone()[0]
    assert open_count == 0
    assert audit_count == 1


def test_postgres_nonce_budget_concurrency_rejection_persistence_and_bounded_cleanup(
    pg_connection, postgres_server
) -> None:
    """Issue #25: real concurrent budgets, counter survives 429, bounded purge, OTP counters untouched."""
    from dataclasses import replace

    apply_migrations(pg_connection)
    pepper = b"pg-nonce-limit-pepper-32-bytes!!"
    ip_limit, acct_limit, batch = 5, 4, 10
    policy = replace(
        PG_TEST_POLICY,
        nonce_max_per_ip_window=ip_limit,
        nonce_max_per_account_window=acct_limit,
        nonce_rate_window_seconds=3600,
        nonce_purge_batch=batch,
        nonce_purge_grace_seconds=0,
    )
    svc = AuthService(
        PgAuthUnitOfWork(postgres_server.connect),
        secret_pepper=pepper,
        policy=policy,
        sms_provider=_PgTestSms(),
        google_verifier=_PgTestGoogle(),
    )

    def _run_parallel(n: int, fn) -> list:
        barrier = threading.Barrier(n)

        def _go(i: int):
            barrier.wait(timeout=10)
            return fn(i)

        with ThreadPoolExecutor(max_workers=n) as pool:
            return [f.result(timeout=30) for f in [pool.submit(_go, i) for i in range(n)]]

    # 1. Unauthenticated recovery_start, one IP, 20 simultaneous calls: exactly `ip_limit` succeed,
    #    and every rejected call still bumped the counter (the 429 did not roll it back).
    res = _run_parallel(20, lambda _i: svc.issue_auth_nonce(purpose="recovery_start", client_ip="198.51.100.7"))
    applied = [r for r in res if r.outcome is AuthOutcome.APPLIED]
    rejected = [r for r in res if r.outcome is AuthOutcome.REJECTED]
    assert len(applied) == ip_limit
    assert len(rejected) == 20 - ip_limit and all(r.reason is AuthReason.RATE_LIMITED for r in rejected)
    with postgres_server.connect() as chk:
        stored = chk.execute("SELECT COUNT(*) FROM auth_nonces WHERE purpose = 'recovery_start'").fetchone()[0]
        counters = chk.execute(
            "SELECT dispatch_count FROM otp_abuse_limits WHERE scope_kind = 'nonce_ip'"
        ).fetchall()
    assert stored == ip_limit
    assert counters == [(20,)]

    # 2. Unknown IP shares one bucket under concurrency.
    res = _run_parallel(8, lambda _i: svc.issue_auth_nonce(purpose="recovery_start", client_ip=None))
    assert sum(r.outcome is AuthOutcome.APPLIED for r in res) == ip_limit

    # 3. Authenticated purposes: per-account budget shared across both purposes.
    acc = svc.start_onboarding(
        display_name="NonceAcct",
        declared_dob=pg_connection.execute("SELECT CURRENT_DATE - INTERVAL '25 years'").fetchone()[0].date(),
        adult_declaration_accepted=True,
    )
    assert acc.account_id is not None
    purposes = ["link_google", "new_device_backup"]
    res = _run_parallel(
        10,
        lambda i: svc.issue_auth_nonce(purpose=purposes[i % 2], account_id=acc.account_id, client_ip="203.0.113.9"),
    )
    assert sum(r.outcome is AuthOutcome.APPLIED for r in res) == acct_limit
    assert all(r.reason is AuthReason.RATE_LIMITED for r in res if r.outcome is AuthOutcome.REJECTED)

    # 4. Bounded cleanup: 25 expired rows (mixed used/unused) drain at most `batch` per successful call.
    with postgres_server.connect() as seed:
        with seed.transaction():
            seed.execute(
                "INSERT INTO auth_nonces (nonce, purpose, expires_at, used_at) "
                "SELECT 'expired-' || lpad(g::text, 12, '0'), 'recovery_start', "
                "clock_timestamp() - interval '1 day', CASE WHEN g % 2 = 0 THEN clock_timestamp() END "
                "FROM generate_series(1, 25) g"
            )

    def _expired() -> int:
        with postgres_server.connect() as c:
            return c.execute("SELECT COUNT(*) FROM auth_nonces WHERE nonce LIKE 'expired-%'").fetchone()[0]

    remaining = []
    for n in range(3):
        assert svc.issue_auth_nonce(purpose="recovery_start", client_ip=f"192.0.2.{n + 1}").outcome is AuthOutcome.APPLIED
        remaining.append(_expired())
    assert remaining == [15, 5, 0]

    # 5. Concurrent purge + issue on distinct IPs: no errors, no lost live rows, backlog drains.
    with postgres_server.connect() as seed:
        with seed.transaction():
            seed.execute(
                "INSERT INTO auth_nonces (nonce, purpose, expires_at) "
                "SELECT 'expired-b-' || lpad(g::text, 10, '0'), 'recovery_start', clock_timestamp() - interval '1 day' "
                "FROM generate_series(1, 30) g"
            )
    res = _run_parallel(10, lambda i: svc.issue_auth_nonce(purpose="recovery_start", client_ip=f"192.0.2.{50 + i}"))
    assert all(r.outcome is AuthOutcome.APPLIED for r in res)
    live_nonces = {r.nonce for r in res}
    with postgres_server.connect() as chk:
        present = {row[0] for row in chk.execute("SELECT nonce FROM auth_nonces").fetchall()}
    assert live_nonces <= present
    for n in range(5):  # a few more calls finish whatever SKIP LOCKED left behind
        svc.issue_auth_nonce(purpose="recovery_start", client_ip=f"192.0.2.{100 + n}")
    assert _expired() == 0

    # 6. Old nonce counters are purged; OTP counters and current/previous windows are not.
    with postgres_server.connect() as seed:
        with seed.transaction():
            seed.execute(
                "INSERT INTO otp_abuse_limits (scope_kind, scope_key_hash, window_start, dispatch_count) VALUES "
                "('nonce_ip', repeat('a', 64), now() - interval '10 days', 1), "
                "('nonce_acct', repeat('b', 64), now() - interval '10 days', 1), "
                "('ip', repeat('c', 64), now() - interval '10 days', 1)"
            )
    svc.issue_auth_nonce(purpose="recovery_start", client_ip="192.0.2.200")
    with postgres_server.connect() as chk:
        kinds = {
            row[0]
            for row in chk.execute(
                "SELECT scope_kind FROM otp_abuse_limits WHERE window_start < now() - interval '5 days'"
            ).fetchall()
        }
    assert kinds == {"ip"}
