"""Issue #27 PR 3: create-meetup and catalog routes over HTTP, without a database."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import replace
from datetime import datetime, timezone
import json
import uuid

from fastapi.testclient import TestClient
import pytest

from day_backend.application.creation import MeetupCreationService
from day_backend.application.models import StoredPlan
from day_backend.application.ports import CommitUncertainError, PersistenceError
from day_backend.application.services import MeetupParticipationService
from day_backend.transport.app import create_slice_app
from day_backend.transport.auth import AuthenticatedActor, VerificationState

from tests.test_slice_contract_and_transport import (
    _actors,
    _MemState,
    _TestAuthBoundary,
    _UoW,
)

NOW = datetime(2030, 6, 1, 12, 0, tzinfo=timezone.utc)
START = "2030-06-03T19:30:00+05:30"
ORG = {"Authorization": "Bearer tok-org"}


class _CreateTx:
    def __init__(self, st: _MemState) -> None:
        self._st = st

    def lock_organizer(self, account_id: str) -> bool:
        return self._st.account_present

    def get_plan(self, plan_id: str) -> StoredPlan | None:
        return self._st.plans.get(plan_id)

    def read_clock(self) -> datetime:
        return NOW

    def get_catalog_timezone(self, movie_id: str, theatre_id: str) -> str | None:
        return "Asia/Kolkata" if (movie_id, theatre_id) == ("m-1", "t-1") else None

    def list_upcoming_plans(self, organizer_id: str, now: datetime):
        return [
            p for p in self._st.plans.values()
            if p.organizer_id == organizer_id and not p.cancelled and p.starts_at > now
        ]

    def insert_plan(self, *, created_at: datetime, **fields) -> StoredPlan:
        plan = StoredPlan(
            cancelled=False, cancelled_at=None, version=1,
            created_at=created_at, updated_at=created_at, **fields,
        )
        self._st.plans[plan.plan_id] = plan
        return plan


class _CreateUoW:
    def __init__(self, st: _MemState) -> None:
        self._st = st

    @contextmanager
    def write_transaction(self):
        if self._st.create_error is not None:
            raise self._st.create_error
        yield _CreateTx(self._st)

    @contextmanager
    def read_transaction(self):
        if self._st.create_error is not None:
            raise self._st.create_error
        yield self

    def list_active_catalog(self):
        return (("m-1", "Glass Comet"),), (("t-1", "Lantern Hall", "Asia/Kolkata"),)


def _state() -> _MemState:
    st = _MemState()
    st.plans = {}
    st.clock = NOW
    st.account_present = True
    st.create_error = None
    return st


def _client(st: _MemState, actors: dict[str, AuthenticatedActor] | None = None) -> TestClient:
    return TestClient(
        create_slice_app(
            service=MeetupParticipationService(_UoW(st)),
            creation_service=MeetupCreationService(_CreateUoW(st)),
            access_boundary=_TestAuthBoundary(actors or _actors()),
        )
    )


def _body(**changes) -> dict:
    body = {
        "plan_id": str(uuid.uuid4()),
        "movie_id": "m-1",
        "theatre_id": "t-1",
        "starts_at": START,
        "capacity": 4,
    }
    body.update(changes)
    return body


def _post(client: TestClient, body, headers=ORG):
    return client.post("/slice/v1/organizer/meetups", json=body, headers=headers)


def test_create_returns_201_summary_and_retry_returns_200() -> None:
    st = _state()
    body = _body()
    with _client(st) as client:
        first = _post(client, body)
        again = _post(client, body)
    assert first.status_code == 201
    summary = first.json()
    assert summary["plan_id"] == body["plan_id"]
    assert summary["starts_at"] == "2030-06-03T14:00:00Z"
    assert summary["theatre_timezone"] == "Asia/Kolkata"
    assert (summary["capacity"], summary["version"], summary["approved_count"]) == (4, 1, 0)
    assert summary["my_request"] is None
    assert st.plans[body["plan_id"]].organizer_id == "org-mira-1"
    assert again.status_code == 200
    assert again.json() == summary


def test_retry_shows_the_meetup_as_it_is_now() -> None:
    st = _state()
    body = _body()
    with _client(st) as client:
        _post(client, body)
        st.plans[body["plan_id"]] = replace(st.plans[body["plan_id"]], capacity=7, version=2)
        again = _post(client, body)
    assert again.status_code == 200
    assert (again.json()["capacity"], again.json()["version"]) == (7, 2)


@pytest.mark.parametrize(
    ("changes", "code"),
    [
        ({"capacity": 0}, "invalid_capacity"),
        ({"capacity": 11}, "invalid_capacity"),
        ({"capacity": True}, "invalid_capacity"),
        ({"capacity": 2.5}, "invalid_capacity"),
        ({"capacity": "3"}, "invalid_capacity"),
        ({"capacity": None}, "invalid_capacity"),
        ({"starts_at": "2030-02-31T19:30:00+05:30"}, "invalid_starts_at"),
        ({"starts_at": "2030-06-03T19:30:00"}, "invalid_starts_at"),
        ({"starts_at": "2030-06-03T19:30:00+04:90"}, "invalid_starts_at"),
        ({"starts_at": "2030-06-03T19:30:00+05:60"}, "invalid_starts_at"),
        ({"movie_id": "nope"}, "unknown_catalog_entry"),
        ({"starts_at": "2030-06-03T14:00:00Z"}, "starts_at_offset_mismatch"),
        ({"starts_at": "2030-06-01T17:45:00+05:30"}, "starts_too_soon"),
        ({"starts_at": "2030-09-01T19:30:00+05:30"}, "starts_too_far"),
    ],
)
def test_rule_failures_return_422_with_their_code(changes, code) -> None:
    st = _state()
    with _client(st) as client:
        resp = _post(client, _body(**changes))
    assert (resp.status_code, resp.json()["code"]) == (422, code)
    assert st.plans == {}


@pytest.mark.parametrize("field", ["movie_id", "theatre_id"])
@pytest.mark.parametrize("value", ["", " m-1", "m-1 ", "m\u0000-1", "x" * 129, "\ud800", 5])
def test_bad_identifiers_are_rejected_by_the_request_schema(field, value) -> None:
    st = _state()
    with _client(st) as client:
        # Sent as text so a lone surrogate reaches the server as a JSON escape.
        resp = client.post(
            "/slice/v1/organizer/meetups",
            content=json.dumps(_body(**{field: value})),
            headers={**ORG, "Content-Type": "application/json"},
        )
    assert (resp.status_code, resp.json()["code"]) == (422, "validation_error")
    assert st.plans == {}


@pytest.mark.parametrize(
    "body",
    [
        _body(plan_id="not-a-uuid"),
        _body(plan_id="6F1C2A52-2C8E-4B7A-9D57-0B1D3F6A9E10"),
        _body(plan_id="6f1c2a522c8e4b7a9d570b1d3f6a9e10"),
        _body(organizer_id="org-mira-1"),
        _body(starts_at=1907000000),
        _body(confirm_similar="true"),
        {k: v for k, v in _body().items() if k != "capacity"},
        [],
    ],
)
def test_strict_body(body) -> None:
    st = _state()
    with _client(st) as client:
        resp = _post(client, body)
    assert (resp.status_code, resp.json()["code"]) == (422, "validation_error")
    assert st.plans == {}


def test_plan_id_conflict_is_the_same_for_changed_body_and_other_account() -> None:
    st = _state()
    body = _body()
    with _client(st) as client:
        _post(client, body)
        changed = _post(client, {**body, "starts_at": "2030-06-04T19:30:00+05:30"})
        other = _post(client, body, {"Authorization": "Bearer tok-guest-1"})
    assert changed.status_code == other.status_code == 409
    assert changed.json() == other.json()
    assert changed.json()["code"] == "plan_id_conflict"
    assert "plan_id" not in changed.json()


def test_similar_meetup_warns_with_existing_plan_id_then_confirm_creates() -> None:
    st = _state()
    first = _body()
    with _client(st) as client:
        _post(client, first)
        warned = _post(client, _body())
        confirmed = _post(client, _body(confirm_similar=True))
    assert warned.status_code == 409
    assert warned.json()["code"] == "similar_meetup_exists"
    assert warned.json()["plan_id"] == first["plan_id"]
    assert confirmed.status_code == 201


def test_sixth_upcoming_meetup_is_refused() -> None:
    st = _state()
    with _client(st) as client:
        for day in range(3, 8):
            assert _post(client, _body(starts_at=f"2030-06-{day:02d}T19:30:00+05:30")).status_code == 201
        resp = _post(client, _body(starts_at="2030-06-09T19:30:00+05:30"))
    assert (resp.status_code, resp.json()["code"]) == (409, "organizer_limit_reached")
    assert len(st.plans) == 5


@pytest.mark.parametrize("path", ["/slice/v1/organizer/meetups", "/slice/v1/catalog"])
def test_missing_or_wrong_auth_is_401(path) -> None:
    st = _state()
    method = "POST" if path.endswith("meetups") else "GET"
    with _client(st) as client:
        for headers in ({}, {"Authorization": "Bearer nope"}):
            resp = client.request(method, path, json=_body(), headers=headers)
            assert (resp.status_code, resp.json()["code"]) == (401, "authentication_required")
    assert st.plans == {}


def _eligible(**changes) -> AuthenticatedActor:
    base = AuthenticatedActor("guest-x", "Ira", 30, True, True, VerificationState.ELIGIBLE)
    return replace(base, **changes)


INELIGIBLE = {
    "verification_uncertain": _eligible(verification_state=VerificationState.UNCERTAIN_PENDING_APPEAL),
    "recovery_session_restricted": _eligible(session_scope="recovery_restricted"),
    "mobile_verification_required": _eligible(mobile_verified=False),
    "profile_incomplete": _eligible(verification_state=VerificationState.PROFILE_INCOMPLETE),
    "age_restricted": _eligible(verification_state=VerificationState.AGE_RESTRICTED),
    "adult_declaration_required": _eligible(adult_declaration_accepted=False),
    "backup_required": _eligible(backup_established=False),
    "new_device_backup_required": _eligible(backup_verified=False),
    "onboarding_incomplete": _eligible(session_scope="other"),
}


@pytest.mark.parametrize("code", INELIGIBLE)
def test_ineligible_accounts_get_the_gate_code_and_create_nothing(code) -> None:
    st = _state()
    headers = {"Authorization": "Bearer t"}
    with _client(st, {"t": INELIGIBLE[code]}) as client:
        for resp in (_post(client, _body(), headers), client.get("/slice/v1/catalog", headers=headers)):
            assert (resp.status_code, resp.json()["code"]) == (403, code)
    assert st.plans == {}


def test_account_backed_actor_without_a_usable_account_is_refused() -> None:
    st = _state()
    st.account_present = False
    with _client(st, {"t": _eligible(account_backed=True)}) as client:
        resp = _post(client, _body(), {"Authorization": "Bearer t"})
    assert (resp.status_code, resp.json()["code"]) == (403, "inaccessible")
    assert st.plans == {}


@pytest.mark.parametrize("error", [PersistenceError("down"), CommitUncertainError("?")])
def test_database_failure_and_uncertain_commit_are_503(error) -> None:
    st = _state()
    st.create_error = error
    with _client(st) as client:
        created = _post(client, _body())
        listed = client.get("/slice/v1/catalog", headers=ORG)
    for resp in (created, listed):
        assert (resp.status_code, resp.json()["code"]) == (503, "service_unavailable")
        assert resp.json()["retry_supported"] is True


def test_failed_read_back_after_commit_is_503_and_retry_succeeds() -> None:
    st = _state()
    body = _body()

    class _DownOnce(_UoW):
        down = True

        @contextmanager
        def read_transaction(self):
            if self.down:
                self.down = False
                raise PersistenceError("down")
            with super().read_transaction() as tx:
                yield tx

    app = create_slice_app(
        service=MeetupParticipationService(_DownOnce(st)),
        creation_service=MeetupCreationService(_CreateUoW(st)),
        access_boundary=_TestAuthBoundary(_actors()),
    )
    with TestClient(app) as client:
        first = _post(client, body)
        again = _post(client, body)
    assert (first.status_code, first.json()["code"]) == (503, "service_unavailable")
    assert again.status_code == 200
    assert list(st.plans) == [body["plan_id"]]


def test_routes_are_503_when_no_creation_service_is_wired() -> None:
    app = create_slice_app(access_boundary=_TestAuthBoundary(_actors()))
    with TestClient(app) as client:
        for resp in (_post(client, _body()), client.get("/slice/v1/catalog", headers=ORG)):
            assert (resp.status_code, resp.json()["code"]) == (503, "service_unavailable")


def test_catalog_lists_ids_names_and_theatre_timezones() -> None:
    with _client(_state()) as client:
        resp = client.get("/slice/v1/catalog", headers=ORG)
    assert resp.status_code == 200
    assert resp.json() == {
        "movies": [{"movie_id": "m-1", "title": "Glass Comet"}],
        "theatres": [{"theatre_id": "t-1", "name": "Lantern Hall", "timezone": "Asia/Kolkata"}],
    }


