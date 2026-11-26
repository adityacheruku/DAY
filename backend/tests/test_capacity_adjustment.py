"""Acceptance checks for B01-S3 pure versioned capacity adjustment."""

from dataclasses import FrozenInstanceError, asdict, replace
from datetime import datetime, timedelta, timezone

import pytest

from day_backend.domain.capacity_adjustment import (
    CapacityKind,
    CapacityOutcome,
    CapacityReason,
    CapacitySnapshot,
    evaluate_capacity_adjustment,
)
from day_backend.domain.request_transitions import PlanSnapshot


START = datetime(2000, 1, 2, tzinfo=timezone.utc)
BEFORE = START - timedelta(microseconds=1)
AFTER = START + timedelta(microseconds=1)

BAD_VERSIONS = [True, False, 1.0, "1", None, 0, -1]
BAD_CAPACITIES = [True, False, 1.0, "5", None, 0, -1, 11]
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
            "capacity": 4,
            "approved_count": 2,
            **changes,
        }
    )


def make_snapshot(version=3, **plan_changes):
    return CapacitySnapshot(plan=make_plan(**plan_changes), version=version)


def rejected(reason):
    return CapacityOutcome(CapacityKind.REJECTED, reason=reason)


@pytest.mark.parametrize("new_capacity", range(1, 11))
def test_valid_capacities_one_through_ten_when_open_and_above_occupancy(new_capacity):
    initial_capacity = 2 if new_capacity != 2 else 3
    snap = make_snapshot(version=3, capacity=initial_capacity, approved_count=0)
    before = asdict(snap)
    result = evaluate_capacity_adjustment(snap, "host-1", 3, new_capacity, BEFORE)
    assert result == CapacityOutcome(CapacityKind.APPLIED, capacity=new_capacity, version_delta=1)
    assert asdict(snap) == before
    assert evaluate_capacity_adjustment(snap, "host-1", 3, new_capacity, BEFORE) == result


@pytest.mark.parametrize(
    "capacity,approved_count,new_capacity",
    [
        (4, 2, 10),   # grow to max
        (1, 0, 10),   # grow from min to max
        (5, 3, 3),    # shrink exactly to occupancy
        (10, 0, 1),   # shrink to min with zero occupancy
        (4, 1, 1),    # shrink to min at occupancy 1
    ],
)
def test_grow_and_shrink_to_occupancy_succeeds_with_version_delta_one(
    capacity, approved_count, new_capacity
):
    snap = make_snapshot(version=7, capacity=capacity, approved_count=approved_count)
    result = evaluate_capacity_adjustment(snap, "host-1", 7, new_capacity, BEFORE)
    assert result == CapacityOutcome(CapacityKind.APPLIED, capacity=new_capacity, version_delta=1)


@pytest.mark.parametrize(
    "capacity,approved_count,new_capacity",
    [
        (4, 2, 1),
        (10, 10, 9),
        (5, 3, 2),
    ],
)
def test_below_occupancy_rejected_with_zero_effects(capacity, approved_count, new_capacity):
    snap = make_snapshot(capacity=capacity, approved_count=approved_count)
    result = evaluate_capacity_adjustment(snap, "host-1", 3, new_capacity, BEFORE)
    assert result == rejected(CapacityReason.BELOW_OCCUPANCY)
    assert result.capacity is None
    assert result.version_delta == 0


@pytest.mark.parametrize("capacity,approved_count", [(1, 0), (1, 1), (4, 2), (10, 10)])
def test_same_value_open_current_version_returns_unchanged(capacity, approved_count):
    snap = make_snapshot(capacity=capacity, approved_count=approved_count)
    result = evaluate_capacity_adjustment(snap, "host-1", 3, capacity, BEFORE)
    assert result == CapacityOutcome(CapacityKind.UNCHANGED)
    assert result.capacity is None
    assert result.version_delta == 0
    assert result.reason is None


@pytest.mark.parametrize(
    "cancelled,at",
    [(False, START), (False, AFTER), (True, BEFORE), (True, START), (True, AFTER)],
)
@pytest.mark.parametrize("new_capacity", [1, 4, 8])  # below occupancy, same-value, growth
def test_closure_precedes_occupancy_floor_and_same_value(cancelled, at, new_capacity):
    snap = make_snapshot(cancelled=cancelled, capacity=4, approved_count=2)
    result = evaluate_capacity_adjustment(snap, "host-1", 3, new_capacity, at)
    assert result == rejected(CapacityReason.CLOSED)


@pytest.mark.parametrize("expected", [1, 2, 4, 100])
@pytest.mark.parametrize("cancelled", [False, True])
@pytest.mark.parametrize("at", [BEFORE, START, AFTER])
@pytest.mark.parametrize("new_capacity", [1, 4, 8])
def test_stale_precedes_closure_occupancy_and_same_value(expected, cancelled, at, new_capacity):
    snap = make_snapshot(cancelled=cancelled, capacity=4, approved_count=2)
    result = evaluate_capacity_adjustment(snap, "host-1", expected, new_capacity, at)
    assert result == rejected(CapacityReason.STALE)


@pytest.mark.parametrize("expected", [2, 3, 4])
@pytest.mark.parametrize("cancelled", [False, True])
@pytest.mark.parametrize("at", [BEFORE, START, AFTER])
@pytest.mark.parametrize("new_capacity", [1, 4, 8])
def test_unauthorized_actor_uniform_inaccessible_across_all_states(
    expected, cancelled, at, new_capacity
):
    snap = make_snapshot(cancelled=cancelled, capacity=4, approved_count=4)
    result = evaluate_capacity_adjustment(snap, "guest-1", expected, new_capacity, at)
    assert result == rejected(CapacityReason.INACCESSIBLE)
    assert asdict(result) == {
        "kind": CapacityKind.REJECTED,
        "capacity": None,
        "version_delta": 0,
        "reason": CapacityReason.INACCESSIBLE,
    }


def test_applied_retry_semantics_stale_on_old_version_unchanged_on_new_version():
    snap = make_snapshot(version=3, capacity=4, approved_count=2)
    applied = evaluate_capacity_adjustment(snap, "host-1", 3, 6, BEFORE)
    assert applied == CapacityOutcome(CapacityKind.APPLIED, capacity=6, version_delta=1)

    updated = CapacitySnapshot(
        plan=replace(snap.plan, capacity=applied.capacity),
        version=snap.version + applied.version_delta,
    )
    assert evaluate_capacity_adjustment(updated, "host-1", 3, 6, BEFORE) == rejected(
        CapacityReason.STALE
    )
    assert evaluate_capacity_adjustment(updated, "host-1", 4, 6, BEFORE) == CapacityOutcome(
        CapacityKind.UNCHANGED
    )


def test_snapshots_and_outcomes_are_frozen():
    snap = make_snapshot()
    outcome = evaluate_capacity_adjustment(snap, "host-1", 3, 6, BEFORE)
    with pytest.raises(FrozenInstanceError):
        snap.version = 4
    with pytest.raises(FrozenInstanceError):
        outcome.version_delta = 0


@pytest.mark.parametrize("version", BAD_VERSIONS)
def test_invalid_snapshot_version_rejected(version):
    with pytest.raises(ValueError) as exc_info:
        make_snapshot(version=version)
    assert "plan-1" not in str(exc_info.value)
    assert "host-1" not in str(exc_info.value)


@pytest.mark.parametrize("expected", BAD_VERSIONS)
def test_invalid_expected_version_rejected_even_for_unrelated_actor(expected):
    snap = make_snapshot()
    with pytest.raises(ValueError):
        evaluate_capacity_adjustment(snap, "guest-1", expected, 5, BEFORE)


@pytest.mark.parametrize("new_capacity", BAD_CAPACITIES)
def test_invalid_new_capacity_rejected_even_for_unrelated_actor(new_capacity):
    snap = make_snapshot()
    with pytest.raises(ValueError):
        evaluate_capacity_adjustment(snap, "guest-1", 3, new_capacity, BEFORE)


@pytest.mark.parametrize("at", BAD_INSTANTS)
def test_invalid_evaluated_at_rejected_even_for_unrelated_actor(at):
    snap = make_snapshot()
    with pytest.raises(ValueError):
        evaluate_capacity_adjustment(snap, "guest-1", 3, 5, at)


@pytest.mark.parametrize("bad_plan", [None, "plan-1", 123])
def test_invalid_snapshot_plan_rejected(bad_plan):
    with pytest.raises(ValueError):
        CapacitySnapshot(plan=bad_plan, version=1)


@pytest.mark.parametrize("bad_snapshot", [None, "snap", make_plan()])
def test_invalid_snapshot_argument_rejected(bad_snapshot):
    with pytest.raises(ValueError):
        evaluate_capacity_adjustment(bad_snapshot, "host-1", 1, 5, BEFORE)


@pytest.mark.parametrize("bad_actor", [None, 123, True])
def test_invalid_actor_id_rejected(bad_actor):
    snap = make_snapshot()
    with pytest.raises(ValueError):
        evaluate_capacity_adjustment(snap, bad_actor, 3, 5, BEFORE)
