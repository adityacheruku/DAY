"""Issue #27: create-meetup rules and service, against an in-memory unit of work."""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from day_backend.application.creation import (
    CreateMeetupOutcome as Outcome,
    CreateMeetupReason as Reason,
    MeetupCreationService,
)
from day_backend.application.models import StoredPlan
from day_backend.application.ports import CommitUncertainError, ContentionError

NOW = datetime(2026, 12, 12, 10, 0, tzinfo=UTC)
PLAN_ID = "6f1c2a52-2c8e-4b7a-9d57-0b1d3f6a9e10"
CATALOG = {("movie-1", "theatre-1"): "Asia/Kolkata", ("movie-2", "theatre-1"): "Asia/Kolkata"}


def ist(instant: datetime) -> str:
    """The instant written the way the app sends it for an India theatre."""
    local = instant.astimezone(__import__("zoneinfo").ZoneInfo("Asia/Kolkata"))
    return local.isoformat()


START = NOW + timedelta(days=2)


def stored(plan_id: str, *, organizer="ravi", movie="movie-1", starts_at=START, cancelled=False, capacity=4):
    return StoredPlan(
        plan_id=plan_id,
        organizer_id=organizer,
        movie_id=movie,
        theatre_id="theatre-1",
        theatre_timezone="Asia/Kolkata",
        starts_at=starts_at,
        capacity=capacity,
        cancelled=cancelled,
        cancelled_at=NOW if cancelled else None,
        version=1,
        created_at=NOW,
        updated_at=NOW,
    )


class FakeUow:
    def __init__(self, *plans, accounts=("ravi", "priya"), now=NOW):
        self.plans = {p.plan_id: p for p in plans}
        self.accounts = set(accounts)
        self.now = now
        self.calls: list[str] = []
        self.fail_with: Exception | None = None

    @contextmanager
    def write_transaction(self):
        yield self
        if self.fail_with:
            raise self.fail_with

    def lock_organizer(self, account_id):
        self.calls.append("lock_organizer")
        return account_id in self.accounts

    def get_plan(self, plan_id):
        self.calls.append("get_plan")
        return self.plans.get(plan_id)

    def read_clock(self):
        self.calls.append("read_clock")
        return self.now

    def get_catalog_timezone(self, movie_id, theatre_id):
        return CATALOG.get((movie_id, theatre_id))

    def list_upcoming_plans(self, organizer_id, now):
        return tuple(
            p for p in self.plans.values()
            if p.organizer_id == organizer_id and not p.cancelled and p.starts_at > now
        )

    def insert_plan(self, *, plan_id, organizer_id, movie_id, theatre_id, theatre_timezone, starts_at, capacity, created_at):
        self.calls.append("insert_plan")
        if plan_id in self.plans:
            return None
        self.plans[plan_id] = StoredPlan(
            plan_id=plan_id,
            organizer_id=organizer_id,
            movie_id=movie_id,
            theatre_id=theatre_id,
            theatre_timezone=theatre_timezone,
            starts_at=starts_at,
            capacity=capacity,
            cancelled=False,
            cancelled_at=None,
            version=1,
            created_at=created_at,
            updated_at=created_at,
        )
        return self.plans[plan_id]


def create(uow, **changes):
    args = {
        "plan_id": PLAN_ID,
        "actor_id": "ravi",
        "movie_id": "movie-1",
        "theatre_id": "theatre-1",
        "starts_at": ist(START),
        "capacity": 4,
    }
    args.update(changes)
    return MeetupCreationService(uow).create_meetup(**args)


def assert_rejected(result, reason, uow=None):
    assert (result.outcome, result.reason) == (Outcome.REJECTED, reason)
    if uow is not None:
        assert "insert_plan" not in uow.calls


def others(count, **kwargs):
    """``count`` upcoming plans on other days, so none is 'similar' to START."""
    return [stored(f"old-{i}", starts_at=START + timedelta(days=i + 1), **kwargs) for i in range(count)]


def test_creates_plan_with_utc_start_and_catalog_timezone():
    uow = FakeUow()
    result = create(uow)
    assert result.outcome is Outcome.CREATED
    assert result.plan.starts_at == START
    assert result.plan.starts_at.utcoffset() == timedelta(0)
    plan = result.plan
    assert (plan.organizer_id, plan.movie_id, plan.theatre_id) == ("ravi", "movie-1", "theatre-1")
    assert (plan.theatre_timezone, plan.capacity, plan.created_at) == ("Asia/Kolkata", 4, NOW)


def test_locks_organizer_then_looks_up_plan_id_before_reading_the_clock():
    uow = FakeUow()
    create(uow)
    assert uow.calls[:3] == ["lock_organizer", "get_plan", "read_clock"]


@pytest.mark.parametrize("capacity", [0, 11, True, 2.5, "3"])
def test_bad_capacity_is_rejected(capacity):
    uow = FakeUow()
    assert_rejected(create(uow, capacity=capacity), Reason.INVALID_CAPACITY, uow)


@pytest.mark.parametrize("capacity", [1, 10])
def test_capacity_limits_are_accepted(capacity):
    assert create(FakeUow(), capacity=capacity).outcome is Outcome.CREATED


@pytest.mark.parametrize(
    "starts_at",
    [
        "2027-02-31T19:30:00+05:30",  # impossible date
        "2026-12-14T19:30:00",  # no offset
        "2026-12-14+05:30",  # no time
        "2026-12-14 19:30:00+05:30",
        "tomorrow",
        "0001-01-01T00:00:00+05:30",  # cannot be converted to UTC
        "9999-12-31T23:59:59Z",
        "9999-12-31T23:59:59-05:00",
        None,
        1234567890,
    ],
)
def test_malformed_or_impossible_start_is_rejected(starts_at):
    uow = FakeUow()
    assert_rejected(create(uow, starts_at=starts_at), Reason.INVALID_STARTS_AT, uow)


@pytest.mark.parametrize("starts_at", ["2026-12-14T14:00:00Z", "2026-12-14T15:00:00+01:00"])
def test_offset_must_be_the_theatre_offset(starts_at):
    uow = FakeUow()
    assert_rejected(create(uow, starts_at=starts_at), Reason.STARTS_AT_OFFSET_MISMATCH, uow)


@pytest.mark.parametrize(
    "delta, reason",
    [
        (timedelta(minutes=30), None),
        (timedelta(minutes=30) - timedelta(seconds=1), Reason.STARTS_TOO_SOON),
        (-timedelta(days=1), Reason.STARTS_TOO_SOON),
        (timedelta(days=60), None),
        (timedelta(days=60, seconds=1), Reason.STARTS_TOO_FAR),
    ],
)
def test_start_window(delta, reason):
    result = create(FakeUow(), starts_at=ist(NOW + delta))
    if reason is None:
        assert result.outcome is Outcome.CREATED
    else:
        assert_rejected(result, reason)


def test_unknown_catalog_pair_is_rejected():
    uow = FakeUow()
    assert_rejected(create(uow, theatre_id="nowhere"), Reason.UNKNOWN_CATALOG_ENTRY, uow)


@pytest.mark.parametrize("timezone", ["Nope/Zone", "", "Asia", "A" * 300])
def test_broken_catalog_timezone_is_rejected_not_raised(timezone):
    class BadRow(FakeUow):
        def get_catalog_timezone(self, movie_id, theatre_id):
            return timezone

    uow = BadRow()
    assert_rejected(create(uow), Reason.UNKNOWN_CATALOG_ENTRY, uow)


@pytest.mark.parametrize("plan_id", ["not-a-uuid", PLAN_ID.upper(), PLAN_ID.replace("-", "")])
def test_plan_id_must_be_a_canonical_uuid(plan_id):
    with pytest.raises(ValueError):
        create(FakeUow(), plan_id=plan_id)


def test_missing_account_is_inaccessible():
    uow = FakeUow(accounts=())
    assert_rejected(create(uow, require_active_account=True), Reason.INACCESSIBLE, uow)


def test_fifth_meetup_is_allowed_and_sixth_is_refused():
    uow = FakeUow(*others(4))
    assert create(uow).outcome is Outcome.CREATED
    second = create(uow, plan_id="00000000-0000-4000-8000-000000000001", movie_id="movie-2")
    assert_rejected(second, Reason.ORGANIZER_LIMIT_REACHED)


def test_cancelled_past_and_other_peoples_meetups_do_not_count():
    uow = FakeUow(
        *others(4),
        stored("cancelled", cancelled=True),
        stored("past", starts_at=NOW - timedelta(days=1)),
        stored("priyas", organizer="priya", starts_at=START + timedelta(days=9)),
    )
    assert create(uow).outcome is Outcome.CREATED


@pytest.mark.parametrize("gap", [timedelta(0), timedelta(hours=3), -timedelta(hours=3)])
def test_similar_meetup_warns_first_and_is_created_after_confirmation(gap):
    uow = FakeUow(stored("existing", starts_at=START + gap))
    warned = create(uow)
    assert_rejected(warned, Reason.SIMILAR_MEETUP_EXISTS, uow)
    assert warned.plan.plan_id == "existing"
    assert create(uow, confirm_similar=True).outcome is Outcome.CREATED


@pytest.mark.parametrize(
    "existing",
    [
        stored("x", starts_at=START + timedelta(hours=3, seconds=1)),
        stored("x", movie="movie-2"),
        stored("x", organizer="priya"),
        stored("x", cancelled=True),
    ],
)
def test_not_similar(existing):
    assert create(FakeUow(existing)).outcome is Outcome.CREATED


def test_retry_returns_the_saved_meetup_and_ignores_capacity():
    uow = FakeUow()
    create(uow)
    again = create(uow, capacity=9)
    assert again.outcome is Outcome.REPLAYED
    assert again.plan.capacity == 4
    assert uow.calls.count("insert_plan") == 1


def test_retry_succeeds_at_the_limit_and_close_to_the_start():
    saved = stored(PLAN_ID)
    uow = FakeUow(saved, *others(4), now=START - timedelta(minutes=1))
    assert create(uow).outcome is Outcome.REPLAYED


@pytest.mark.parametrize(
    "changes",
    [
        {"starts_at": ist(START + timedelta(hours=1))},
        {"movie_id": "movie-2"},
        {"theatre_id": "theatre-2"},
        {"actor_id": "priya"},
    ],
)
def test_reused_plan_id_with_other_data_is_a_conflict(changes):
    uow = FakeUow(stored(PLAN_ID))
    result = create(uow, **changes)
    assert_rejected(result, Reason.PLAN_ID_CONFLICT, uow)
    assert result.plan is None


def test_id_taken_between_lookup_and_insert_is_resolved_like_a_retry():
    class Racing(FakeUow):
        def insert_plan(self, **kwargs):
            self.plans[PLAN_ID] = stored(PLAN_ID, organizer="priya")
            return None

    assert_rejected(create(Racing()), Reason.PLAN_ID_CONFLICT)


@pytest.mark.parametrize(
    "error, outcome",
    [
        (CommitUncertainError("x"), Outcome.UNKNOWN),
        (ContentionError("x"), Outcome.CONTENTION),
    ],
)
def test_storage_failure_is_never_reported_as_success(error, outcome):
    uow = FakeUow()
    uow.fail_with = error
    result = create(uow)
    assert (result.outcome, result.plan) == (outcome, None)
