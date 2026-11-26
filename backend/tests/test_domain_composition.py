"""Pure-domain composition tests across S1, S2, S3, and S4.

Returned outcomes are explicitly applied into fresh immutable snapshots in
test code. S1 has no version field; any S1 version advance in these scenarios
is a test-only future-coordinator simulation, not a verified S1 output.
"""

from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from day_backend.domain.capacity_adjustment import (
    CapacityKind,
    CapacityReason,
    CapacitySnapshot,
    evaluate_capacity_adjustment,
)
from day_backend.domain.plan_cancellation import (
    CancellationKind,
    CancellationReason,
    CancellationSnapshot,
    evaluate_cancellation,
)
from day_backend.domain.request_creation import (
    CreationKind,
    CreationReason,
    LifetimeLookup,
    evaluate_request_creation,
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


def _apply_s1(plan: PlanSnapshot, request: RequestSnapshot, outcome):
    assert outcome.kind is OutcomeKind.APPLIED
    return (
        replace(plan, approved_count=plan.approved_count + outcome.seat_delta),
        replace(request, status=outcome.new_status),
    )


def test_full_lifecycle_creation_approval_full_decline_and_still_pending_branches():
    plan = PlanSnapshot("plan-1", "host-1", START, cancelled=False, capacity=1, approved_count=0)
    version = 1

    # Two different pending creations consume zero seats and advance version by +1 each.
    c1 = evaluate_request_creation(
        plan, LifetimeLookup("plan-1", "guest-1", None), "guest-1", BEFORE
    )
    assert c1.kind is CreationKind.APPLIED
    assert c1.seat_delta == 0
    assert c1.version_delta == 1
    req1 = c1.request
    version += c1.version_delta

    c2 = evaluate_request_creation(
        plan, LifetimeLookup("plan-1", "guest-2", None), "guest-2", BEFORE
    )
    assert c2.kind is CreationKind.APPLIED
    assert c2.seat_delta == 0
    assert c2.version_delta == 1
    req2 = c2.request
    version += c2.version_delta
    assert available_seats(plan) == 1

    # First approval fills the last seat (test-only coordinator version advance +1).
    approve1 = transition_request(plan, req1, "host-1", Action.APPROVE, BEFORE)
    plan, req1 = _apply_s1(plan, req1, approve1)
    version += 1
    assert plan.approved_count == 1
    assert available_seats(plan) == 0

    # Third creation and second approval both fail FULL with zero effects.
    c3 = evaluate_request_creation(
        plan, LifetimeLookup("plan-1", "guest-3", None), "guest-3", BEFORE
    )
    assert c3.kind is CreationKind.REJECTED
    assert c3.reason is CreationReason.FULL
    assert c3.seat_delta == 0
    assert c3.version_delta == 0

    approve2_full = transition_request(plan, req2, "host-1", Action.APPROVE, BEFORE)
    assert approve2_full.kind is OutcomeKind.REJECTED
    assert approve2_full.reason is RejectionReason.FULL
    assert approve2_full.seat_delta == 0

    # Branch A: declining existing pending stays legal while full; re-creation fails.
    decline2 = transition_request(plan, req2, "host-1", Action.DECLINE, BEFORE)
    plan_declined, req2_declined = _apply_s1(plan, req2, decline2)
    assert plan_declined.approved_count == 1
    recreate_declined = evaluate_request_creation(
        plan_declined,
        LifetimeLookup("plan-1", "guest-2", req2_declined.status),
        "guest-2",
        BEFORE,
    )
    assert recreate_declined.kind is CreationKind.REJECTED
    assert recreate_declined.reason is CreationReason.ALREADY_EXISTS

    # Branch B: approved withdrawal releases one seat with no automatic promotion.
    withdraw1 = transition_request(plan, req1, "guest-1", Action.WITHDRAW, BEFORE)
    plan_after_withdraw, req1_withdrawn = _apply_s1(plan, req1, withdraw1)
    assert plan_after_withdraw.approved_count == 0
    assert available_seats(plan_after_withdraw) == 1
    assert req2.status is RequestStatus.PENDING  # still pending, no auto-promotion

    # Old approval replay and re-creation of withdrawn requester both fail.
    approve_withdrawn = transition_request(
        plan_after_withdraw, req1_withdrawn, "host-1", Action.APPROVE, BEFORE
    )
    assert approve_withdrawn.kind is OutcomeKind.REJECTED
    assert approve_withdrawn.reason is RejectionReason.INVALID_TRANSITION
    recreate_withdrawn = evaluate_request_creation(
        plan_after_withdraw,
        LifetimeLookup("plan-1", "guest-1", req1_withdrawn.status),
        "guest-1",
        BEFORE,
    )
    assert recreate_withdrawn.kind is CreationKind.REJECTED
    assert recreate_withdrawn.reason is CreationReason.ALREADY_EXISTS

    # Still-pending guest-2 requires explicit approval after seat release.
    approve2_after_release = transition_request(
        plan_after_withdraw, req2, "host-1", Action.APPROVE, BEFORE
    )
    plan_final, req2_approved = _apply_s1(plan_after_withdraw, req2, approve2_after_release)
    assert plan_final.approved_count == 1
    assert req2_approved.status is RequestStatus.APPROVED


def test_resize_below_occupancy_unchanged_stale_and_cancellation_composition():
    plan = PlanSnapshot("plan-2", "host-1", START, cancelled=False, capacity=2, approved_count=2)
    version = 2
    req_approved = RequestSnapshot("plan-2", "guest-1", RequestStatus.APPROVED)
    req_pending = RequestSnapshot("plan-2", "guest-3", RequestStatus.PENDING)

    # Grow capacity from 2 to 4.
    grow = evaluate_capacity_adjustment(CapacitySnapshot(plan, version), "host-1", version, 4, BEFORE)
    assert grow.kind is CapacityKind.APPLIED
    assert grow.capacity == 4
    assert grow.version_delta == 1
    plan = replace(plan, capacity=grow.capacity)
    version += grow.version_delta

    # Shrink to occupancy (2) succeeds.
    shrink_ok = evaluate_capacity_adjustment(
        CapacitySnapshot(plan, version), "host-1", version, 2, BEFORE
    )
    assert shrink_ok.kind is CapacityKind.APPLIED
    assert shrink_ok.capacity == 2
    assert shrink_ok.version_delta == 1
    plan = replace(plan, capacity=shrink_ok.capacity)
    version += shrink_ok.version_delta

    # Below-occupancy with approved_count >= 2 and valid new_capacity=1 rejects.
    below = evaluate_capacity_adjustment(
        CapacitySnapshot(plan, version), "host-1", version, 1, BEFORE
    )
    assert below.kind is CapacityKind.REJECTED
    assert below.reason is CapacityReason.BELOW_OCCUPANCY
    assert below.capacity is None
    assert below.version_delta == 0

    # Unchanged and stale resizes have zero effect.
    unchanged = evaluate_capacity_adjustment(
        CapacitySnapshot(plan, version), "host-1", version, 2, BEFORE
    )
    assert unchanged.kind is CapacityKind.UNCHANGED
    assert unchanged.version_delta == 0

    stale = evaluate_capacity_adjustment(
        CapacitySnapshot(plan, version), "host-1", version - 1, 3, BEFORE
    )
    assert stale.kind is CapacityKind.REJECTED
    assert stale.reason is CapacityReason.STALE
    assert stale.version_delta == 0

    # Cancel at current version without changing count/history.
    cancel = evaluate_cancellation(
        CancellationSnapshot("plan-2", "host-1", START, cancelled=False, version=version),
        "host-1",
        version,
        BEFORE,
    )
    assert cancel.kind is CancellationKind.APPLIED
    assert cancel.cancelled is True
    assert cancel.version_delta == 1
    plan_cancelled = replace(plan, cancelled=True)
    version += cancel.version_delta
    assert plan_cancelled.approved_count == 2

    # Fresh creation (no lifetime history), decision, withdrawal, and resize fail CLOSED.
    fresh_create = evaluate_request_creation(
        plan_cancelled, LifetimeLookup("plan-2", "guest-4", None), "guest-4", BEFORE
    )
    assert fresh_create.kind is CreationKind.REJECTED
    assert fresh_create.reason is CreationReason.CLOSED

    fresh_approve = transition_request(plan_cancelled, req_pending, "host-1", Action.APPROVE, BEFORE)
    assert fresh_approve.kind is OutcomeKind.REJECTED
    assert fresh_approve.reason is RejectionReason.CLOSED

    fresh_withdraw = transition_request(
        plan_cancelled, req_approved, "guest-1", Action.WITHDRAW, BEFORE
    )
    assert fresh_withdraw.kind is OutcomeKind.REJECTED
    assert fresh_withdraw.reason is RejectionReason.CLOSED

    fresh_resize = evaluate_capacity_adjustment(
        CapacitySnapshot(plan_cancelled, version), "host-1", version, 3, BEFORE
    )
    assert fresh_resize.kind is CapacityKind.REJECTED
    assert fresh_resize.reason is CapacityReason.CLOSED

    # Authorized matching S1 request replay remains UNCHANGED.
    replay_approved = transition_request(
        plan_cancelled, req_approved, "host-1", Action.APPROVE, BEFORE
    )
    assert replay_approved.kind is OutcomeKind.UNCHANGED
    assert replay_approved.seat_delta == 0


@pytest.mark.parametrize("at,expected_open", [(BEFORE, True), (START, False), (AFTER, False)])
def test_cutoff_boundary_across_all_evaluators(at, expected_open):
    plan = PlanSnapshot("plan-3", "host-1", START, cancelled=False, capacity=3, approved_count=1)
    req_pending = RequestSnapshot("plan-3", "guest-2", RequestStatus.PENDING)
    version = 1

    c_out = evaluate_request_creation(
        plan, LifetimeLookup("plan-3", "guest-3", None), "guest-3", at
    )
    s1_out = transition_request(plan, req_pending, "host-1", Action.APPROVE, at)
    s3_out = evaluate_capacity_adjustment(CapacitySnapshot(plan, version), "host-1", version, 4, at)
    s2_out = evaluate_cancellation(
        CancellationSnapshot("plan-3", "host-1", START, cancelled=False, version=version),
        "host-1",
        version,
        at,
    )

    if expected_open:
        assert c_out.kind is CreationKind.APPLIED
        assert s1_out.kind is OutcomeKind.APPLIED
        assert s3_out.kind is CapacityKind.APPLIED
        assert s2_out.kind is CancellationKind.APPLIED
    else:
        assert c_out.kind is CreationKind.REJECTED and c_out.reason is CreationReason.CLOSED
        assert s1_out.kind is OutcomeKind.REJECTED and s1_out.reason is RejectionReason.CLOSED
        assert s3_out.kind is CapacityKind.REJECTED and s3_out.reason is CapacityReason.CLOSED
        assert s2_out.kind is CancellationKind.REJECTED and s2_out.reason is CancellationReason.CLOSED
