"""Acceptance checks for B01-S4 pure request creation and lifetime guard."""

from dataclasses import FrozenInstanceError, asdict, replace
from datetime import datetime, timedelta, timezone

import pytest

from day_backend.domain.request_creation import (
    CreationKind,
    CreationOutcome,
    CreationReason,
    LifetimeLookup,
    evaluate_request_creation,
)
from day_backend.domain.request_transitions import (
    PlanSnapshot,
    RequestSnapshot,
    RequestStatus,
)


START = datetime(2000, 1, 2, tzinfo=timezone.utc)
BEFORE = START - timedelta(microseconds=1)
AFTER = START + timedelta(microseconds=1)

BAD_INSTANTS = [
    START.replace(tzinfo=None),
    START.astimezone(timezone(timedelta(hours=1))),
    "2000-01-02T00:00:00Z",
    None,
    1,
]


def make_plan(**changes):
    return PlanSnapshot(
        **{
            "plan_id": "plan-1",
            "organizer_id": "host-1",
            "starts_at": START,
            "cancelled": False,
            "capacity": 2,
            "approved_count": 1,
            **changes,
        }
    )


def make_lookup(**changes):
    return LifetimeLookup(
        **{
            "plan_id": "plan-1",
            "requester_id": "guest-1",
            "existing_status": None,
            **changes,
        }
    )


def rejected(reason):
    return CreationOutcome(CreationKind.REJECTED, reason=reason)


def test_empty_lifetime_open_with_free_seat_creates_pending():
    plan = make_plan(capacity=2, approved_count=1)
    lookup = make_lookup(existing_status=None)
    plan_before = asdict(plan)
    lookup_before = asdict(lookup)

    result = evaluate_request_creation(plan, lookup, "guest-1", BEFORE)

    assert result == CreationOutcome(
        kind=CreationKind.APPLIED,
        request=RequestSnapshot(
            plan_id="plan-1",
            requester_id="guest-1",
            status=RequestStatus.PENDING,
        ),
        seat_delta=0,
        version_delta=1,
        reason=None,
    )
    assert asdict(plan) == plan_before
    assert asdict(lookup) == lookup_before
    assert evaluate_request_creation(plan, lookup, "guest-1", BEFORE) == result


def test_multiple_different_requesters_may_be_pending_for_last_free_seat():
    plan = make_plan(capacity=2, approved_count=1)
    first = evaluate_request_creation(
        plan, make_lookup(requester_id="guest-1"), "guest-1", BEFORE
    )
    second = evaluate_request_creation(
        plan, make_lookup(requester_id="guest-2"), "guest-2", BEFORE
    )
    assert first.kind is CreationKind.APPLIED
    assert first.seat_delta == 0
    assert second.kind is CreationKind.APPLIED
    assert second.seat_delta == 0


def test_sequential_duplicate_after_creation_rejects_already_exists():
    plan = make_plan(capacity=2, approved_count=1)
    first_lookup = make_lookup(existing_status=None)
    created = evaluate_request_creation(plan, first_lookup, "guest-1", BEFORE)
    assert created.kind is CreationKind.APPLIED
    assert created.request is not None

    second_lookup = replace(first_lookup, existing_status=created.request.status)
    duplicate = evaluate_request_creation(plan, second_lookup, "guest-1", BEFORE)
    assert duplicate == rejected(CreationReason.ALREADY_EXISTS)


@pytest.mark.parametrize("existing_status", list(RequestStatus))
@pytest.mark.parametrize("cancelled", [False, True])
@pytest.mark.parametrize("at", [BEFORE, START, AFTER])
@pytest.mark.parametrize("approved_count", [1, 2])  # open space and full
def test_all_existing_statuses_reject_already_exists_before_closed_and_full(
    existing_status, cancelled, at, approved_count
):
    plan = make_plan(cancelled=cancelled, capacity=2, approved_count=approved_count)
    lookup = make_lookup(existing_status=existing_status)
    result = evaluate_request_creation(plan, lookup, "guest-1", at)
    assert result == rejected(CreationReason.ALREADY_EXISTS)
    assert asdict(result) == {
        "kind": CreationKind.REJECTED,
        "request": None,
        "seat_delta": 0,
        "version_delta": 0,
        "reason": CreationReason.ALREADY_EXISTS,
    }


@pytest.mark.parametrize(
    "cancelled,at",
    [(False, START), (False, AFTER), (True, BEFORE), (True, START), (True, AFTER)],
)
@pytest.mark.parametrize("approved_count", [0, 2])  # free seat and full
def test_closed_precedes_full_when_no_existing_status(cancelled, at, approved_count):
    plan = make_plan(cancelled=cancelled, capacity=2, approved_count=approved_count)
    lookup = make_lookup(existing_status=None)
    result = evaluate_request_creation(plan, lookup, "guest-1", at)
    assert result == rejected(CreationReason.CLOSED)


def test_full_open_plan_rejects_full_with_zero_deltas():
    plan = make_plan(capacity=2, approved_count=2)
    lookup = make_lookup(existing_status=None)
    result = evaluate_request_creation(plan, lookup, "guest-1", BEFORE)
    assert result == rejected(CreationReason.FULL)
    assert result.request is None
    assert result.seat_delta == 0
    assert result.version_delta == 0


@pytest.mark.parametrize("existing_status", [None, *RequestStatus])
@pytest.mark.parametrize("cancelled", [False, True])
@pytest.mark.parametrize("approved_count", [1, 2])
@pytest.mark.parametrize(
    "lookup_overrides,actor_id",
    [
        ({"requester_id": "guest-1"}, "other-actor"),
        ({"plan_id": "other-plan", "requester_id": "guest-1"}, "guest-1"),
        ({"requester_id": "host-1"}, "host-1"),
    ],
)
def test_association_and_actor_failures_return_uniform_inaccessible(
    existing_status, cancelled, approved_count, lookup_overrides, actor_id
):
    plan = make_plan(cancelled=cancelled, capacity=2, approved_count=approved_count)
    lookup = make_lookup(existing_status=existing_status, **lookup_overrides)
    result = evaluate_request_creation(plan, lookup, actor_id, BEFORE)
    assert result == rejected(CreationReason.INACCESSIBLE)
    assert asdict(result) == {
        "kind": CreationKind.REJECTED,
        "request": None,
        "seat_delta": 0,
        "version_delta": 0,
        "reason": CreationReason.INACCESSIBLE,
    }


def test_approved_existing_status_with_zero_approved_count_raises_value_error():
    plan = make_plan(capacity=2, approved_count=0)
    lookup = make_lookup(existing_status=RequestStatus.APPROVED)
    with pytest.raises(ValueError) as exc_info:
        evaluate_request_creation(plan, lookup, "guest-1", BEFORE)
    assert "plan-1" not in str(exc_info.value)
    assert "guest-1" not in str(exc_info.value)


def test_lookup_and_outcome_are_frozen():
    plan = make_plan()
    lookup = make_lookup()
    outcome = evaluate_request_creation(plan, lookup, "guest-1", BEFORE)
    with pytest.raises(FrozenInstanceError):
        lookup.existing_status = RequestStatus.PENDING
    with pytest.raises(FrozenInstanceError):
        outcome.version_delta = 0


@pytest.mark.parametrize(
    "field,value",
    [
        ("plan_id", None),
        ("plan_id", 1),
        ("requester_id", None),
        ("requester_id", 1),
        ("existing_status", "pending"),
        ("existing_status", 1),
    ],
)
def test_invalid_lifetime_lookup_fields_raise_value_error(field, value):
    with pytest.raises(ValueError):
        make_lookup(**{field: value})


@pytest.mark.parametrize("bad_plan", [None, "plan-1", 123])
def test_invalid_plan_argument_rejected(bad_plan):
    with pytest.raises(ValueError):
        evaluate_request_creation(bad_plan, make_lookup(), "guest-1", BEFORE)


@pytest.mark.parametrize("bad_lookup", [None, "lookup", 123])
def test_invalid_lookup_argument_rejected(bad_lookup):
    with pytest.raises(ValueError):
        evaluate_request_creation(make_plan(), bad_lookup, "guest-1", BEFORE)


@pytest.mark.parametrize("bad_actor", [None, 123, True])
def test_invalid_actor_argument_rejected(bad_actor):
    with pytest.raises(ValueError):
        evaluate_request_creation(make_plan(), make_lookup(), bad_actor, BEFORE)


@pytest.mark.parametrize("bad_at", BAD_INSTANTS)
def test_invalid_evaluated_at_rejected_even_for_unrelated_actor(bad_at):
    with pytest.raises(ValueError):
        evaluate_request_creation(make_plan(), make_lookup(), "other-actor", bad_at)
