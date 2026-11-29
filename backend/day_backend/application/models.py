"""Immutable DTOs, status enums, and input validators for B01 services."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum

from day_backend.domain.request_transitions import RequestStatus


MAX_IDENTIFIER_LENGTH = 128


class MutationOutcome(Enum):
    APPLIED = "applied"
    UNCHANGED = "unchanged"
    REJECTED = "rejected"
    CONTENTION = "contention"
    UNKNOWN = "unknown"


class MutationReason(Enum):
    NOT_FOUND = "not_found"
    INACCESSIBLE = "inaccessible"
    ALREADY_EXISTS = "already_exists"
    CLOSED = "closed"
    FULL = "full"
    INVALID_TRANSITION = "invalid_transition"
    STALE = "stale"
    BELOW_OCCUPANCY = "below_occupancy"
    LOCK_TIMEOUT = "lock_timeout"
    DATABASE_CONTENTION = "database_contention"
    COMMIT_UNCERTAIN = "commit_uncertain"
    PERSISTENCE_UNAVAILABLE = "persistence_unavailable"


class DecisionAction(Enum):
    APPROVE = "approve"
    DECLINE = "decline"


class ReadOutcome(Enum):
    FOUND = "found"
    NOT_FOUND = "not_found"
    INACCESSIBLE = "inaccessible"
    CONTENTION = "contention"


class DerivedPlanStatus(Enum):
    UPCOMING = "upcoming"
    PAST = "past"
    CANCELLED = "cancelled"


def require_identifier(value: str, label: str = "identifier") -> str:
    """Validate an opaque non-empty, trimmed string identifier."""
    if not isinstance(value, str):
        raise ValueError(f"Expected a string {label}")
    if not value or value.strip() != value or len(value) > MAX_IDENTIFIER_LENGTH:
        raise ValueError(f"Invalid {label}")
    return value


def require_utc(value: datetime, label: str = "timestamp") -> datetime:
    """Validate a timezone-aware zero-offset UTC instant."""
    if not isinstance(value, datetime) or value.utcoffset() != timedelta(0):
        raise ValueError(f"Expected a timezone-aware UTC {label}")
    return value


def require_version(value: int) -> int:
    """Validate a positive integer plan version (excluding bool)."""
    if type(value) is not int or value < 1:
        raise ValueError("Expected a positive integer version")
    return value


def require_capacity(value: int) -> int:
    """Validate guest capacity 1..10 inclusive (excluding bool)."""
    if type(value) is not int or not 1 <= value <= 10:
        raise ValueError("Capacity must be an integer from 1 through 10")
    return value


def derive_plan_status(*, cancelled: bool, starts_at: datetime, evaluated_at: datetime) -> DerivedPlanStatus:
    """Compute derived lifecycle state; cancelled takes precedence over past."""
    require_utc(starts_at, "starts_at")
    require_utc(evaluated_at, "evaluated_at")
    if cancelled:
        return DerivedPlanStatus.CANCELLED
    if evaluated_at >= starts_at:
        return DerivedPlanStatus.PAST
    return DerivedPlanStatus.UPCOMING


@dataclass(frozen=True)
class StoredPlan:
    plan_id: str
    organizer_id: str
    movie_id: str
    theatre_id: str
    theatre_timezone: str
    starts_at: datetime
    capacity: int
    cancelled: bool
    cancelled_at: datetime | None
    version: int
    created_at: datetime
    updated_at: datetime

    def __post_init__(self) -> None:
        require_identifier(self.plan_id, "plan_id")
        require_identifier(self.organizer_id, "organizer_id")
        require_identifier(self.movie_id, "movie_id")
        require_identifier(self.theatre_id, "theatre_id")
        require_identifier(self.theatre_timezone, "theatre_timezone")
        require_utc(self.starts_at, "starts_at")
        require_capacity(self.capacity)
        if type(self.cancelled) is not bool:
            raise ValueError("Expected boolean cancelled flag")
        if self.cancelled and self.cancelled_at is None:
            raise ValueError("Cancelled plans require cancelled_at")
        if not self.cancelled and self.cancelled_at is not None:
            raise ValueError("Active plans cannot carry cancelled_at")
        if self.cancelled_at is not None:
            require_utc(self.cancelled_at, "cancelled_at")
        require_version(self.version)
        require_utc(self.created_at, "created_at")
        require_utc(self.updated_at, "updated_at")


@dataclass(frozen=True)
class StoredRequest:
    request_id: str
    plan_id: str
    requester_id: str
    status: RequestStatus
    decided_at: datetime | None
    withdrawn_at: datetime | None
    created_at: datetime
    updated_at: datetime

    def __post_init__(self) -> None:
        require_identifier(self.request_id, "request_id")
        require_identifier(self.plan_id, "plan_id")
        require_identifier(self.requester_id, "requester_id")
        if not isinstance(self.status, RequestStatus):
            raise ValueError("Expected RequestStatus")
        if self.decided_at is not None:
            require_utc(self.decided_at, "decided_at")
        if self.withdrawn_at is not None:
            require_utc(self.withdrawn_at, "withdrawn_at")
        require_utc(self.created_at, "created_at")
        require_utc(self.updated_at, "updated_at")


@dataclass(frozen=True)
class PlanView:
    plan_id: str
    capacity: int
    approved_count: int
    available_seats: int
    derived_status: DerivedPlanStatus
    cancelled: bool
    cancelled_at: datetime | None
    starts_at: datetime
    version: int
    updated_at: datetime


@dataclass(frozen=True)
class RequestView:
    request_id: str
    plan_id: str
    requester_id: str
    status: RequestStatus
    decided_at: datetime | None
    withdrawn_at: datetime | None
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_stored(cls, stored: StoredRequest) -> RequestView:
        return cls(
            request_id=stored.request_id,
            plan_id=stored.plan_id,
            requester_id=stored.requester_id,
            status=stored.status,
            decided_at=stored.decided_at,
            withdrawn_at=stored.withdrawn_at,
            created_at=stored.created_at,
            updated_at=stored.updated_at,
        )


@dataclass(frozen=True)
class CreateInterestResult:
    outcome: MutationOutcome
    reason: MutationReason | None = None
    request: RequestView | None = None
    plan_version: int | None = None
    approved_count: int | None = None
    available_seats: int | None = None


@dataclass(frozen=True)
class RequestTransitionResult:
    outcome: MutationOutcome
    reason: MutationReason | None = None
    request: RequestView | None = None
    plan_version: int | None = None
    approved_count: int | None = None
    available_seats: int | None = None


@dataclass(frozen=True)
class ResizeCapacityResult:
    outcome: MutationOutcome
    reason: MutationReason | None = None
    capacity: int | None = None
    plan_version: int | None = None
    approved_count: int | None = None
    available_seats: int | None = None
    updated_at: datetime | None = None


@dataclass(frozen=True)
class CancelPlanResult:
    outcome: MutationOutcome
    reason: MutationReason | None = None
    cancelled: bool | None = None
    cancelled_at: datetime | None = None
    plan_version: int | None = None
    updated_at: datetime | None = None


@dataclass(frozen=True)
class RequesterStatusResult:
    outcome: ReadOutcome
    reason: MutationReason | None = None
    plan: PlanView | None = None
    request: RequestView | None = None


@dataclass(frozen=True)
class OrganizerRequestsResult:
    outcome: ReadOutcome
    reason: MutationReason | None = None
    plan: PlanView | None = None
    requests: tuple[RequestView, ...] = ()


@dataclass(frozen=True)
class MeetupSummaryView:
    plan: PlanView
    organizer_id: str
    movie_id: str
    theatre_id: str
    theatre_timezone: str
    my_request: RequestView | None = None


@dataclass(frozen=True)
class MeetupDiscoveryResult:
    outcome: ReadOutcome
    reason: MutationReason | None = None
    meetups: tuple[MeetupSummaryView, ...] = ()


@dataclass(frozen=True)
class MeetupDetailResult:
    outcome: ReadOutcome
    reason: MutationReason | None = None
    meetup: MeetupSummaryView | None = None
