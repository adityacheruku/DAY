"""Pure existing-request decisions over coherent, trusted snapshots.

The caller must include an approved target in ``approved_count``. A future
write coordinator must obtain fresh snapshots under the plan/request locks and
atomically apply the returned status and seat effect. This module neither
persists changes nor establishes concurrent safety or lifetime uniqueness.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum


class RequestStatus(Enum):
    PENDING = "pending"
    APPROVED = "approved"
    DECLINED = "declined"
    WITHDRAWN = "withdrawn"


class Action(Enum):
    APPROVE = "approve"
    DECLINE = "decline"
    WITHDRAW = "withdraw"


class OutcomeKind(Enum):
    APPLIED = "applied"
    UNCHANGED = "unchanged"
    REJECTED = "rejected"


class RejectionReason(Enum):
    INACCESSIBLE = "inaccessible"
    CLOSED = "closed"
    INVALID_TRANSITION = "invalid_transition"
    FULL = "full"


def _require_utc(value: datetime) -> None:
    if not isinstance(value, datetime) or value.utcoffset() != timedelta(0):
        raise ValueError("Expected a timezone-aware UTC instant")


@dataclass(frozen=True)
class PlanSnapshot:
    plan_id: str
    organizer_id: str
    starts_at: datetime
    cancelled: bool
    capacity: int
    approved_count: int

    def __post_init__(self) -> None:
        if not isinstance(self.plan_id, str) or not isinstance(self.organizer_id, str):
            raise ValueError("Expected string plan and organizer IDs")
        _require_utc(self.starts_at)
        if type(self.cancelled) is not bool:
            raise ValueError("Expected a boolean cancelled flag")
        if type(self.capacity) is not int or not 1 <= self.capacity <= 10:
            raise ValueError("Capacity must be an integer from 1 through 10")
        if type(self.approved_count) is not int or not 0 <= self.approved_count <= self.capacity:
            raise ValueError("Approved count must be an integer within capacity")


@dataclass(frozen=True)
class RequestSnapshot:
    plan_id: str
    requester_id: str
    status: RequestStatus

    def __post_init__(self) -> None:
        if not isinstance(self.plan_id, str) or not isinstance(self.requester_id, str):
            raise ValueError("Expected string plan and requester IDs")
        if not isinstance(self.status, RequestStatus):
            raise ValueError("Expected a request status")


@dataclass(frozen=True)
class TransitionOutcome:
    kind: OutcomeKind
    new_status: RequestStatus | None = None
    seat_delta: int = 0
    reason: RejectionReason | None = None


def available_seats(plan: PlanSnapshot) -> int:
    """Compute availability; callers must enforce plan-summary read permission."""
    if not isinstance(plan, PlanSnapshot):
        raise ValueError("Expected a plan snapshot")
    return plan.capacity - plan.approved_count


def transition_request(
    plan: PlanSnapshot,
    request: RequestSnapshot,
    actor_id: str,
    action: Action,
    evaluated_at: datetime,
) -> TransitionOutcome:
    """Evaluate one authorized transition without mutation or clock access.

    Invalid trusted snapshots raise ValueError. Valid but inaccessible requests
    yield the same payload regardless of their status, closure or occupancy.
    Replays refer to the current status; an old approval cannot undo withdrawal.
    """
    if not isinstance(plan, PlanSnapshot) or not isinstance(request, RequestSnapshot):
        raise ValueError("Expected plan and request snapshots")
    if not isinstance(actor_id, str) or not isinstance(action, Action):
        raise ValueError("Expected an actor ID and action")
    _require_utc(evaluated_at)
    if request.requester_id == plan.organizer_id:
        raise ValueError("The organizer cannot be a target requester")
    if request.status is RequestStatus.APPROVED and plan.approved_count == 0:
        raise ValueError("Approved count must include the approved target")

    expected_actor = request.requester_id if action is Action.WITHDRAW else plan.organizer_id
    if request.plan_id != plan.plan_id or actor_id != expected_actor:
        return TransitionOutcome(OutcomeKind.REJECTED, reason=RejectionReason.INACCESSIBLE)

    target_status = {
        Action.APPROVE: RequestStatus.APPROVED,
        Action.DECLINE: RequestStatus.DECLINED,
        Action.WITHDRAW: RequestStatus.WITHDRAWN,
    }[action]
    if request.status is target_status:
        return TransitionOutcome(OutcomeKind.UNCHANGED)
    if plan.cancelled or evaluated_at >= plan.starts_at:
        return TransitionOutcome(OutcomeKind.REJECTED, reason=RejectionReason.CLOSED)

    if request.status is RequestStatus.PENDING:
        if action is Action.APPROVE:
            if available_seats(plan) == 0:
                return TransitionOutcome(OutcomeKind.REJECTED, reason=RejectionReason.FULL)
            return TransitionOutcome(OutcomeKind.APPLIED, target_status, 1)
        return TransitionOutcome(OutcomeKind.APPLIED, target_status)
    if request.status is RequestStatus.APPROVED and action is Action.WITHDRAW:
        return TransitionOutcome(OutcomeKind.APPLIED, target_status, -1)
    return TransitionOutcome(OutcomeKind.REJECTED, reason=RejectionReason.INVALID_TRANSITION)
