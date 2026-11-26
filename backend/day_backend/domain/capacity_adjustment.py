"""Pure versioned capacity adjustment over trusted snapshots, without persistence.

A future coordinator must acquire the plan lock, reload owner/state/version and
fresh approved occupancy, read database wall clock after required locks, and
atomically apply capacity, version, and metadata. Resize preserves request
states, occupancy count, and seat allocation with no automatic promotion.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum

from day_backend.domain.request_transitions import PlanSnapshot


class CapacityKind(Enum):
    APPLIED = "applied"
    UNCHANGED = "unchanged"
    REJECTED = "rejected"


class CapacityReason(Enum):
    INACCESSIBLE = "inaccessible"
    STALE = "stale"
    CLOSED = "closed"
    BELOW_OCCUPANCY = "below_occupancy"


def _require_utc(value: datetime) -> None:
    if not isinstance(value, datetime) or value.utcoffset() != timedelta(0):
        raise ValueError("Expected a timezone-aware UTC instant")


def _require_version(value: int) -> None:
    if type(value) is not int or value < 1:
        raise ValueError("Expected a positive integer version")


def _require_capacity(value: int) -> None:
    if type(value) is not int or not 1 <= value <= 10:
        raise ValueError("Capacity must be an integer from 1 through 10")


@dataclass(frozen=True)
class CapacitySnapshot:
    plan: PlanSnapshot
    version: int

    def __post_init__(self) -> None:
        if not isinstance(self.plan, PlanSnapshot):
            raise ValueError("Expected a plan snapshot")
        _require_version(self.version)


@dataclass(frozen=True)
class CapacityOutcome:
    kind: CapacityKind
    capacity: int | None = None
    version_delta: int = 0
    reason: CapacityReason | None = None


def evaluate_capacity_adjustment(
    snapshot: CapacitySnapshot,
    actor_id: str,
    expected_version: int,
    new_capacity: int,
    evaluated_at: datetime,
) -> CapacityOutcome:
    """Return planned capacity effects without mutation or clock access.

    Precedence for valid inputs: organizer -> version -> closure ->
    occupancy floor -> same-value check. Invalid trusted inputs raise
    ValueError without exposing private snapshot values.
    """
    if not isinstance(snapshot, CapacitySnapshot):
        raise ValueError("Expected a capacity snapshot")
    if not isinstance(actor_id, str):
        raise ValueError("Expected a string actor ID")
    _require_version(expected_version)
    _require_capacity(new_capacity)
    _require_utc(evaluated_at)

    plan = snapshot.plan
    if actor_id != plan.organizer_id:
        return CapacityOutcome(CapacityKind.REJECTED, reason=CapacityReason.INACCESSIBLE)
    if expected_version != snapshot.version:
        return CapacityOutcome(CapacityKind.REJECTED, reason=CapacityReason.STALE)
    if plan.cancelled or evaluated_at >= plan.starts_at:
        return CapacityOutcome(CapacityKind.REJECTED, reason=CapacityReason.CLOSED)
    if new_capacity < plan.approved_count:
        return CapacityOutcome(CapacityKind.REJECTED, reason=CapacityReason.BELOW_OCCUPANCY)
    if new_capacity == plan.capacity:
        return CapacityOutcome(CapacityKind.UNCHANGED)
    return CapacityOutcome(CapacityKind.APPLIED, capacity=new_capacity, version_delta=1)
