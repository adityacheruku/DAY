"""PostgreSQL 17 integration tests for persistent auth, onboarding, recovery, and meetups."""

from __future__ import annotations

from datetime import timedelta, timezone

from fastapi.testclient import TestClient
import pytest

from day_backend.adapters.postgres.auth_repository import PgAuthUnitOfWork
from day_backend.adapters.postgres.migrations import apply_migrations
from day_backend.adapters.postgres.repository import PostgresMeetupUnitOfWork, provision_fixture_plan
from day_backend.application.auth_ports import GoogleIdentity, GoogleVerificationError
from day_backend.application.auth_services import AuthPolicyConfig, AuthService
from day_backend.application.services import MeetupParticipationService
from day_backend.transport.app import create_slice_app


PG_TEST_POLICY = AuthPolicyConfig(
    otp_length=6,
    otp_ttl_seconds=600,
    otp_max_attempts=3,
    otp_max_dispatch_per_window=3,
    otp_max_attempt_per_window=10,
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
