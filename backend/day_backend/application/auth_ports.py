"""Application-layer auth/account ports (protocols) and sanitized errors."""

from __future__ import annotations

from contextlib import AbstractContextManager
from dataclasses import dataclass
from datetime import date, datetime
from typing import Protocol


class AuthPersistenceError(RuntimeError):
    """Sanitized storage error carrying no SQL text, DSNs, or private state."""


class AuthDuplicateError(AuthPersistenceError):
    """Unique constraint violation (phone, google_sub, nonce, etc.)."""

    def __init__(self, field: str, message: str = "") -> None:
        super().__init__(message or f"Duplicate: {field}")
        self.field = field


class AuthNotFoundError(AuthPersistenceError):
    """Required record not found."""


class AuthContentionError(AuthPersistenceError):
    """Serialization conflict or lock-wait timeout."""


class AuthStateConflictError(AuthPersistenceError):
    """Transaction aborted due to concurrent state conflict requiring rollback."""


@dataclass(frozen=True)
class AccountRecord:
    account_id: str
    phone_hash: str | None
    phone_verified_at: datetime | None
    # Profile fields are null together for a Google-first account until profile completion (D-046).
    display_name: str | None
    declared_dob: date | None  # Private; never expose directly in public responses or logs
    declaration_accepted_at: datetime | None
    onboarding_complete: bool
    created_at: datetime
    updated_at: datetime
    age_restricted: bool = False
    age_restricted_at: datetime | None = None


@dataclass(frozen=True)
class SessionRecord:
    session_id: str
    account_id: str
    session_secret_hash: str
    session_scope: str  # 'onboarding' | 'new_device_pending_backup' | 'recovery_restricted' | 'full'
    backup_verified: bool
    created_at: datetime
    expires_at: datetime
    revoked_at: datetime | None


@dataclass(frozen=True)
class OtpChallengeRecord:
    challenge_id: str
    account_id: str | None
    phone_hash: str
    purpose: str
    otp_hash: str
    expires_at: datetime
    invalidated_at: datetime | None
    used_at: datetime | None
    attempt_count: int
    nonce: str
    key_version: int = 1
    channel: str = "whatsapp"
    resend_count: int = 0
    last_sent_at: datetime | None = None


@dataclass(frozen=True)
class OtpDispatchRecord:
    dispatch_id: str
    challenge_id: str
    channel: str
    send_seq: int
    status: str  # 'pending' | 'sent' | 'failed' | 'ambiguous'
    provider_ref: str | None
    error_code: str | None
    created_at: datetime
    updated_at: datetime


@dataclass(frozen=True)
class AuthNonceRecord:
    nonce: str
    account_id: str | None
    purpose: str
    expires_at: datetime
    used_at: datetime | None


@dataclass(frozen=True)
class BackupMethodRecord:
    account_id: str
    method: str  # 'google' | 'recovery_codes'
    established_at: datetime


@dataclass(frozen=True)
class RecoveryCodeSetRecord:
    set_id: str
    account_id: str
    acknowledged: bool
    superseded_at: datetime | None


@dataclass(frozen=True)
class DobCorrectionRequestRecord:
    request_id: str
    account_id: str
    requested_dob: date | None
    reason: str
    status: str
    created_at: datetime
    reviewed_by: str | None = None
    reviewed_at: datetime | None = None
    outcome_reason: str | None = None
    reviewer_note: str | None = None
    previous_dob: date | None = None


@dataclass(frozen=True)
class ReviewerAccountRecord:
    reviewer_id: str
    reviewer_label: str
    active: bool
    created_at: datetime
    revoked_at: datetime | None = None


@dataclass(frozen=True)
class ReviewerSessionRecord:
    session_id: str
    reviewer_id: str
    token_hash: str
    created_at: datetime
    expires_at: datetime
    revoked_at: datetime | None = None


@dataclass(frozen=True)
class DobReviewAuditEventRecord:
    event_id: str
    request_id: str | None
    reviewer_id: str
    action: str  # 'queue_viewed' | 'detail_viewed' | 'approved' | 'rejected'
    occurred_at: datetime


class AuthTransaction(Protocol):
    """Locked write unit-of-work for account/auth persistence."""

    def read_clock(self) -> datetime: ...

    # Accounts
    def find_account_by_phone_hash(self, phone_hash: str) -> AccountRecord | None: ...
    def find_account_by_id(self, account_id: str) -> AccountRecord | None: ...
    def find_account_by_id_for_update(self, account_id: str) -> AccountRecord | None: ...
    def insert_account(
        self,
        *,
        account_id: str,
        display_name: str,
        declared_dob: date,
        declaration_accepted_at: datetime,
    ) -> AccountRecord: ...
    def insert_account_without_profile(
        self, *, account_id: str, created_at: datetime
    ) -> AccountRecord: ...
    def set_account_profile_if_missing(
        self,
        *,
        account_id: str,
        display_name: str,
        declared_dob: date,
        declaration_accepted_at: datetime,
    ) -> AccountRecord | None: ...
    def set_account_verified_phone(
        self, *, account_id: str, phone_hash: str, verified_at: datetime
    ) -> AccountRecord: ...
    def set_account_verified_phone_if_unverified(
        self, *, account_id: str, phone_hash: str, verified_at: datetime
    ) -> AccountRecord | None: ...
    def apply_account_dob_and_restriction(
        self,
        *,
        account_id: str,
        declared_dob: date,
        age_restricted: bool,
        age_restricted_at: datetime | None,
        updated_at: datetime,
    ) -> AccountRecord: ...
    def resolve_upcoming_meetups_for_account(self, account_id: str) -> None: ...
    def mark_onboarding_complete(self, account_id: str, updated_at: datetime) -> AccountRecord: ...
    def delete_account_and_resolve_meetups(self, account_id: str) -> bool: ...

    # Backup methods
    def get_backup_method(self, account_id: str) -> BackupMethodRecord | None: ...
    def upsert_backup_method(
        self, *, account_id: str, method: str, established_at: datetime
    ) -> BackupMethodRecord: ...

    # Google links
    def find_account_by_google_sub(self, google_sub: str) -> AccountRecord | None: ...
    def insert_google_link(
        self, *, account_id: str, google_sub: str, nonce_used: str, linked_at: datetime
    ) -> None: ...

    # Auth nonces
    def insert_auth_nonce(
        self, *, nonce: str, account_id: str | None, purpose: str, expires_at: datetime
    ) -> AuthNonceRecord: ...
    def consume_auth_nonce(
        self, *, nonce: str, account_id: str | None, purpose: str, used_at: datetime
    ) -> bool: ...
    def purge_expired_auth_nonces(self, *, cutoff: datetime, limit: int) -> int:
        """Delete at most `limit` nonces (used or not) whose expires_at is before `cutoff`."""
        ...
    def purge_old_nonce_counters(self, *, cutoff: datetime, limit: int) -> int:
        """Delete at most `limit` nonce_ip/nonce_acct counters with window_start before `cutoff`."""
        ...

    # OTP challenges & multi-instance dispatches
    def acquire_otp_binding_lock(
        self, *, phone_hash: str, purpose: str, account_id: str | None
    ) -> None: ...
    def invalidate_otp_challenges(
        self, *, phone_hash: str, purpose: str, invalidated_at: datetime
    ) -> None: ...
    def invalidate_other_account_otp_challenges(
        self, *, account_id: str, purpose: str, keep_phone_hash: str, invalidated_at: datetime
    ) -> None: ...
    def invalidate_otp_challenge_by_id(
        self, challenge_id: str, invalidated_at: datetime
    ) -> None: ...
    def insert_otp_challenge(
        self,
        *,
        challenge_id: str,
        account_id: str | None,
        phone_hash: str,
        purpose: str,
        otp_hash: str,
        expires_at: datetime,
        nonce: str,
        key_version: int = 1,
        channel: str = "whatsapp",
        resend_count: int = 1,
        last_sent_at: datetime | None = None,
    ) -> OtpChallengeRecord: ...
    def find_latest_otp_challenge(
        self,
        *,
        phone_hash: str,
        purpose: str,
        account_id: str | None = None,
        match_account: bool = False,
    ) -> OtpChallengeRecord | None: ...
    def find_active_otp_challenge_for_update(
        self,
        *,
        phone_hash: str,
        purpose: str,
        account_id: str | None = None,
        match_account: bool = True,
    ) -> OtpChallengeRecord | None: ...
    def bump_otp_resend(
        self,
        *,
        challenge_id: str,
        channel: str,
        sent_at: datetime,
        expected_resend_count: int,
    ) -> OtpChallengeRecord | None: ...
    def mark_otp_used(
        self, challenge_id: str, used_at: datetime, *, max_attempts: int | None = None
    ) -> bool: ...
    def increment_otp_attempts(self, challenge_id: str) -> int: ...
    def insert_otp_dispatch(
        self,
        *,
        dispatch_id: str,
        challenge_id: str,
        channel: str,
        send_seq: int,
        status: str,
        created_at: datetime,
    ) -> OtpDispatchRecord: ...
    def update_otp_dispatch_status(
        self,
        *,
        dispatch_id: str,
        status: str,
        provider_ref: str | None,
        error_code: str | None,
        updated_at: datetime,
    ) -> None: ...
    def has_sent_or_ambiguous_dispatch(self, challenge_id: str) -> bool: ...

    # Recovery codes
    def insert_recovery_code_set(
        self, *, set_id: str, account_id: str, created_at: datetime
    ) -> RecoveryCodeSetRecord: ...
    def supersede_unacknowledged_recovery_sets(
        self, *, account_id: str, superseded_at: datetime
    ) -> None: ...
    def supersede_other_recovery_sets(
        self, *, account_id: str, keep_set_id: str, superseded_at: datetime
    ) -> None: ...
    def insert_recovery_code(self, *, code_id: str, set_id: str, code_hash: str) -> None: ...
    def find_recovery_set_by_id(
        self, *, account_id: str, set_id: str
    ) -> RecoveryCodeSetRecord | None: ...
    def find_recovery_set_by_id_for_update(
        self, *, account_id: str, set_id: str
    ) -> RecoveryCodeSetRecord | None: ...
    def acknowledge_recovery_set(self, set_id: str) -> bool: ...
    def find_active_recovery_set(self, account_id: str) -> RecoveryCodeSetRecord | None: ...
    def consume_recovery_code(
        self, *, set_id: str, code_hash: str, used_at: datetime
    ) -> bool: ...

    # Sessions
    def insert_session(
        self,
        *,
        session_id: str,
        account_id: str,
        session_secret_hash: str,
        device_fingerprint_hash: str | None,
        session_scope: str,
        backup_verified: bool,
        expires_at: datetime,
    ) -> SessionRecord: ...
    def find_session(self, session_id: str) -> SessionRecord | None: ...
    def list_active_sessions(self, account_id: str, now: datetime) -> tuple[SessionRecord, ...]: ...
    def revoke_session(self, session_id: str, revoked_at: datetime) -> bool: ...
    def revoke_other_sessions(
        self, *, account_id: str, keep_session_id: str, revoked_at: datetime
    ) -> int: ...
    def revoke_sessions_by_scope(
        self, *, account_id: str, session_scope: str, keep_session_id: str | None, revoked_at: datetime
    ) -> int: ...
    def update_session_access(
        self, *, session_id: str, session_scope: str, backup_verified: bool
    ) -> None: ...

    # Rate & abuse limits (phone, device, IP)
    def get_otp_rate_limit_counts(
        self, *, phone_hash: str, window_start: datetime
    ) -> tuple[int, int]: ...
    def increment_otp_dispatch(self, *, phone_hash: str, window_start: datetime) -> int: ...
    def increment_otp_attempt(self, *, phone_hash: str, window_start: datetime) -> int: ...
    def increment_abuse_counter(
        self, *, scope_kind: str, scope_key_hash: str, window_start: datetime, kind: str
    ) -> int: ...

    # DOB correction requests & restricted reviewer workflow
    def insert_dob_correction_request(
        self,
        *,
        request_id: str,
        account_id: str,
        requested_dob: date,
        reason: str,
        created_at: datetime,
    ) -> DobCorrectionRequestRecord: ...
    def find_latest_dob_correction_request(
        self, account_id: str
    ) -> DobCorrectionRequestRecord | None: ...
    def find_dob_correction_request(
        self, request_id: str
    ) -> DobCorrectionRequestRecord | None: ...
    def find_dob_correction_request_for_update(
        self, request_id: str
    ) -> DobCorrectionRequestRecord | None: ...
    def list_dob_correction_requests(
        self, *, status: str | None = None, limit: int = 50
    ) -> tuple[DobCorrectionRequestRecord, ...]: ...
    def decide_dob_correction_request(
        self,
        *,
        request_id: str,
        status: str,
        reviewed_by: str,
        reviewed_at: datetime,
        outcome_reason: str | None,
        reviewer_note: str | None,
        previous_dob: date,
    ) -> DobCorrectionRequestRecord | None: ...
    def purge_closed_dob_review_notes(self, *, cutoff: datetime) -> int: ...

    # Provisioned reviewers & access-controlled audit log
    def insert_reviewer_account(
        self, *, reviewer_id: str, reviewer_label: str, created_at: datetime
    ) -> ReviewerAccountRecord: ...
    def find_reviewer_account(self, reviewer_id: str) -> ReviewerAccountRecord | None: ...
    def revoke_reviewer_account(self, reviewer_id: str, revoked_at: datetime) -> bool: ...
    def insert_reviewer_session(
        self,
        *,
        session_id: str,
        reviewer_id: str,
        token_hash: str,
        created_at: datetime,
        expires_at: datetime,
    ) -> ReviewerSessionRecord: ...
    def find_reviewer_session_by_token_hash(
        self, token_hash: str
    ) -> ReviewerSessionRecord | None: ...
    def revoke_reviewer_session(self, session_id: str, revoked_at: datetime) -> bool: ...
    def insert_dob_review_audit_event(
        self,
        *,
        event_id: str,
        request_id: str | None,
        reviewer_id: str,
        action: str,
        occurred_at: datetime,
    ) -> DobReviewAuditEventRecord: ...
    def list_dob_review_audit_events(
        self, *, request_id: str | None = None, limit: int = 100
    ) -> tuple[DobReviewAuditEventRecord, ...]: ...


class AuthUnitOfWork(Protocol):
    def write_transaction(self) -> AbstractContextManager[AuthTransaction]: ...


@dataclass(frozen=True)
class OtpDeliveryReceipt:
    channel: str
    provider_ref: str | None = None


class OtpDispatchError(RuntimeError):
    """OTP provider reported a delivery failure."""


class OtpUnavailableError(OtpDispatchError):
    """OTP provider or requested channel is not configured for this environment."""


class OtpRateLimitedError(OtpDispatchError):
    """OTP dispatch was rate-limited by the provider."""


class OtpDispatchRejectedError(OtpDispatchError):
    """Deterministic provider rejection before message acceptance."""


class OtpDispatchAmbiguousError(OtpDispatchError):
    """Provider request timed out or lost response after potential acceptance."""


# Preserve earlier SMS names as subclasses/aliases so callers remain clean.
SmsDispatchError = OtpDispatchError
SmsUnavailableError = OtpUnavailableError
SmsRateLimitedError = OtpRateLimitedError


class OtpProvider(Protocol):
    """Send an OTP over WhatsApp or SMS without logging the OTP value or phone number."""

    def send_otp(
        self,
        *,
        phone_e164: str,
        otp_code: str,
        channel: str,
        challenge_id: str,
        send_seq: int,
    ) -> OtpDeliveryReceipt: ...


class SmsProvider(Protocol):
    """Legacy single-channel SMS protocol supported via adapter."""

    def send_otp(self, *, phone_e164: str, otp_code: str) -> None: ...


class FailClosedOtpProvider:
    """Default production OTP provider boundary when no live channel is configured."""

    def send_otp(
        self,
        *,
        phone_e164: str,
        otp_code: str,
        channel: str,
        challenge_id: str,
        send_seq: int,
    ) -> OtpDeliveryReceipt:
        raise OtpUnavailableError(
            f"Live OTP provider for channel '{channel}' is not configured for this environment."
        )


FailClosedSmsProvider = FailClosedOtpProvider


class LegacySmsProviderAdapter:
    """Wraps a simple SmsProvider (`send_otp(phone_e164, otp_code)`) as an OtpProvider."""

    def __init__(self, inner: SmsProvider) -> None:
        self._inner = inner

    def send_otp(
        self,
        *,
        phone_e164: str,
        otp_code: str,
        channel: str,
        challenge_id: str,
        send_seq: int,
    ) -> OtpDeliveryReceipt:
        if channel != "sms":
            # Only deliver on SMS when using a legacy SMS-only stub, unless explicitly wired.
            self._inner.send_otp(phone_e164=phone_e164, otp_code=otp_code)
            return OtpDeliveryReceipt(channel=channel)
        self._inner.send_otp(phone_e164=phone_e164, otp_code=otp_code)
        return OtpDeliveryReceipt(channel="sms")


@dataclass(frozen=True)
class GoogleIdentity:
    sub: str
    nonce: str


class GoogleVerificationError(RuntimeError):
    """Google token verification failed."""


class GoogleVerificationUnavailableError(GoogleVerificationError):
    """Google verifier is not configured for this environment."""


class GoogleTokenVerifier(Protocol):
    """Verify a Google ID token signature, audience, issuer, expiry, and nonce."""

    def verify(self, id_token: str, *, expected_nonce: str) -> GoogleIdentity: ...


class FailClosedGoogleTokenVerifier:
    """Default production Google verifier when no OAuth client ID is configured."""

    def verify(self, id_token: str, *, expected_nonce: str) -> GoogleIdentity:
        raise GoogleVerificationUnavailableError(
            "Google Sign-In verification is not configured for this environment."
        )
