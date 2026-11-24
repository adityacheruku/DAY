"""Acceptance checks for the pure B01-S1 rules; no concurrent-write claim."""

from dataclasses import FrozenInstanceError, asdict, replace
from datetime import datetime, timedelta, timezone

import pytest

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

UTC = timezone.utc
START = datetime(2001, 1, 1, 12, tzinfo=UTC)
BEFORE = START - timedelta(microseconds=1)
PLAN = PlanSnapshot("plan-a", "host", START, False, 2, 0)
REQUEST = RequestSnapshot("plan-a", "guest", RequestStatus.PENDING)


def decide(plan=PLAN, request=REQUEST, action=Action.APPROVE, at=BEFORE, actor=None):
    if actor is None:
        actor = "guest" if action is Action.WITHDRAW else "host"
    return transition_request(plan, request, actor, action, at)


def assert_no_effect(result, kind, reason=None):
    assert result.kind is kind
    assert result.new_status is None
    assert result.seat_delta == 0
    assert result.reason is reason


@pytest.mark.parametrize("capacity", [1, 10])
@pytest.mark.parametrize("full", [False, True])
def test_capacity_limits_and_availability(capacity, full):
    plan = replace(PLAN, capacity=capacity, approved_count=capacity if full else 0)
    assert available_seats(plan) == (0 if full else capacity)


@pytest.mark.parametrize("field,value", [
    ("capacity", 0), ("capacity", 11), ("capacity", -1),
    ("capacity", True), ("capacity", False), ("capacity", 2.0),
    ("capacity", "2"), ("capacity", None),
    ("approved_count", -1), ("approved_count", 3),
    ("approved_count", True), ("approved_count", False),
    ("approved_count", 1.0), ("approved_count", "1"), ("approved_count", None),
])
def test_invalid_capacity_and_occupancy(field, value):
    # Include construction so validation may occur at either public boundary.
    with pytest.raises(ValueError):
        available_seats(replace(PLAN, **{field: value}))
    with pytest.raises(ValueError):
        decide(plan=replace(PLAN, **{field: value}))


@pytest.mark.parametrize("status", list(RequestStatus))
def test_organizer_cannot_be_target_requester(status):
    with pytest.raises(ValueError):
        decide(plan=replace(PLAN, approved_count=1),
               request=replace(REQUEST, requester_id="host", status=status))


def test_approved_target_requires_occupancy():
    with pytest.raises(ValueError):
        decide(request=replace(REQUEST, status=RequestStatus.APPROVED))


@pytest.mark.parametrize("invalid_time", [
    START.replace(tzinfo=None),
    START.astimezone(timezone(timedelta(hours=1))),
    START.astimezone(timezone(timedelta(hours=-5))),
    None,
    "2001-01-01T12:00:00Z",
])
def test_utc_instants_required(invalid_time):
    with pytest.raises(ValueError):
        available_seats(replace(PLAN, starts_at=invalid_time))
    with pytest.raises(ValueError):
        decide(at=invalid_time)


@pytest.mark.parametrize("status,action,new_status,delta", [
    (RequestStatus.PENDING, Action.APPROVE, RequestStatus.APPROVED, 1),
    (RequestStatus.PENDING, Action.DECLINE, RequestStatus.DECLINED, 0),
    (RequestStatus.PENDING, Action.WITHDRAW, RequestStatus.WITHDRAWN, 0),
    (RequestStatus.APPROVED, Action.WITHDRAW, RequestStatus.WITHDRAWN, -1),
])
def test_legal_changes_immediately_before_start(status, action, new_status, delta):
    plan = replace(PLAN, approved_count=1 if status is RequestStatus.APPROVED else 0)
    result = decide(plan, replace(REQUEST, status=status), action)
    assert result.kind is OutcomeKind.APPLIED
    assert result.new_status is new_status
    assert result.seat_delta == delta
    assert result.reason is None


@pytest.mark.parametrize("action", [Action.DECLINE, Action.WITHDRAW])
def test_pending_nonapproval_allowed_while_full(action):
    result = decide(replace(PLAN, approved_count=2), action=action)
    assert result.kind is OutcomeKind.APPLIED
    assert result.seat_delta == 0


def test_last_seat_blocks_second_approval_without_mutating_pending_request():
    plan = replace(PLAN, capacity=1)
    first = decide(plan)
    assert first.kind is OutcomeKind.APPLIED
    updated_plan = replace(plan, approved_count=plan.approved_count + first.seat_delta)
    second_request = replace(REQUEST, requester_id="other-guest")
    second = decide(updated_plan, second_request)
    assert_no_effect(second, OutcomeKind.REJECTED, RejectionReason.FULL)
    assert second_request.status is RequestStatus.PENDING
    assert available_seats(updated_plan) == 0


def test_withdrawal_releases_only_target_and_requires_explicit_next_approval():
    full = replace(PLAN, capacity=1, approved_count=1)
    approved = replace(REQUEST, status=RequestStatus.APPROVED)
    waiting = replace(REQUEST, requester_id="waiting-guest")
    result = decide(full, approved, Action.WITHDRAW)
    assert result.kind is OutcomeKind.APPLIED
    assert result.new_status is RequestStatus.WITHDRAWN
    assert result.seat_delta == -1
    open_plan = replace(full, approved_count=full.approved_count + result.seat_delta)
    assert available_seats(open_plan) == 1
    assert waiting.status is RequestStatus.PENDING
    assert decide(open_plan, waiting).kind is OutcomeKind.APPLIED


@pytest.mark.parametrize("status,action", [
    (RequestStatus.APPROVED, Action.DECLINE),
    (RequestStatus.DECLINED, Action.APPROVE),
    (RequestStatus.DECLINED, Action.WITHDRAW),
    (RequestStatus.WITHDRAWN, Action.APPROVE),
    (RequestStatus.WITHDRAWN, Action.DECLINE),
])
def test_invalid_transitions_and_terminal_states(status, action):
    assert_no_effect(decide(replace(PLAN, approved_count=1),
                            replace(REQUEST, status=status), action),
                     OutcomeKind.REJECTED, RejectionReason.INVALID_TRANSITION)


@pytest.mark.parametrize("status,action", [
    (RequestStatus.PENDING, Action.APPROVE),
    (RequestStatus.PENDING, Action.DECLINE),
    (RequestStatus.PENDING, Action.WITHDRAW),
    (RequestStatus.APPROVED, Action.WITHDRAW),
])
@pytest.mark.parametrize("cancelled,at", [
    (True, BEFORE), (False, START), (False, START + timedelta(microseconds=1)),
])
def test_closure_rejects_each_fresh_action(status, action, cancelled, at):
    plan = replace(PLAN, approved_count=1, cancelled=cancelled)
    assert_no_effect(decide(plan, replace(REQUEST, status=status), action, at),
                     OutcomeKind.REJECTED, RejectionReason.CLOSED)


@pytest.mark.parametrize("status,action", [
    (RequestStatus.APPROVED, Action.APPROVE),
    (RequestStatus.DECLINED, Action.DECLINE),
    (RequestStatus.WITHDRAWN, Action.WITHDRAW),
])
@pytest.mark.parametrize("cancelled,at", [
    (False, BEFORE), (True, BEFORE), (False, START),
    (False, START + timedelta(days=1)), (True, START + timedelta(days=1)),
])
def test_authorized_matching_replay_has_no_effect_even_after_closure(status, action, cancelled, at):
    plan = replace(PLAN, approved_count=1, cancelled=cancelled)
    assert_no_effect(decide(plan, replace(REQUEST, status=status), action, at),
                     OutcomeKind.UNCHANGED)


@pytest.mark.parametrize("status", list(RequestStatus))
@pytest.mark.parametrize("action", list(Action))
@pytest.mark.parametrize("closed", [False, True])
def test_wrong_actor_precedes_replay_capacity_closure_and_transition(status, action, closed):
    plan = replace(PLAN, capacity=1, approved_count=1, cancelled=closed)
    request = replace(REQUEST, status=status)
    unauthorized = ["stranger", "host"] if action is Action.WITHDRAW else ["guest", "stranger"]
    for actor in unauthorized:
        result = decide(plan, request, action, actor=actor)
        assert_no_effect(result, OutcomeKind.REJECTED, RejectionReason.INACCESSIBLE)
        assert set(asdict(result)) == {"kind", "new_status", "seat_delta", "reason"}


@pytest.mark.parametrize("status", list(RequestStatus))
@pytest.mark.parametrize("action", list(Action))
@pytest.mark.parametrize("closed", [False, True])
def test_wrong_plan_is_same_inaccessible_result_as_wrong_actor(status, action, closed):
    plan = replace(PLAN, capacity=1, approved_count=1, cancelled=closed)
    request = replace(REQUEST, status=status)
    wrong_plan = decide(plan, replace(request, plan_id="other-plan"), action)
    wrong_actor = decide(plan, request, action, actor="stranger")
    assert wrong_plan == wrong_actor
    assert_no_effect(wrong_plan, OutcomeKind.REJECTED, RejectionReason.INACCESSIBLE)


def test_old_approval_cannot_restore_withdrawn_request():
    approved_result = decide()
    approved = replace(REQUEST, status=approved_result.new_status)
    occupied = replace(PLAN, approved_count=approved_result.seat_delta)
    withdrawal = decide(occupied, approved, Action.WITHDRAW)
    withdrawn = replace(approved, status=withdrawal.new_status)
    released = replace(occupied, approved_count=occupied.approved_count + withdrawal.seat_delta)
    assert_no_effect(decide(released, withdrawn), OutcomeKind.REJECTED,
                     RejectionReason.INVALID_TRANSITION)
    assert released.approved_count == 0
    assert withdrawn.status is RequestStatus.WITHDRAWN


def test_inputs_and_outcomes_are_immutable_and_evaluation_is_repeatable():
    before = (asdict(PLAN), asdict(REQUEST))
    result = decide()
    assert result == decide()
    assert (asdict(PLAN), asdict(REQUEST)) == before
    for instance, field, value in [
        (PLAN, "approved_count", 1), (REQUEST, "status", RequestStatus.APPROVED),
        (result, "seat_delta", 9),
    ]:
        with pytest.raises(FrozenInstanceError):
            setattr(instance, field, value)
    # Both supplied instants are historical; wall-clock use would reject BEFORE.
    assert result.kind is OutcomeKind.APPLIED
    assert_no_effect(decide(at=START), OutcomeKind.REJECTED, RejectionReason.CLOSED)
