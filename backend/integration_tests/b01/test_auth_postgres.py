"""PostgreSQL 17 integration tests for persistent auth, onboarding, recovery, and meetups."""

from __future__ import annotations

from datetime import timedelta, timezone

from fastapi.testclient import TestClient
import pytest

from day_backend.adapters.postgres.auth_repository import PgAuthUnitOfWork
from day_backend.adapters.postgres.migrations import apply_migrations
from day_backend.adapters.postgres.repository import PostgresMeetupUnitOfWork, provision_fixture_plan
from day_backend.application.auth_ports import GoogleIdentity, GoogleVerificationError
from day_backend.application.auth_services import AuthService
from day_backend.application.services import MeetupParticipationService
from day_backend.transport.app import create_slice_app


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

        codes = client.post("/auth/v1/onboarding/backup/recovery-codes/generate", headers=h).json()["recovery_codes"]
        assert client.get("/slice/v1/meetups", headers=h).status_code == 403
        assert client.post("/auth/v1/onboarding/backup/recovery-codes/acknowledge", headers=h).status_code == 200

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
