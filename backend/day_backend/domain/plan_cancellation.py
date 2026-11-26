"""Pure versioned cancellation over trusted snapshots, without persistence.

A future coordinator must reload owner/state/version under the plan lock, read
its database wall clock after required locks and atomically apply cancellation,
version and metadata. This evaluator does not authenticate actors or establish
concurrent safety. Cancellation preserves request history and occupancy.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum


class CancellationKind(Enum):
    APPLIED = "applied"
    REJECTED = "rejected"


class CancellationReason(Enum):
    INACCESSIBLE = "inaccessible"
    STALE = "stale"
    CLOSED = "closed"


def _require_utc(value: datetime) -> None:
    if not isinstance(value, datetime) or value.utcoffset() != timedelta(0):
        raise ValueError("Expected a timezone-aware UTC instant")


def _require_version(value: int) -> None:
    if type(value) is not int or value < 1:
        raise ValueError("Expected a positive integer version")


@dataclass(frozen=True)
class CancellationSnapshot:
    plan_id: str
    organizer_id: str
    starts_at: datetime
    cancelled: bool
    version: int

    def __post_init__(self) -> None:
        if not isinstance(self.plan_id, str) or not isinstance(self.organizer_id, str):
            raise ValueError("Expected string plan and organizer IDs")
        _require_utc(self.starts_at)
        if type(self.cancelled) is not bool:
            raise ValueError("Expected a boolean cancelled flag")
        _require_version(self.version)


@dataclass(frozen=True)
class CancellationOutcome:
    kind: CancellationKind
    cancelled: bool | None = None
    version_delta: int = 0
    reason: CancellationReason | None = None


def evaluate_cancellation(
    plan: CancellationSnapshot,
    actor_id: str,
    expected_version: int,
    evaluated_at: datetime,
) -> CancellationOutcome:
    """Return planned effects, checking organizer, version, then closure.

    Invalid trusted inputs raise ValueError. Valid inaccessible inputs all yield
    the same private-free outcome. Cancellation retries never imply success:
    old-version retries are stale; current-version cancelled plans are closed.
    """
    if not isinstance(plan, CancellationSnapshot):
        raise ValueError("Expected a cancellation snapshot")
    if not isinstance(actor_id, str):
        raise ValueError("Expected a string actor ID")
    _require_version(expected_version)
    _require_utc(evaluated_at)

    if actor_id != plan.organizer_id:
        return CancellationOutcome(CancellationKind.REJECTED, reason=CancellationReason.INACCESSIBLE)
    if expected_version != plan.version:
        return CancellationOutcome(CancellationKind.REJECTED, reason=CancellationReason.STALE)
    if plan.cancelled or evaluated_at >= plan.starts_at:
        return CancellationOutcome(CancellationKind.REJECTED, reason=CancellationReason.CLOSED)
    return CancellationOutcome(CancellationKind.APPLIED, cancelled=True, version_delta=1)
