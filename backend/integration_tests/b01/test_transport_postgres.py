"""End-to-end FastAPI transport + PostgreSQL 17.12 connected slice tests."""

from __future__ import annotations

from datetime import timedelta, timezone
import uuid

from fastapi.testclient import TestClient
import pytest

from day_backend.adapters.postgres.migrations import apply_migrations
from day_backend.adapters.postgres.repository import (
    PostgresMeetupUnitOfWork,
    provision_fixture_plan,
)
from day_backend.application.services import MeetupParticipationService
from day_backend.transport.app import create_slice_app
from day_backend.transport.auth import (
    AuthenticatedActor,
    AuthenticationRequiredError,
    VerificationState,
    parse_bearer_token,
)


class _IntegrationAuth:
    def __init__(self) -> None:
        self._tokens = {
            "int-guest-1": AuthenticatedActor(
                "guest-1", "Aarav Mehta", 28, True, True, VerificationState.ELIGIBLE
            ),
            "int-org-1": AuthenticatedActor(
                "org-mira-1", "Mira Sol", 31, True, True, VerificationState.ELIGIBLE
            ),
        }

    def authenticate(self, authorization_header: str | None) -> AuthenticatedActor:
        token = parse_bearer_token(authorization_header)
        actor = self._tokens.get(token)
        if actor is None:
            raise AuthenticationRequiredError("Invalid bearer token.")
        return actor


@pytest.fixture
def migrated_postgres(postgres_server):
    with postgres_server.connect() as conn:
        apply_migrations(conn)
    return postgres_server


def test_http_discovery_interest_organizer_approve_and_withdraw_against_postgres(
    migrated_postgres,
) -> None:
    plan_id = f"slice-plan-{uuid.uuid4().hex[:8]}"
    with migrated_postgres.connect() as conn:
        with conn.transaction():
            now = conn.execute("SELECT clock_timestamp()").fetchone()[0].astimezone(timezone.utc)
        provision_fixture_plan(
            conn,
            plan_id=plan_id,
            organizer_id="org-mira-1",
            movie_id="movie-glass-comet",
            theatre_id="theatre-lantern-hall",
            theatre_timezone="Asia/Kolkata",
            starts_at=now + timedelta(hours=5),
            capacity=2,
        )

    service = MeetupParticipationService(PostgresMeetupUnitOfWork(migrated_postgres.connect))
    app = create_slice_app(service=service, access_boundary=_IntegrationAuth())

    with TestClient(app) as client:
        # Browse discovery
        disc = client.get("/slice/v1/meetups", headers={"Authorization": "Bearer int-guest-1"})
        assert disc.status_code == 200
        assert any(m["plan_id"] == plan_id and m["my_request"] is None for m in disc.json()["meetups"])

        # Express interest -> persisted pending
        created = client.post(
            f"/slice/v1/meetups/{plan_id}/interest",
            headers={"Authorization": "Bearer int-guest-1"},
        )
        assert created.status_code == 201
        req_id = created.json()["request"]["request_id"]

        # Organizer approves over HTTP
        approved = client.post(
            f"/slice/v1/organizer/meetups/{plan_id}/requests/{req_id}/approve",
            headers={"Authorization": "Bearer int-org-1"},
        )
        assert approved.status_code == 200
        assert approved.json()["request"]["status"] == "approved"
        assert approved.json()["available_seats"] == 1

        # Guest withdraws approved request
        withdrawn = client.post(
            f"/slice/v1/meetups/{plan_id}/requests/{req_id}/withdraw",
            headers={"Authorization": "Bearer int-guest-1"},
        )
        assert withdrawn.status_code == 200
        assert withdrawn.json()["request"]["status"] == "withdrawn"
        assert withdrawn.json()["available_seats"] == 2

        # Fresh app/service readback simulates restart reload from PostgreSQL
        restarted_app = create_slice_app(
            service=MeetupParticipationService(PostgresMeetupUnitOfWork(migrated_postgres.connect)),
            access_boundary=_IntegrationAuth(),
        )
        with TestClient(restarted_app) as fresh_client:
            reloaded = fresh_client.get(
                f"/slice/v1/meetups/{plan_id}",
                headers={"Authorization": "Bearer int-guest-1"},
            )
        assert reloaded.status_code == 200
        assert reloaded.json()["meetup"]["my_request"]["status"] == "withdrawn"
