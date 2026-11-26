"""Pure request creation and lifetime uniqueness guard over trusted history.

Evaluates whether a requester may create pending interest given a complete
retained lifetime lookup for that (plan_id, requester_id) pair. Future
persistence must acquire the plan lock, reload authoritative state/lookup,
enforce durable pair uniqueness, and atomically commit the request and version.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum

from day_backend.domain.request_transitions import (
    PlanSnapshot,
    RequestSnapshot,
    RequestStatus,
    available_seats,
)


class CreationKind(Enum):
    APPLIED = "applied"
    REJECTED = "rejected"


class CreationReason(Enum):
    INACCESSIBLE = "inaccessible"
    ALREADY_EXISTS = "already_exists"
    CLOSED = "closed"
    FULL = "full"


def _require_utc(value: datetime) -> None:
    if not isinstance(value, datetime) or value.utcoffset() != timedelta(0):
        raise ValueError("Expected a timezone-aware UTC instant")


@dataclass(frozen=True)
class LifetimeLookup:
    plan_id: str
    requester_id: str
    existing_status: RequestStatus | None

    def __post_init__(self) -> None:
        if not isinstance(self.plan_id, str) or not isinstance(self.requester_id, str):
            raise ValueError("Expected string plan and requester IDs")
        if self.existing_status is not None and not isinstance(
            self.existing_status, RequestStatus
        ):
            raise ValueError("Expected a request status or None")


@dataclass(frozen=True)
class CreationOutcome:
    kind: CreationKind
    request: RequestSnapshot | None = None
    seat_delta: int = 0
    version_delta: int = 0
    reason: CreationReason | None = None


def evaluate_request_creation(
    plan: PlanSnapshot,
    lifetime: LifetimeLookup,
    actor_id: str,
    evaluated_at: datetime,
) -> CreationOutcome:
    """Evaluate request creation without mutation, ID allocation, or clock access.

    Precedence for valid inputs: association/actor -> existing lifetime
    status -> closure -> full. Invalid trusted inputs or incoherent approved
    occupancy raise ValueError without exposing private snapshot values.
    """
    if not isinstance(plan, PlanSnapshot) or not isinstance(lifetime, LifetimeLookup):
        raise ValueError("Expected plan snapshot and lifetime lookup")
    if not isinstance(actor_id, str):
        raise ValueError("Expected a string actor ID")
    _require_utc(evaluated_at)
    if lifetime.existing_status is RequestStatus.APPROVED and plan.approved_count == 0:
        raise ValueError("Approved count must include an existing approved target")

    if (
        lifetime.plan_id != plan.plan_id
        or actor_id != lifetime.requester_id
        or lifetime.requester_id == plan.organizer_id
    ):
        return CreationOutcome(CreationKind.REJECTED, reason=CreationReason.INACCESSIBLE)
    if lifetime.existing_status is not None:
        return CreationOutcome(CreationKind.REJECTED, reason=CreationReason.ALREADY_EXISTS)
    if plan.cancelled or evaluated_at >= plan.starts_at:
        return CreationOutcome(CreationKind.REJECTED, reason=CreationReason.CLOSED)
    if available_seats(plan) == 0:
        return CreationOutcome(CreationKind.REJECTED, reason=CreationReason.FULL)
    return CreationOutcome(
        kind=CreationKind.APPLIED,
        request=RequestSnapshot(
            plan_id=plan.plan_id,
            requester_id=lifetime.requester_id,
            status=RequestStatus.PENDING,
        ),
        seat_delta=0,
        version_delta=1,
    )
