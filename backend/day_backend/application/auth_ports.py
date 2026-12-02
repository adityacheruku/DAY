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
    display_name: str
    declared_dob: date  # Private; never expose directly in public responses or logs
    declaration_accepted_at: datetime
    onboarding_complete: bool
    created_at: datetime
    updated_at: datetime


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
    requested_dob: date
    reason: str
    status: str
    created_at: datetime


class AuthTransaction(Protocol):
    """Locked write unit-of-work for account/auth persistence."""

    def read_clock(self) -> datetime: ...

    # Accounts
    def find_account_by_phone_hash(self, phone_hash: str) -> AccountRecord | None: ...
    def find_account_by_id(self, account_id: str) -> AccountRecord | None: ...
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
    def set_account_verified_phone(
        self, *, account_id: str, phone_hash: str, verified_at: datetime
    ) -> AccountRecord: ...
    def set_account_verified_phone_if_unverified(
        self, *, account_id: str, phone_hash: str, verified_at: datetime
    ) -> AccountRecord | None: ...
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

    # OTP challenges
    def invalidate_otp_challenges(
        self, *, phone_hash: str, purpose: str, invalidated_at: datetime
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
    ) -> OtpChallengeRecord: ...
    def find_latest_otp_challenge(
        self, *, phone_hash: str, purpose: str
    ) -> OtpChallengeRecord | None: ...
    def mark_otp_used(self, challenge_id: str, used_at: datetime) -> bool: ...
    def increment_otp_attempts(self, challenge_id: str) -> int: ...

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

    # Rate limits
    def get_otp_rate_limit_counts(
        self, *, phone_hash: str, window_start: datetime
    ) -> tuple[int, int]: ...
    def increment_otp_dispatch(self, *, phone_hash: str, window_start: datetime) -> int: ...
    def increment_otp_attempt(self, *, phone_hash: str, window_start: datetime) -> int: ...

    # DOB correction requests
    def insert_dob_correction_request(
        self,
        *,
        request_id: str,
        account_id: str,
        requested_dob: date,
        reason: str,
        created_at: datetime,
    ) -> DobCorrectionRequestRecord: ...


class AuthUnitOfWork(Protocol):
    def write_transaction(self) -> AbstractContextManager[AuthTransaction]: ...


class SmsDispatchError(RuntimeError):
    """SMS provider reported a delivery failure."""


class SmsUnavailableError(SmsDispatchError):
    """SMS provider is not configured for this environment."""


class SmsRateLimitedError(SmsDispatchError):
    """SMS dispatch was rate-limited by the provider."""


class SmsProvider(Protocol):
    """Send an OTP via SMS without logging the OTP value or phone number."""

    def send_otp(self, *, phone_e164: str, otp_code: str) -> None: ...


class FailClosedSmsProvider:
    """Default production SMS boundary when no live provider is configured."""

    def send_otp(self, *, phone_e164: str, otp_code: str) -> None:
        raise SmsUnavailableError("Live SMS provider is not configured for this environment.")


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
