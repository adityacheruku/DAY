"""Create-meetup service (issue #27). Lock order: accounts, then plans.

As with the other services, ``actor_id`` must come from the access boundary;
eligibility is not checked here.
"""

from __future__ import annotations

from collections.abc import Iterable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import Enum
from typing import Protocol
import uuid
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from day_backend.application.models import StoredPlan, require_capacity, require_identifier
from day_backend.application.ports import CommitUncertainError, PersistenceError
from day_backend.domain.plan_creation import offset_matches_zone, parse_starts_at


class CreateMeetupOutcome(Enum):
    CREATED = "created"
    REPLAYED = "replayed"
    REJECTED = "rejected"
    CONTENTION = "contention"
    UNKNOWN = "unknown"


class CreateMeetupReason(Enum):
    INACCESSIBLE = "inaccessible"
    PLAN_ID_CONFLICT = "plan_id_conflict"
    INVALID_CAPACITY = "invalid_capacity"
    INVALID_STARTS_AT = "invalid_starts_at"
    UNKNOWN_CATALOG_ENTRY = "unknown_catalog_entry"
    STARTS_AT_OFFSET_MISMATCH = "starts_at_offset_mismatch"
    STARTS_TOO_SOON = "starts_too_soon"
    STARTS_TOO_FAR = "starts_too_far"
    ORGANIZER_LIMIT_REACHED = "organizer_limit_reached"
    SIMILAR_MEETUP_EXISTS = "similar_meetup_exists"


@dataclass(frozen=True)
class CreateMeetupResult:
    outcome: CreateMeetupOutcome
    reason: CreateMeetupReason | None = None
    # The created or replayed plan; for SIMILAR_MEETUP_EXISTS, the existing one.
    plan: StoredPlan | None = None


@dataclass(frozen=True)
class CreationPolicy:
    min_lead: timedelta = timedelta(minutes=30)
    max_horizon: timedelta = timedelta(days=60)
    max_upcoming: int = 5
    similar_window: timedelta = timedelta(hours=3)


class CreationTransaction(Protocol):
    def lock_organizer(self, account_id: str) -> bool:
        """Exclusive account row lock, so one organizer's creates run one at a time.

        False when the account is missing or age restricted.
        """

    def get_plan(self, plan_id: str) -> StoredPlan | None: ...

    def read_clock(self) -> datetime: ...

    def get_catalog_timezone(self, movie_id: str, theatre_id: str) -> str | None: ...

    def list_upcoming_plans(self, organizer_id: str, now: datetime) -> Iterable[StoredPlan]:
        """The organizer's plans that are not cancelled and start after ``now``."""

    def insert_plan(
        self,
        *,
        plan_id: str,
        organizer_id: str,
        movie_id: str,
        theatre_id: str,
        theatre_timezone: str,
        starts_at: datetime,
        capacity: int,
        created_at: datetime,
    ) -> StoredPlan | None:
        """Insert at version 1; return None if ``plan_id`` is already taken."""


# (movie_id, title) and (theatre_id, name, timezone) rows, active only, sorted by name.
ActiveCatalog = tuple[tuple[tuple[str, str], ...], tuple[tuple[str, str, str], ...]]


class CatalogReadTransaction(Protocol):
    def list_active_catalog(self) -> ActiveCatalog: ...


class CreationUnitOfWork(Protocol):
    def write_transaction(self) -> AbstractContextManager[CreationTransaction]: ...

    def read_transaction(self) -> AbstractContextManager[CatalogReadTransaction]: ...


def _rejected(reason: CreateMeetupReason, plan: StoredPlan | None = None) -> CreateMeetupResult:
    return CreateMeetupResult(CreateMeetupOutcome.REJECTED, reason, plan)


def _zone(name: str | None) -> ZoneInfo | None:
    """None for a missing catalog row or one with an unusable timezone name."""
    if name is None:
        return None
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError):
        return None


class MeetupCreationService:
    def __init__(self, uow: CreationUnitOfWork, *, policy: CreationPolicy = CreationPolicy()) -> None:
        self._uow = uow
        self._policy = policy

    def read_catalog(self) -> ActiveCatalog | None:
        """None when storage is unavailable."""
        try:
            with self._uow.read_transaction() as tx:
                return tx.list_active_catalog()
        except PersistenceError:
            return None

    def create_meetup(
        self,
        *,
        plan_id: str,
        actor_id: str,
        movie_id: str,
        theatre_id: str,
        starts_at: str,
        capacity: int,
        confirm_similar: bool = False,
        require_active_account: bool = False,
    ) -> CreateMeetupResult:
        # Canonical form only, so one retry key cannot be spelled two ways.
        if str(uuid.UUID(require_identifier(plan_id, "plan_id"))) != plan_id:
            raise ValueError("Invalid plan_id")
        actor_id = require_identifier(actor_id, "actor_id")
        movie_id = require_identifier(movie_id, "movie_id")
        theatre_id = require_identifier(theatre_id, "theatre_id")
        try:
            capacity = require_capacity(capacity)
        except ValueError:
            return _rejected(CreateMeetupReason.INVALID_CAPACITY)
        submitted = parse_starts_at(starts_at)
        if submitted is None:
            return _rejected(CreateMeetupReason.INVALID_STARTS_AT)
        start = submitted.astimezone(UTC)

        def replay(plan: StoredPlan) -> CreateMeetupResult:
            # Capacity is not compared: it can be edited after posting.
            same = (plan.organizer_id, plan.movie_id, plan.theatre_id, plan.starts_at) == (
                actor_id, movie_id, theatre_id, start
            )
            if not same:
                return _rejected(CreateMeetupReason.PLAN_ID_CONFLICT)
            return CreateMeetupResult(CreateMeetupOutcome.REPLAYED, plan=plan)

        policy = self._policy
        try:
            with self._uow.write_transaction() as tx:
                present = tx.lock_organizer(actor_id)
                if require_active_account and not present:
                    return _rejected(CreateMeetupReason.INACCESSIBLE)
                # Replay before every other check, so a retry never fails on them.
                existing = tx.get_plan(plan_id)
                if existing is not None:
                    return replay(existing)
                now = tx.read_clock()
                timezone = tx.get_catalog_timezone(movie_id, theatre_id)
                zone = _zone(timezone)
                if zone is None:
                    return _rejected(CreateMeetupReason.UNKNOWN_CATALOG_ENTRY)
                if not offset_matches_zone(submitted, zone):
                    return _rejected(CreateMeetupReason.STARTS_AT_OFFSET_MISMATCH)
                if start < now + policy.min_lead:
                    return _rejected(CreateMeetupReason.STARTS_TOO_SOON)
                if start > now + policy.max_horizon:
                    return _rejected(CreateMeetupReason.STARTS_TOO_FAR)
                upcoming = tuple(tx.list_upcoming_plans(actor_id, now))
                if len(upcoming) >= policy.max_upcoming:
                    return _rejected(CreateMeetupReason.ORGANIZER_LIMIT_REACHED)
                if not confirm_similar:
                    for plan in upcoming:
                        if (plan.movie_id, plan.theatre_id) == (movie_id, theatre_id) and abs(
                            plan.starts_at - start
                        ) <= policy.similar_window:
                            return _rejected(CreateMeetupReason.SIMILAR_MEETUP_EXISTS, plan)
                created = tx.insert_plan(
                    plan_id=plan_id,
                    organizer_id=actor_id,
                    movie_id=movie_id,
                    theatre_id=theatre_id,
                    theatre_timezone=timezone,
                    starts_at=start,
                    capacity=capacity,
                    created_at=now,
                )
                if created is None:
                    taken = tx.get_plan(plan_id)
                    if taken is None:
                        return CreateMeetupResult(CreateMeetupOutcome.CONTENTION)
                    return replay(taken)
                result = CreateMeetupResult(CreateMeetupOutcome.CREATED, plan=created)
            # Success is only reported once the transaction has committed.
            return result
        except CommitUncertainError:
            return CreateMeetupResult(CreateMeetupOutcome.UNKNOWN)
        except PersistenceError:
            return CreateMeetupResult(CreateMeetupOutcome.CONTENTION)
