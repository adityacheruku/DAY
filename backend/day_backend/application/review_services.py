"""Application service for restricted server-side DOB correction review & audit.

Never exposes private DOBs or reasons outside authorized reviewer sessions, never logs
DOBs/reason text/free text, enforces 18+ transition policy, and preserves global lock order
(accounts -> dob_correction_requests -> plans -> join_requests) with post-lock DB clock reads.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import hmac
import uuid

from day_backend.application.auth_ports import (
    AuthPersistenceError,
    AuthUnitOfWork,
    DobCorrectionRequestRecord,
    DobReviewAuditEventRecord,
)
from day_backend.application.auth_services import AuthOutcome, AuthPolicyConfig, AuthReason
from day_backend.domain.auth_core import (
    AgeKind,
    evaluate_age_declaration,
    generate_session_secret,
    hmac_digest,
)


@dataclass(frozen=True)
class AuthenticatedReviewer:
    reviewer_id: str
    reviewer_label: str
    session_id: str


@dataclass(frozen=True)
class ReviewerProvisionedSession:
    reviewer_id: str
    reviewer_label: str
    session_id: str
    bearer_token: str
    expires_at: datetime


@dataclass(frozen=True)
class ReviewerDobCorrectionDetail:
    request_id: str
    account_id: str
    current_dob: date
    requested_dob: date | None
    reason: str
    account_created_at: datetime
    status: str
    created_at: datetime
    reviewed_by: str | None
    reviewed_at: datetime | None
    outcome_reason: str | None
    reviewer_note: str | None
    account_age_restricted: bool


@dataclass(frozen=True)
class ReviewerQueueResult:
    outcome: AuthOutcome
    items: tuple[ReviewerDobCorrectionDetail, ...] = ()
    reason: AuthReason | None = None


@dataclass(frozen=True)
class ReviewerDetailResult:
    outcome: AuthOutcome
    detail: ReviewerDobCorrectionDetail | None = None
    reason: AuthReason | None = None


@dataclass(frozen=True)
class ReviewerAuditResult:
    outcome: AuthOutcome
    events: tuple[DobReviewAuditEventRecord, ...] = ()
    reason: AuthReason | None = None


class DobReviewService:
    """Restricted DOB manual-review service and out-of-band reviewer provisioning."""

    def __init__(
        self,
        uow: AuthUnitOfWork,
        *,
        secret_pepper: bytes,
        policy: AuthPolicyConfig | None = None,
    ) -> None:
        if len(secret_pepper) < 16:
            raise ValueError("secret_pepper must be at least 16 bytes.")
        self._uow = uow
        self._pepper = secret_pepper
        self._policy = policy

    def _hash_reviewer_token(self, secret: str) -> str:
        return hmac_digest(self._pepper, "reviewer_session_v1", secret)

    def provision_reviewer_session(
        self,
        *,
        reviewer_label: str,
        ttl_hours: int = 8,
        reviewer_id: str | None = None,
    ) -> ReviewerProvisionedSession:
        """Server/admin-only helper to provision an authorized reviewer identity + session."""
        if self._policy is None:
            raise RuntimeError("AuthPolicyConfig is required before provisioning reviewer sessions.")
        cleaned = reviewer_label.strip()
        if not cleaned or len(cleaned) > 100:
            raise ValueError("reviewer_label must be 1 to 100 characters.")
        if ttl_hours < 1 or ttl_hours > 24:
            raise ValueError("ttl_hours must be between 1 and 24.")

        rid = reviewer_id or str(uuid.uuid4())
        secret = generate_session_secret()
        token_hash = self._hash_reviewer_token(secret)
        session_id = str(uuid.uuid4())

        with self._uow.write_transaction() as tx:
            now = tx.read_clock()
            existing = tx.find_reviewer_account(rid)
            if existing is None:
                tx.insert_reviewer_account(
                    reviewer_id=rid, reviewer_label=cleaned, created_at=now
                )
            elif not existing.active or existing.revoked_at is not None:
                raise PermissionError("Reviewer identity has been revoked.")
            expires_at = now + timedelta(hours=ttl_hours)
            tx.insert_reviewer_session(
                session_id=session_id,
                reviewer_id=rid,
                token_hash=token_hash,
                created_at=now,
                expires_at=expires_at,
            )
        return ReviewerProvisionedSession(
            reviewer_id=rid,
            reviewer_label=cleaned,
            session_id=session_id,
            bearer_token=f"{session_id}.{secret}",
            expires_at=expires_at,
        )

    def revoke_reviewer(self, reviewer_id: str) -> bool:
        with self._uow.write_transaction() as tx:
            now = tx.read_clock()
            return tx.revoke_reviewer_account(reviewer_id, now)

    def revoke_reviewer_session(self, session_id: str) -> bool:
        with self._uow.write_transaction() as tx:
            now = tx.read_clock()
            return tx.revoke_reviewer_session(session_id, now)

    def verify_reviewer_token(self, bearer_token: str) -> AuthenticatedReviewer | None:
        if self._policy is None:
            return None
        parts = bearer_token.split(".", 1)
        if len(parts) != 2 or not parts[0] or not parts[1]:
            return None
        session_id, secret = parts[0], parts[1]
        try:
            uuid.UUID(session_id)
        except ValueError:
            return None
        token_hash = self._hash_reviewer_token(secret)
        try:
            with self._uow.write_transaction() as tx:
                now = tx.read_clock()
                sess = tx.find_reviewer_session_by_token_hash(token_hash)
                if sess is None or sess.session_id != session_id:
                    return None
                if not hmac.compare_digest(sess.token_hash, token_hash):
                    return None
                if sess.revoked_at is not None:
                    return None
                if now.astimezone(timezone.utc) >= sess.expires_at.astimezone(timezone.utc):
                    return None
                reviewer = tx.find_reviewer_account(sess.reviewer_id)
                if reviewer is None or not reviewer.active or reviewer.revoked_at is not None:
                    return None
                return AuthenticatedReviewer(
                    reviewer_id=reviewer.reviewer_id,
                    reviewer_label=reviewer.reviewer_label,
                    session_id=sess.session_id,
                )
        except AuthPersistenceError:
            return None

    def list_queue(
        self,
        *,
        reviewer_id: str,
        status_filter: str | None = "pending",
        limit: int = 50,
    ) -> ReviewerQueueResult:
        if self._policy is None:
            return ReviewerQueueResult(
                outcome=AuthOutcome.REJECTED, reason=AuthReason.AUTH_POLICY_UNCONFIGURED
            )
        try:
            with self._uow.write_transaction() as tx:
                now = tx.read_clock()
                reviewer = tx.find_reviewer_account(reviewer_id)
                if reviewer is None or not reviewer.active or reviewer.revoked_at is not None:
                    return ReviewerQueueResult(
                        outcome=AuthOutcome.REJECTED, reason=AuthReason.REVIEWER_FORBIDDEN
                    )
                tx.insert_dob_review_audit_event(
                    event_id=str(uuid.uuid4()),
                    request_id=None,
                    reviewer_id=reviewer_id,
                    action="queue_viewed",
                    occurred_at=now,
                )
                rows = tx.list_dob_correction_requests(status=status_filter, limit=limit)
                details: list[ReviewerDobCorrectionDetail] = []
                for req in rows:
                    acc = tx.find_account_by_id(req.account_id)
                    if acc is None or acc.declared_dob is None:
                        continue
                    details.append(self._to_detail(req, acc.declared_dob, acc.created_at, acc.age_restricted))
                return ReviewerQueueResult(outcome=AuthOutcome.APPLIED, items=tuple(details))
        except AuthPersistenceError:
            return ReviewerQueueResult(
                outcome=AuthOutcome.CONTENTION, reason=AuthReason.PERSISTENCE_UNAVAILABLE
            )

    def get_detail(self, *, reviewer_id: str, request_id: str) -> ReviewerDetailResult:
        if self._policy is None:
            return ReviewerDetailResult(
                outcome=AuthOutcome.REJECTED, reason=AuthReason.AUTH_POLICY_UNCONFIGURED
            )
        try:
            uuid.UUID(request_id)
        except ValueError:
            return ReviewerDetailResult(
                outcome=AuthOutcome.REJECTED, reason=AuthReason.INVALID_INPUT
            )
        try:
            with self._uow.write_transaction() as tx:
                now = tx.read_clock()
                reviewer = tx.find_reviewer_account(reviewer_id)
                if reviewer is None or not reviewer.active or reviewer.revoked_at is not None:
                    return ReviewerDetailResult(
                        outcome=AuthOutcome.REJECTED, reason=AuthReason.REVIEWER_FORBIDDEN
                    )
                req = tx.find_dob_correction_request(request_id)
                if req is None:
                    return ReviewerDetailResult(
                        outcome=AuthOutcome.REJECTED, reason=AuthReason.DOB_CORRECTION_NOT_FOUND
                    )
                acc = tx.find_account_by_id(req.account_id)
                if acc is None:
                    return ReviewerDetailResult(
                        outcome=AuthOutcome.REJECTED, reason=AuthReason.ACCOUNT_NOT_FOUND
                    )
                tx.insert_dob_review_audit_event(
                    event_id=str(uuid.uuid4()),
                    request_id=req.request_id,
                    reviewer_id=reviewer_id,
                    action="detail_viewed",
                    occurred_at=now,
                )
                if acc.declared_dob is None:
                    return ReviewerDetailResult(
                        outcome=AuthOutcome.REJECTED, reason=AuthReason.PROFILE_INCOMPLETE
                    )
                return ReviewerDetailResult(
                    outcome=AuthOutcome.APPLIED,
                    detail=self._to_detail(req, acc.declared_dob, acc.created_at, acc.age_restricted),
                )
        except AuthPersistenceError:
            return ReviewerDetailResult(
                outcome=AuthOutcome.CONTENTION, reason=AuthReason.PERSISTENCE_UNAVAILABLE
            )

    def decide_request(
        self,
        *,
        reviewer_id: str,
        request_id: str,
        decision: str,
        reviewer_note: str | None = None,
    ) -> ReviewerDetailResult:
        if self._policy is None:
            return ReviewerDetailResult(
                outcome=AuthOutcome.REJECTED, reason=AuthReason.AUTH_POLICY_UNCONFIGURED
            )
        if decision not in ("approve", "reject"):
            return ReviewerDetailResult(
                outcome=AuthOutcome.REJECTED, reason=AuthReason.INVALID_INPUT
            )
        try:
            uuid.UUID(request_id)
        except ValueError:
            return ReviewerDetailResult(
                outcome=AuthOutcome.REJECTED, reason=AuthReason.INVALID_INPUT
            )
        cleaned_note = reviewer_note.strip() if reviewer_note else None
        if cleaned_note is not None and len(cleaned_note) > 1000:
            return ReviewerDetailResult(
                outcome=AuthOutcome.REJECTED, reason=AuthReason.INVALID_INPUT
            )

        try:
            with self._uow.write_transaction() as tx:
                reviewer = tx.find_reviewer_account(reviewer_id)
                if reviewer is None or not reviewer.active or reviewer.revoked_at is not None:
                    return ReviewerDetailResult(
                        outcome=AuthOutcome.REJECTED, reason=AuthReason.REVIEWER_FORBIDDEN
                    )
                preview = tx.find_dob_correction_request(request_id)
                if preview is None:
                    return ReviewerDetailResult(
                        outcome=AuthOutcome.REJECTED, reason=AuthReason.DOB_CORRECTION_NOT_FOUND
                    )

                # Strict global lock order: accounts -> dob_correction_requests -> plans -> join_requests.
                account = tx.find_account_by_id_for_update(preview.account_id)
                if account is None:
                    return ReviewerDetailResult(
                        outcome=AuthOutcome.REJECTED, reason=AuthReason.ACCOUNT_NOT_FOUND
                    )
                req = tx.find_dob_correction_request_for_update(request_id)
                if req is None:
                    return ReviewerDetailResult(
                        outcome=AuthOutcome.REJECTED, reason=AuthReason.DOB_CORRECTION_NOT_FOUND
                    )
                if req.status != "pending":
                    return ReviewerDetailResult(
                        outcome=AuthOutcome.REJECTED,
                        reason=AuthReason.DOB_CORRECTION_ALREADY_DECIDED,
                    )

                if req.requested_dob is None:
                    return ReviewerDetailResult(outcome=AuthOutcome.REJECTED, reason=AuthReason.INVALID_INPUT)
                if account.declared_dob is None:
                    return ReviewerDetailResult(
                        outcome=AuthOutcome.REJECTED, reason=AuthReason.PROFILE_INCOMPLETE
                    )
                now = tx.read_clock()
                current_eval = evaluate_age_declaration(account.declared_dob, now)
                was_under_18 = account.age_restricted or (current_eval.kind is not AgeKind.ACCEPTED)
                requested_eval = evaluate_age_declaration(req.requested_dob, now)
                becomes_adult = requested_eval.kind is AgeKind.ACCEPTED

                blocked_upward = decision == "approve" and was_under_18 and becomes_adult
                if decision == "reject" or blocked_upward:
                    decided = tx.decide_dob_correction_request(
                        request_id=req.request_id,
                        status="rejected",
                        reviewed_by=reviewer_id,
                        reviewed_at=now,
                        outcome_reason=("upward_age_correction_blocked" if blocked_upward else "rejected_by_reviewer"),
                        reviewer_note=cleaned_note,
                        previous_dob=account.declared_dob,
                    )
                    if decided is None:
                        return ReviewerDetailResult(
                            outcome=AuthOutcome.REJECTED,
                            reason=AuthReason.DOB_CORRECTION_ALREADY_DECIDED,
                        )
                    tx.insert_dob_review_audit_event(
                        event_id=str(uuid.uuid4()),
                        request_id=req.request_id,
                        reviewer_id=reviewer_id,
                        action="rejected",
                        occurred_at=now,
                    )
                    return ReviewerDetailResult(
                        outcome=AuthOutcome.APPLIED,
                        detail=self._to_detail(
                            decided, account.declared_dob, account.created_at, account.age_restricted
                        ),
                    )

                # Approve branch:
                if not becomes_adult:
                    # Under-18 result: resolve upcoming meetups under plan->request lock order,
                    # re-read DB clock AFTER plan locks, restrict account, preserve non-meetup access.
                    tx.resolve_upcoming_meetups_for_account(account.account_id)
                    now = tx.read_clock()
                    updated_account = tx.apply_account_dob_and_restriction(
                        account_id=account.account_id,
                        declared_dob=req.requested_dob,
                        age_restricted=True,
                        age_restricted_at=now,
                        updated_at=now,
                    )
                    outcome_reason = "approved_under_18_restricted"
                else:
                    updated_account = tx.apply_account_dob_and_restriction(
                        account_id=account.account_id,
                        declared_dob=req.requested_dob,
                        age_restricted=False,
                        age_restricted_at=None,
                        updated_at=now,
                    )
                    outcome_reason = "approved_adult"

                decided = tx.decide_dob_correction_request(
                    request_id=req.request_id,
                    status="approved",
                    reviewed_by=reviewer_id,
                    reviewed_at=now,
                    outcome_reason=outcome_reason,
                    reviewer_note=cleaned_note,
                    previous_dob=account.declared_dob,
                )
                if decided is None:
                    return ReviewerDetailResult(
                        outcome=AuthOutcome.REJECTED,
                        reason=AuthReason.DOB_CORRECTION_ALREADY_DECIDED,
                    )
                tx.insert_dob_review_audit_event(
                    event_id=str(uuid.uuid4()),
                    request_id=req.request_id,
                    reviewer_id=reviewer_id,
                    action="approved",
                    occurred_at=now,
                )
                return ReviewerDetailResult(
                    outcome=AuthOutcome.APPLIED,
                    detail=self._to_detail(
                        decided,
                        updated_account.declared_dob,
                        updated_account.created_at,
                        updated_account.age_restricted,
                    ),
                )
        except AuthPersistenceError:
            return ReviewerDetailResult(
                outcome=AuthOutcome.CONTENTION, reason=AuthReason.PERSISTENCE_UNAVAILABLE
            )

    def list_audit_events(
        self, *, reviewer_id: str, request_id: str | None = None, limit: int = 100
    ) -> ReviewerAuditResult:
        if self._policy is None:
            return ReviewerAuditResult(
                outcome=AuthOutcome.REJECTED, reason=AuthReason.AUTH_POLICY_UNCONFIGURED
            )
        try:
            with self._uow.write_transaction() as tx:
                reviewer = tx.find_reviewer_account(reviewer_id)
                if reviewer is None or not reviewer.active or reviewer.revoked_at is not None:
                    return ReviewerAuditResult(
                        outcome=AuthOutcome.REJECTED, reason=AuthReason.REVIEWER_FORBIDDEN
                    )
                events = tx.list_dob_review_audit_events(request_id=request_id, limit=limit)
                return ReviewerAuditResult(outcome=AuthOutcome.APPLIED, events=events)
        except AuthPersistenceError:
            return ReviewerAuditResult(
                outcome=AuthOutcome.CONTENTION, reason=AuthReason.PERSISTENCE_UNAVAILABLE
            )

    def purge_expired_review_notes(self) -> int:
        if self._policy is None:
            return 0
        with self._uow.write_transaction() as tx:
            now = tx.read_clock()
            cutoff = now - timedelta(days=self._policy.dob_review_note_retention_days)
            return tx.purge_closed_dob_review_notes(cutoff=cutoff)

    @staticmethod
    def _to_detail(
        req: DobCorrectionRequestRecord,
        current_dob: date,
        account_created_at: datetime,
        age_restricted: bool,
    ) -> ReviewerDobCorrectionDetail:
        return ReviewerDobCorrectionDetail(
            request_id=req.request_id,
            account_id=req.account_id,
            current_dob=current_dob,
            requested_dob=req.requested_dob,
            reason=req.reason,
            account_created_at=account_created_at,
            status=req.status,
            created_at=req.created_at,
            reviewed_by=req.reviewed_by,
            reviewed_at=req.reviewed_at,
            outcome_reason=req.outcome_reason,
            reviewer_note=req.reviewer_note,
            account_age_restricted=age_restricted,
        )
