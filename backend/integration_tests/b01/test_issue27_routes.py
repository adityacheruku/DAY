"""Issue #27 PR 3: create-meetup and catalog routes on real PostgreSQL."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
import uuid

from fastapi.testclient import TestClient
import pytest

from day_backend.adapters.postgres.migrations import apply_migrations
from day_backend.adapters.postgres.repository import PostgresMeetupUnitOfWork
from day_backend.application.creation import MeetupCreationService
from day_backend.application.services import MeetupParticipationService
from day_backend.transport.app import create_slice_app
from day_backend.transport.auth import (
    AuthenticatedActor,
    VerificationState,
    parse_bearer_token,
)


@pytest.fixture
def migrated(postgres_server):
    with postgres_server.connect() as conn:
        apply_migrations(conn)
    return postgres_server


class _Auth:
    def __init__(self, actors: dict[str, AuthenticatedActor]) -> None:
        self._actors = actors

    def authenticate(self, authorization_header: str | None) -> AuthenticatedActor:
        return self._actors[parse_bearer_token(authorization_header)]


def _actor(server, name: str) -> AuthenticatedActor:
    with server.connect() as conn, conn.transaction():
        row = conn.execute(
            "INSERT INTO accounts (display_name, declared_dob, declaration_accepted_at) "
            "VALUES (%s, '1995-01-01', clock_timestamp()) RETURNING account_id",
            (name,),
        ).fetchone()
    return AuthenticatedActor(
        str(row[0]), name, 31, True, True, VerificationState.ELIGIBLE, account_backed=True
    )


def _app(server, actors):
    uow = PostgresMeetupUnitOfWork(server.connect)
    return create_slice_app(
        service=MeetupParticipationService(uow),
        creation_service=MeetupCreationService(uow),
        access_boundary=_Auth(actors),
    )


def test_catalog_lists_active_rows_sorted_by_name(migrated) -> None:
    tag = uuid.uuid4().hex[:8]
    with migrated.connect() as conn, conn.transaction():
        for movie, title, active in (("mb", "Beta", True), ("ma", "Alpha", True), ("mx", "Aaa", False)):
            conn.execute(
                "INSERT INTO catalog_movies (movie_id, title, active) VALUES (%s, %s, %s)",
                (f"{movie}-{tag}", title, active),
            )
        for theatre, name, active in (("tb", "Zed Hall", True), ("ta", "Ace Hall", True), ("tx", "Old", False)):
            conn.execute(
                "INSERT INTO catalog_theatres (theatre_id, name, timezone, active) VALUES (%s, %s, 'Asia/Dubai', %s)",
                (f"{theatre}-{tag}", name, active),
            )
    with TestClient(_app(migrated, {"t": _actor(migrated, "Ira")})) as client:
        resp = client.get("/slice/v1/catalog", headers={"Authorization": "Bearer t"})
    assert resp.status_code == 200
    movies = [m for m in resp.json()["movies"] if m["movie_id"].endswith(tag)]
    theatres = [t for t in resp.json()["theatres"] if t["theatre_id"].endswith(tag)]
    assert movies == [
        {"movie_id": f"ma-{tag}", "title": "Alpha"},
        {"movie_id": f"mb-{tag}", "title": "Beta"},
    ]
    assert theatres == [
        {"theatre_id": f"ta-{tag}", "name": "Ace Hall", "timezone": "Asia/Dubai"},
        {"theatre_id": f"tb-{tag}", "name": "Zed Hall", "timezone": "Asia/Dubai"},
    ]


def test_create_list_interest_approve_over_http(migrated) -> None:
    tag = uuid.uuid4().hex[:8]
    with migrated.connect() as conn, conn.transaction():
        conn.execute("INSERT INTO catalog_movies (movie_id, title) VALUES (%s, 'F')", (f"m-{tag}",))
        conn.execute("INSERT INTO catalog_theatres (theatre_id, name) VALUES (%s, 'H')", (f"t-{tag}",))
    actors = {"org": _actor(migrated, "Org"), "guest": _actor(migrated, "Guest")}
    org = {"Authorization": "Bearer org"}
    guest = {"Authorization": "Bearer guest"}
    start = (datetime.now(timezone.utc).replace(microsecond=0) + timedelta(days=2)).astimezone(
        ZoneInfo("Asia/Kolkata")
    )
    plan_id = str(uuid.uuid4())
    body = {
        "plan_id": plan_id,
        "movie_id": f"m-{tag}",
        "theatre_id": f"t-{tag}",
        "starts_at": start.isoformat(),
        "capacity": 2,
    }
    with TestClient(_app(migrated, actors)) as client:
        created = client.post("/slice/v1/organizer/meetups", json=body, headers=org)
        assert created.status_code == 201, created.text
        retried = client.post("/slice/v1/organizer/meetups", json=body, headers=org)
        assert (retried.status_code, retried.json()) == (200, created.json())

        listed = client.get("/slice/v1/meetups", headers=guest).json()["meetups"]
        assert plan_id in [m["plan_id"] for m in listed]
        interest = client.post(f"/slice/v1/meetups/{plan_id}/interest", headers=guest)
        assert interest.status_code == 201
        request_id = interest.json()["request"]["request_id"]
        approved = client.post(
            f"/slice/v1/organizer/meetups/{plan_id}/requests/{request_id}/approve", headers=org
        )
        assert (approved.status_code, approved.json()["available_seats"]) == (200, 1)
