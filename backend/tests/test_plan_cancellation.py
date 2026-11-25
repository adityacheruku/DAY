"""Acceptance checks for versioned cancellation and unchanged S1 behavior."""

from dataclasses import FrozenInstanceError, asdict, replace
from datetime import datetime, timedelta, timezone

import pytest

from day_backend.domain.plan_cancellation import (
    CancellationKind,
    CancellationOutcome,
    CancellationReason,
    CancellationSnapshot,
    evaluate_cancellation,
)
from day_backend.domain.request_transitions import (
    Action,
    OutcomeKind,
    PlanSnapshot,
    RejectionReason,
    RequestSnapshot,
    RequestStatus,
    available_seats,
    transition_request,
)


START = datetime(2000, 1, 2, tzinfo=timezone.utc)
BEFORE = START - timedelta(microseconds=1)
AFTER = START + timedelta(microseconds=1)


def snapshot(**changes):
    return CancellationSnapshot(**{
        "plan_id": "plan", "organizer_id": "host", "starts_at": START,
        "cancelled": False, "version": 3, **changes,
    })


def rejected(reason):
    return CancellationOutcome(CancellationKind.REJECTED, reason=reason)


@pytest.mark.parametrize("version", [1, 3, 1000000])
def test_authorized_current_version_applies_before_start(version):
    plan = snapshot(version=version)
    before = asdict(plan)
    result = evaluate_cancellation(plan, "host", version, BEFORE)
    assert result == CancellationOutcome(CancellationKind.APPLIED, True, 1)
    assert asdict(plan) == before
    assert evaluate_cancellation(plan, "host", version, BEFORE) == result


@pytest.mark.parametrize("cancelled,at", [(False, START), (False, AFTER), (True, BEFORE), (True, START), (True, AFTER)])
def test_closed_has_no_effect(cancelled, at):
    assert evaluate_cancellation(snapshot(cancelled=cancelled), "host", 3, at) == rejected(CancellationReason.CLOSED)


@pytest.mark.parametrize("expected", [1, 2, 4, 100])
@pytest.mark.parametrize("cancelled", [False, True])
@pytest.mark.parametrize("at", [BEFORE, START, AFTER])
def test_stale_precedes_closure(expected, cancelled, at):
    assert evaluate_cancellation(snapshot(cancelled=cancelled), "host", expected, at) == rejected(CancellationReason.STALE)


@pytest.mark.parametrize("expected", [2, 3, 4])
@pytest.mark.parametrize("cancelled", [False, True])
@pytest.mark.parametrize("at", [BEFORE, START, AFTER])
def test_unrelated_actor_receives_identical_private_free_outcome(expected, cancelled, at):
    result = evaluate_cancellation(snapshot(cancelled=cancelled), "guest", expected, at)
    assert result == rejected(CancellationReason.INACCESSIBLE)
    assert asdict(result) == {
        "kind": CancellationKind.REJECTED, "cancelled": None,
        "version_delta": 0, "reason": CancellationReason.INACCESSIBLE,
    }


BAD_VERSIONS = [True, False, 1.0, "1", None, 0, -1]
BAD_INSTANTS = [START.replace(tzinfo=None), START.astimezone(timezone(timedelta(hours=1))), "2000-01-02", None, 1]


@pytest.mark.parametrize("version", BAD_VERSIONS)
def test_invalid_current_version(version):
    with pytest.raises(ValueError):
        snapshot(version=version)


@pytest.mark.parametrize("expected", BAD_VERSIONS)
def test_invalid_expected_version_even_for_unrelated_actor(expected):
    with pytest.raises(ValueError):
        evaluate_cancellation(snapshot(), "guest", expected, BEFORE)


@pytest.mark.parametrize("field,value", [
    ("plan_id", None), ("plan_id", 1), ("organizer_id", None),
    ("organizer_id", 1), ("cancelled", 0), ("cancelled", 1),
    ("cancelled", None), ("cancelled", "false"),
])
def test_invalid_snapshot_fields(field, value):
    with pytest.raises(ValueError):
        snapshot(**{field: value})


@pytest.mark.parametrize("at", BAD_INSTANTS)
def test_invalid_start_instant(at):
    with pytest.raises(ValueError):
        snapshot(starts_at=at)


@pytest.mark.parametrize("at", BAD_INSTANTS)
def test_invalid_evaluation_instant(at):
    with pytest.raises(ValueError):
        evaluate_cancellation(snapshot(), "host", 3, at)


@pytest.mark.parametrize("plan", [None, {}, "plan", 1])
def test_invalid_snapshot_argument(plan):
    with pytest.raises(ValueError):
        evaluate_cancellation(plan, "host", 3, BEFORE)


@pytest.mark.parametrize("actor", [None, 1, True, []])
def test_invalid_actor(actor):
    with pytest.raises(ValueError):
        evaluate_cancellation(snapshot(), actor, 3, BEFORE)


def test_validation_messages_do_not_include_private_values():
    with pytest.raises(ValueError) as error:
        snapshot(plan_id={"secret-plan": "private"})
    assert "secret-plan" not in str(error.value)
    assert "private" not in str(error.value)


def test_zero_offset_timezone_is_valid():
    utc = timezone(timedelta(0), "zero-offset")
    plan = snapshot(starts_at=START.astimezone(utc))
    assert evaluate_cancellation(plan, "host", 3, BEFORE.astimezone(utc)).kind is CancellationKind.APPLIED


def test_cancel_effects_and_retry_never_uncancel():
    original = snapshot()
    result = evaluate_cancellation(original, "host", 3, BEFORE)
    current = replace(original, cancelled=result.cancelled, version=original.version + result.version_delta)
    assert current.cancelled is True
    assert current.version == 4
    assert original.cancelled is False
    assert original.version == 3
    assert evaluate_cancellation(current, "host", 3, BEFORE) == rejected(CancellationReason.STALE)
    assert evaluate_cancellation(current, "host", 4, BEFORE) == rejected(CancellationReason.CLOSED)


def test_snapshots_and_applied_and_rejected_outcomes_are_frozen():
    plan = snapshot()
    applied = evaluate_cancellation(plan, "host", 3, BEFORE)
    denied = evaluate_cancellation(plan, "guest", 3, BEFORE)
    for value, field, new_value in [(plan, "cancelled", True), (applied, "version_delta", 99), (denied, "cancelled", False)]:
        with pytest.raises(FrozenInstanceError):
            setattr(value, field, new_value)


@pytest.mark.parametrize("year", [1900, 2100])
def test_evaluation_uses_supplied_time_without_reading_clock(monkeypatch, year):
    import day_backend.domain.plan_cancellation as module

    class ClockType(type):
        def __instancecheck__(cls, value):
            return isinstance(value, datetime)

    class ForbiddenClock(datetime, metaclass=ClockType):
        @classmethod
        def now(cls, *args, **kwargs):
            raise AssertionError("system clock read")

        utcnow = now
        today = now

    plan = snapshot(starts_at=START.replace(year=year))
    at = plan.starts_at - timedelta(microseconds=1)
    monkeypatch.setattr(module, "datetime", ForbiddenClock)
    assert evaluate_cancellation(plan, "host", 3, at).kind is CancellationKind.APPLIED


@pytest.mark.parametrize("status,action", [
    (RequestStatus.PENDING, Action.APPROVE),
    (RequestStatus.PENDING, Action.DECLINE),
    (RequestStatus.PENDING, Action.WITHDRAW),
    (RequestStatus.APPROVED, Action.WITHDRAW),
])
def test_cancellation_closes_every_legal_fresh_s1_transition_without_seat_effect(status, action):
    count = 1 if status is RequestStatus.APPROVED else 0
    original = PlanSnapshot("plan", "host", START, False, 2, count)
    request = RequestSnapshot("plan", "guest", status)
    actor = "guest" if action is Action.WITHDRAW else "host"
    original_values = asdict(original), asdict(request)
    assert transition_request(original, request, actor, action, BEFORE).kind is OutcomeKind.APPLIED
    effect = evaluate_cancellation(snapshot(), "host", 3, BEFORE)
    closed = replace(original, cancelled=effect.cancelled)
    outcome = transition_request(closed, request, actor, action, BEFORE)
    assert outcome.kind is OutcomeKind.REJECTED
    assert outcome.reason is RejectionReason.CLOSED
    assert outcome.new_status is None
    assert outcome.seat_delta == 0
    assert closed.approved_count == count
    assert available_seats(closed) == available_seats(original)
    assert (asdict(original), asdict(request)) == original_values


@pytest.mark.parametrize("status,action", [
    (RequestStatus.APPROVED, Action.APPROVE),
    (RequestStatus.DECLINED, Action.DECLINE),
    (RequestStatus.WITHDRAWN, Action.WITHDRAW),
])
def test_authorized_s1_matching_replays_survive_cancellation(status, action):
    count = 1 if status is RequestStatus.APPROVED else 0
    original = PlanSnapshot("plan", "host", START, False, 2, count)
    request = RequestSnapshot("plan", "guest", status)
    actor = "guest" if action is Action.WITHDRAW else "host"
    effect = evaluate_cancellation(snapshot(), "host", 3, BEFORE)
    closed = replace(original, cancelled=effect.cancelled)
    for plan in [original, closed]:
        outcome = transition_request(plan, request, actor, action, BEFORE)
        assert outcome.kind is OutcomeKind.UNCHANGED
        assert outcome.new_status is None
        assert outcome.reason is None
        assert outcome.seat_delta == 0
    assert closed.approved_count == original.approved_count
    assert request.status is status
