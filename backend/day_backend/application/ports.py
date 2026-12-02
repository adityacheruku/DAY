"""Application-layer persistence ports and sanitized persistence errors."""

from __future__ import annotations

from contextlib import AbstractContextManager
from datetime import datetime
from typing import Protocol

from day_backend.application.models import StoredPlan, StoredRequest
from day_backend.domain.request_transitions import RequestStatus


class PersistenceError(RuntimeError):
    """Sanitized storage error carrying no SQL text, DSNs, or private state."""


class ContentionError(PersistenceError):
    """Bounded lock wait, serialization conflict, or deadlock failure."""

    def __init__(self, message: str, *, is_lock_timeout: bool = False) -> None:
        super().__init__(message)
        self.is_lock_timeout = is_lock_timeout


class DuplicateRequestError(PersistenceError):
    """Unique constraint violation on (plan_id, requester_id)."""


class CommitUncertainError(PersistenceError):
    """Raised when transaction commit outcome could not be confirmed."""


class MeetupTransaction(Protocol):
    """Locked write unit-of-work contract preserving account-before-plan-before-request order."""

    def lock_active_account(self, account_id: str) -> bool:
        """Acquire a shared row lock on the active account before locking plans; return True if present."""

    def lock_plan(self, plan_id: str) -> StoredPlan | None:
        """Acquire the plan row lock first and return authoritative state."""

    def lock_request_by_id(self, plan_id: str, request_id: str) -> StoredRequest | None:
        """Acquire the target request lock only after locking its plan."""

    def lock_request_by_pair(self, plan_id: str, requester_id: str) -> StoredRequest | None:
        """Acquire any lifetime request row for (plan_id, requester_id) after plan lock."""

    def count_approved_requests(self, plan_id: str) -> int:
        """Count approved requests in a separate statement after locking the plan."""

    def read_clock(self) -> datetime:
        """Read database wall-clock UTC time after acquiring required locks."""

    def insert_request(
        self,
        *,
        request_id: str,
        plan_id: str,
        requester_id: str,
        status: RequestStatus,
        created_at: datetime,
    ) -> StoredRequest:
        """Persist a newly created request row."""

    def update_request_status(
        self,
        *,
        request_id: str,
        status: RequestStatus,
        decided_at: datetime | None,
        withdrawn_at: datetime | None,
        updated_at: datetime,
    ) -> StoredRequest:
        """Update request status and lifecycle timestamps."""

    def advance_plan(
        self,
        *,
        plan_id: str,
        updated_at: datetime,
        new_capacity: int | None = None,
        cancelled_at: datetime | None = None,
    ) -> StoredPlan:
        """Advance plan version atomically and apply optional capacity/cancellation."""


class MeetupReadTransaction(Protocol):
    """Consistent read-only snapshot transaction."""

    def get_plan(self, plan_id: str) -> StoredPlan | None: ...

    def list_plans(self) -> tuple[StoredPlan, ...]: ...

    def get_request_by_pair(self, plan_id: str, requester_id: str) -> StoredRequest | None: ...

    def list_requests_for_requester(self, requester_id: str) -> tuple[StoredRequest, ...]: ...

    def list_requests_for_plan(self, plan_id: str) -> tuple[StoredRequest, ...]: ...

    def count_approved_requests(self, plan_id: str) -> int: ...

    def list_approved_counts(self) -> dict[str, int]: ...

    def read_clock(self) -> datetime: ...


class MeetupUnitOfWork(Protocol):
    """Factory creating isolated write and read database transactions."""

    def write_transaction(self) -> AbstractContextManager[MeetupTransaction]: ...

    def read_transaction(self) -> AbstractContextManager[MeetupReadTransaction]: ...
