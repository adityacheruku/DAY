"""Application services orchestrating accepted B01 domain evaluators."""

from __future__ import annotations

from collections.abc import Callable
import uuid

from day_backend.application.models import (
    CancelPlanResult,
    CreateInterestResult,
    DecisionAction,
    MeetupDetailResult,
    MeetupDiscoveryResult,
    MeetupSummaryView,
    MutationOutcome,
    MutationReason,
    OrganizerRequestsResult,
    PlanView,
    ReadOutcome,
    RequestTransitionResult,
    RequestView,
    RequesterStatusResult,
    ResizeCapacityResult,
    StoredPlan,
    StoredRequest,
    derive_plan_status,
    require_capacity,
    require_identifier,
    require_version,
)
from day_backend.application.ports import (
    CommitUncertainError,
    ContentionError,
    DuplicateRequestError,
    MeetupUnitOfWork,
    PersistenceError,
)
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
    transition_request,
)


_CREATION_REASONS = {
    CreationReason.INACCESSIBLE: MutationReason.INACCESSIBLE,
    CreationReason.ALREADY_EXISTS: MutationReason.ALREADY_EXISTS,
    CreationReason.CLOSED: MutationReason.CLOSED,
    CreationReason.FULL: MutationReason.FULL,
}

_TRANSITION_REASONS = {
    RejectionReason.INACCESSIBLE: MutationReason.INACCESSIBLE,
    RejectionReason.CLOSED: MutationReason.CLOSED,
    RejectionReason.INVALID_TRANSITION: MutationReason.INVALID_TRANSITION,
    RejectionReason.FULL: MutationReason.FULL,
}

_CAPACITY_REASONS = {
    CapacityReason.INACCESSIBLE: MutationReason.INACCESSIBLE,
    CapacityReason.STALE: MutationReason.STALE,
    CapacityReason.CLOSED: MutationReason.CLOSED,
    CapacityReason.BELOW_OCCUPANCY: MutationReason.BELOW_OCCUPANCY,
}

_CANCELLATION_REASONS = {
    CancellationReason.INACCESSIBLE: MutationReason.INACCESSIBLE,
    CancellationReason.STALE: MutationReason.STALE,
    CancellationReason.CLOSED: MutationReason.CLOSED,
}


def _to_plan_snapshot(plan: StoredPlan, approved_count: int) -> PlanSnapshot:
    return PlanSnapshot(
        plan_id=plan.plan_id,
        organizer_id=plan.organizer_id,
        starts_at=plan.starts_at,
        cancelled=plan.cancelled,
        capacity=plan.capacity,
        approved_count=approved_count,
    )


def _to_request_snapshot(request: StoredRequest) -> RequestSnapshot:
    return RequestSnapshot(
        plan_id=request.plan_id,
        requester_id=request.requester_id,
        status=request.status,
    )


def _to_plan_view(plan: StoredPlan, approved_count: int, evaluated_at) -> PlanView:
    return PlanView(
        plan_id=plan.plan_id,
        capacity=plan.capacity,
        approved_count=approved_count,
        available_seats=plan.capacity - approved_count,
        derived_status=derive_plan_status(
            cancelled=plan.cancelled,
            starts_at=plan.starts_at,
            evaluated_at=evaluated_at,
        ),
        cancelled=plan.cancelled,
        cancelled_at=plan.cancelled_at,
        starts_at=plan.starts_at,
        version=plan.version,
        updated_at=plan.updated_at,
    )


def _map_mutation_error(exc: PersistenceError) -> tuple[MutationOutcome, MutationReason]:
    if isinstance(exc, CommitUncertainError):
        return MutationOutcome.UNKNOWN, MutationReason.COMMIT_UNCERTAIN
    if isinstance(exc, ContentionError):
        reason = (
            MutationReason.LOCK_TIMEOUT
            if exc.is_lock_timeout
            else MutationReason.DATABASE_CONTENTION
        )
        return MutationOutcome.CONTENTION, reason
    return MutationOutcome.CONTENTION, MutationReason.PERSISTENCE_UNAVAILABLE


def _map_read_error(exc: PersistenceError) -> MutationReason:
    if isinstance(exc, ContentionError):
        return (
            MutationReason.LOCK_TIMEOUT
            if exc.is_lock_timeout
            else MutationReason.DATABASE_CONTENTION
        )
    return MutationReason.PERSISTENCE_UNAVAILABLE


class MeetupParticipationService:
    """Coordinates B01 meetup persistence and pure domain evaluation.

    Trusted ``actor_id`` values must originate from an approved upstream access
    boundary; this service performs ownership and association checks only and
    never authenticates users or verifies eligibility.
    """

    def __init__(
        self,
        uow: MeetupUnitOfWork,
        *,
        id_generator: Callable[[], str] | None = None,
    ) -> None:
        self._uow = uow
        self._id_generator = id_generator or (lambda: str(uuid.uuid4()))

    def create_interest(
        self,
        *,
        plan_id: str,
        actor_id: str,
        require_active_account: bool = False,
    ) -> CreateInterestResult:
        plan_id = require_identifier(plan_id, "plan_id")
        actor_id = require_identifier(actor_id, "actor_id")
        try:
            with self._uow.write_transaction() as tx:
                # PR22-R4: serialize account-backed interest writes against concurrent account
                # deletion using global lock order: accounts -> plans -> join_requests.
                account_present = tx.lock_active_account(actor_id)
                if require_active_account and not account_present:
                    return CreateInterestResult(
                        outcome=MutationOutcome.REJECTED,
                        reason=MutationReason.INACCESSIBLE,
                    )
                plan = tx.lock_plan(plan_id)
                if plan is None:
                    return CreateInterestResult(
                        outcome=MutationOutcome.REJECTED,
                        reason=MutationReason.NOT_FOUND,
                    )
                existing = tx.lock_request_by_pair(plan_id, actor_id)
                approved_count = tx.count_approved_requests(plan_id)
                evaluated_at = tx.read_clock()

                snapshot = _to_plan_snapshot(plan, approved_count)
                lookup = LifetimeLookup(
                    plan_id=plan.plan_id,
                    requester_id=actor_id,
                    existing_status=existing.status if existing is not None else None,
                )
                decision = evaluate_request_creation(snapshot, lookup, actor_id, evaluated_at)
                if decision.kind is CreationKind.REJECTED:
                    assert decision.reason is not None
                    return CreateInterestResult(
                        outcome=MutationOutcome.REJECTED,
                        reason=_CREATION_REASONS[decision.reason],
                    )

                new_request = tx.insert_request(
                    request_id=self._id_generator(),
                    plan_id=plan.plan_id,
                    requester_id=actor_id,
                    status=RequestStatus.PENDING,
                    created_at=evaluated_at,
                )
                updated_plan = tx.advance_plan(plan_id=plan.plan_id, updated_at=evaluated_at)
                return CreateInterestResult(
                    outcome=MutationOutcome.APPLIED,
                    request=RequestView.from_stored(new_request),
                    plan_version=updated_plan.version,
                    approved_count=approved_count,
                    available_seats=updated_plan.capacity - approved_count,
                )
        except DuplicateRequestError:
            return CreateInterestResult(
                outcome=MutationOutcome.REJECTED,
                reason=MutationReason.ALREADY_EXISTS,
            )
        except PersistenceError as exc:
            outcome, reason = _map_mutation_error(exc)
            return CreateInterestResult(outcome=outcome, reason=reason)

    def decide_request(
        self,
        *,
        plan_id: str,
        request_id: str,
        actor_id: str,
        decision: DecisionAction,
    ) -> RequestTransitionResult:
        plan_id = require_identifier(plan_id, "plan_id")
        request_id = require_identifier(request_id, "request_id")
        actor_id = require_identifier(actor_id, "actor_id")
        if not isinstance(decision, DecisionAction):
            raise ValueError("Expected DecisionAction")
        action = Action.APPROVE if decision is DecisionAction.APPROVE else Action.DECLINE
        return self._transition_existing_request(
            plan_id=plan_id,
            request_id=request_id,
            actor_id=actor_id,
            action=action,
        )

    def approve_request(
        self, *, plan_id: str, request_id: str, actor_id: str
    ) -> RequestTransitionResult:
        return self.decide_request(
            plan_id=plan_id,
            request_id=request_id,
            actor_id=actor_id,
            decision=DecisionAction.APPROVE,
        )

    def decline_request(
        self, *, plan_id: str, request_id: str, actor_id: str
    ) -> RequestTransitionResult:
        return self.decide_request(
            plan_id=plan_id,
            request_id=request_id,
            actor_id=actor_id,
            decision=DecisionAction.DECLINE,
        )

    def withdraw_request(
        self, *, plan_id: str, request_id: str, actor_id: str
    ) -> RequestTransitionResult:
        plan_id = require_identifier(plan_id, "plan_id")
        request_id = require_identifier(request_id, "request_id")
        actor_id = require_identifier(actor_id, "actor_id")
        return self._transition_existing_request(
            plan_id=plan_id,
            request_id=request_id,
            actor_id=actor_id,
            action=Action.WITHDRAW,
        )

    def _transition_existing_request(
        self,
        *,
        plan_id: str,
        request_id: str,
        actor_id: str,
        action: Action,
    ) -> RequestTransitionResult:
        try:
            with self._uow.write_transaction() as tx:
                plan = tx.lock_plan(plan_id)
                if plan is None:
                    return RequestTransitionResult(
                        outcome=MutationOutcome.REJECTED,
                        reason=MutationReason.INACCESSIBLE,
                    )
                stored_req = tx.lock_request_by_id(plan_id, request_id)
                if stored_req is None:
                    return RequestTransitionResult(
                        outcome=MutationOutcome.REJECTED,
                        reason=MutationReason.INACCESSIBLE,
                    )
                approved_count = tx.count_approved_requests(plan_id)
                evaluated_at = tx.read_clock()

                plan_snap = _to_plan_snapshot(plan, approved_count)
                req_snap = _to_request_snapshot(stored_req)
                outcome = transition_request(plan_snap, req_snap, actor_id, action, evaluated_at)

                if outcome.kind is OutcomeKind.REJECTED:
                    assert outcome.reason is not None
                    return RequestTransitionResult(
                        outcome=MutationOutcome.REJECTED,
                        reason=_TRANSITION_REASONS[outcome.reason],
                    )
                if outcome.kind is OutcomeKind.UNCHANGED:
                    return RequestTransitionResult(
                        outcome=MutationOutcome.UNCHANGED,
                        request=RequestView.from_stored(stored_req),
                        plan_version=plan.version,
                        approved_count=approved_count,
                        available_seats=plan.capacity - approved_count,
                    )

                assert outcome.new_status is not None
                if action is Action.WITHDRAW:
                    decided_at = stored_req.decided_at
                    withdrawn_at = evaluated_at
                else:
                    decided_at = evaluated_at
                    withdrawn_at = None

                updated_req = tx.update_request_status(
                    request_id=stored_req.request_id,
                    status=outcome.new_status,
                    decided_at=decided_at,
                    withdrawn_at=withdrawn_at,
                    updated_at=evaluated_at,
                )
                updated_plan = tx.advance_plan(plan_id=plan.plan_id, updated_at=evaluated_at)
                new_approved = approved_count + outcome.seat_delta
                return RequestTransitionResult(
                    outcome=MutationOutcome.APPLIED,
                    request=RequestView.from_stored(updated_req),
                    plan_version=updated_plan.version,
                    approved_count=new_approved,
                    available_seats=updated_plan.capacity - new_approved,
                )
        except PersistenceError as exc:
            outcome_kind, reason = _map_mutation_error(exc)
            return RequestTransitionResult(outcome=outcome_kind, reason=reason)

    def resize_capacity(
        self,
        *,
        plan_id: str,
        actor_id: str,
        expected_version: int,
        new_capacity: int,
    ) -> ResizeCapacityResult:
        plan_id = require_identifier(plan_id, "plan_id")
        actor_id = require_identifier(actor_id, "actor_id")
        expected_version = require_version(expected_version)
        new_capacity = require_capacity(new_capacity)

        try:
            with self._uow.write_transaction() as tx:
                plan = tx.lock_plan(plan_id)
                if plan is None:
                    return ResizeCapacityResult(
                        outcome=MutationOutcome.REJECTED,
                        reason=MutationReason.NOT_FOUND,
                    )
                approved_count = tx.count_approved_requests(plan_id)
                evaluated_at = tx.read_clock()

                cap_snap = CapacitySnapshot(
                    plan=_to_plan_snapshot(plan, approved_count),
                    version=plan.version,
                )
                outcome = evaluate_capacity_adjustment(
                    cap_snap, actor_id, expected_version, new_capacity, evaluated_at
                )
                if outcome.kind is CapacityKind.REJECTED:
                    assert outcome.reason is not None
                    return ResizeCapacityResult(
                        outcome=MutationOutcome.REJECTED,
                        reason=_CAPACITY_REASONS[outcome.reason],
                    )
                if outcome.kind is CapacityKind.UNCHANGED:
                    return ResizeCapacityResult(
                        outcome=MutationOutcome.UNCHANGED,
                        capacity=plan.capacity,
                        plan_version=plan.version,
                        approved_count=approved_count,
                        available_seats=plan.capacity - approved_count,
                        updated_at=plan.updated_at,
                    )

                updated_plan = tx.advance_plan(
                    plan_id=plan.plan_id,
                    new_capacity=outcome.capacity,
                    updated_at=evaluated_at,
                )
                return ResizeCapacityResult(
                    outcome=MutationOutcome.APPLIED,
                    capacity=updated_plan.capacity,
                    plan_version=updated_plan.version,
                    approved_count=approved_count,
                    available_seats=updated_plan.capacity - approved_count,
                    updated_at=updated_plan.updated_at,
                )
        except PersistenceError as exc:
            outcome_kind, reason = _map_mutation_error(exc)
            return ResizeCapacityResult(outcome=outcome_kind, reason=reason)

    def cancel_plan(
        self,
        *,
        plan_id: str,
        actor_id: str,
        expected_version: int,
    ) -> CancelPlanResult:
        plan_id = require_identifier(plan_id, "plan_id")
        actor_id = require_identifier(actor_id, "actor_id")
        expected_version = require_version(expected_version)

        try:
            with self._uow.write_transaction() as tx:
                plan = tx.lock_plan(plan_id)
                if plan is None:
                    return CancelPlanResult(
                        outcome=MutationOutcome.REJECTED,
                        reason=MutationReason.NOT_FOUND,
                    )
                evaluated_at = tx.read_clock()

                cancel_snap = CancellationSnapshot(
                    plan_id=plan.plan_id,
                    organizer_id=plan.organizer_id,
                    starts_at=plan.starts_at,
                    cancelled=plan.cancelled,
                    version=plan.version,
                )
                outcome = evaluate_cancellation(
                    cancel_snap, actor_id, expected_version, evaluated_at
                )
                if outcome.kind is CancellationKind.REJECTED:
                    assert outcome.reason is not None
                    return CancelPlanResult(
                        outcome=MutationOutcome.REJECTED,
                        reason=_CANCELLATION_REASONS[outcome.reason],
                    )

                updated_plan = tx.advance_plan(
                    plan_id=plan.plan_id,
                    cancelled_at=evaluated_at,
                    updated_at=evaluated_at,
                )
                return CancelPlanResult(
                    outcome=MutationOutcome.APPLIED,
                    cancelled=updated_plan.cancelled,
                    cancelled_at=updated_plan.cancelled_at,
                    plan_version=updated_plan.version,
                    updated_at=updated_plan.updated_at,
                )
        except PersistenceError as exc:
            outcome_kind, reason = _map_mutation_error(exc)
            return CancelPlanResult(outcome=outcome_kind, reason=reason)

    def get_requester_request_status(
        self, *, plan_id: str, actor_id: str
    ) -> RequesterStatusResult:
        plan_id = require_identifier(plan_id, "plan_id")
        actor_id = require_identifier(actor_id, "actor_id")

        try:
            with self._uow.read_transaction() as tx:
                plan = tx.get_plan(plan_id)
                if plan is None or actor_id == plan.organizer_id:
                    return RequesterStatusResult(
                        outcome=ReadOutcome.INACCESSIBLE,
                        reason=MutationReason.INACCESSIBLE,
                    )
                approved_count = tx.count_approved_requests(plan_id)
                evaluated_at = tx.read_clock()
                own_request = tx.get_request_by_pair(plan_id, actor_id)
                return RequesterStatusResult(
                    outcome=ReadOutcome.FOUND,
                    plan=_to_plan_view(plan, approved_count, evaluated_at),
                    request=RequestView.from_stored(own_request) if own_request is not None else None,
                )
        except PersistenceError as exc:
            return RequesterStatusResult(
                outcome=ReadOutcome.CONTENTION,
                reason=_map_read_error(exc),
            )

    def list_organizer_requests(
        self, *, plan_id: str, actor_id: str
    ) -> OrganizerRequestsResult:
        plan_id = require_identifier(plan_id, "plan_id")
        actor_id = require_identifier(actor_id, "actor_id")

        try:
            with self._uow.read_transaction() as tx:
                plan = tx.get_plan(plan_id)
                if plan is None or actor_id != plan.organizer_id:
                    return OrganizerRequestsResult(
                        outcome=ReadOutcome.INACCESSIBLE,
                        reason=MutationReason.INACCESSIBLE,
                    )
                approved_count = tx.count_approved_requests(plan_id)
                evaluated_at = tx.read_clock()
                requests = tx.list_requests_for_plan(plan_id)
                return OrganizerRequestsResult(
                    outcome=ReadOutcome.FOUND,
                    plan=_to_plan_view(plan, approved_count, evaluated_at),
                    requests=tuple(RequestView.from_stored(req) for req in requests),
                )
        except PersistenceError as exc:
            return OrganizerRequestsResult(
                outcome=ReadOutcome.CONTENTION,
                reason=_map_read_error(exc),
            )

    def list_meetups_for_actor(self, *, actor_id: str) -> MeetupDiscoveryResult:
        """Read plan discovery summaries paired only with the caller's own requests."""
        actor_id = require_identifier(actor_id, "actor_id")
        try:
            with self._uow.read_transaction() as tx:
                plans = tx.list_plans()
                approved_counts = tx.list_approved_counts()
                evaluated_at = tx.read_clock()
                own_requests = {
                    req.plan_id: RequestView.from_stored(req)
                    for req in tx.list_requests_for_requester(actor_id)
                }
                summaries = tuple(
                    MeetupSummaryView(
                        plan=_to_plan_view(
                            plan,
                            approved_counts.get(plan.plan_id, 0),
                            evaluated_at,
                        ),
                        organizer_id=plan.organizer_id,
                        movie_id=plan.movie_id,
                        theatre_id=plan.theatre_id,
                        theatre_timezone=plan.theatre_timezone,
                        my_request=(
                            None
                            if actor_id == plan.organizer_id
                            else own_requests.get(plan.plan_id)
                        ),
                    )
                    for plan in plans
                )
                return MeetupDiscoveryResult(outcome=ReadOutcome.FOUND, meetups=summaries)
        except PersistenceError as exc:
            return MeetupDiscoveryResult(
                outcome=ReadOutcome.CONTENTION,
                reason=_map_read_error(exc),
            )

    def get_meetup_detail_for_actor(
        self, *, plan_id: str, actor_id: str
    ) -> MeetupDetailResult:
        """Read one plan summary and the caller's own request status, never peer roster."""
        plan_id = require_identifier(plan_id, "plan_id")
        actor_id = require_identifier(actor_id, "actor_id")
        try:
            with self._uow.read_transaction() as tx:
                plan = tx.get_plan(plan_id)
                if plan is None:
                    return MeetupDetailResult(
                        outcome=ReadOutcome.NOT_FOUND,
                        reason=MutationReason.NOT_FOUND,
                    )
                approved_count = tx.count_approved_requests(plan_id)
                evaluated_at = tx.read_clock()
                own_req = (
                    None
                    if actor_id == plan.organizer_id
                    else tx.get_request_by_pair(plan_id, actor_id)
                )
                return MeetupDetailResult(
                    outcome=ReadOutcome.FOUND,
                    meetup=MeetupSummaryView(
                        plan=_to_plan_view(plan, approved_count, evaluated_at),
                        organizer_id=plan.organizer_id,
                        movie_id=plan.movie_id,
                        theatre_id=plan.theatre_id,
                        theatre_timezone=plan.theatre_timezone,
                        my_request=(
                            RequestView.from_stored(own_req) if own_req is not None else None
                        ),
                    ),
                )
        except PersistenceError as exc:
            return MeetupDetailResult(
                outcome=ReadOutcome.CONTENTION,
                reason=_map_read_error(exc),
            )
