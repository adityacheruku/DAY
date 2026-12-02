"""Application services for account onboarding, auth, recovery, and sessions.

Orchestrates domain evaluators and persistence ports without importing HTTP,
SQL, or network packages. Never logs plaintext phone numbers, DOBs, OTPs,
recovery codes, or session secrets. Fails closed when approved AuthPolicyConfig
or live providers are not supplied.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from enum import Enum
import hmac
import uuid

from day_backend.application.auth_ports import (
    AuthDuplicateError,
    AuthPersistenceError,
    AuthStateConflictError,
    AuthTransaction,
    AuthUnitOfWork,
    FailClosedGoogleTokenVerifier,
    FailClosedSmsProvider,
    GoogleTokenVerifier,
    GoogleVerificationError,
    GoogleVerificationUnavailableError,
    SessionRecord,
    SmsDispatchError,
    SmsProvider,
    SmsRateLimitedError,
    SmsUnavailableError,
)
from day_backend.domain.auth_core import (
    AgeKind,
    OtpVerifyKind,
    OtpVerifyReason,
    StoredOtpChallenge,
    evaluate_age_declaration,
    generate_nonce,
    generate_otp_code,
    generate_recovery_codes,
    generate_session_secret,
    hash_otp,
    hash_phone_e164,
    hash_recovery_code,
    hash_session_secret,
    hmac_digest,
    normalize_phone_e164,
    otp_expires_at,
    verify_otp,
)


class VerificationStatus(Enum):
    ELIGIBLE = "eligible"
    PHONE_UNVERIFIED = "phone_unverified"
    AGE_DECLARATION_REQUIRED = "age_declaration_required"
    BACKUP_REQUIRED = "backup_required"
    NEW_DEVICE_BACKUP_REQUIRED = "new_device_backup_required"
    RECOVERY_RESTRICTED = "recovery_restricted"


@dataclass(frozen=True)
class VerifiedActorView:
    actor_id: str
    display_name: str
    declared_age: int | None
    mobile_verified: bool
    adult_declaration_accepted: bool
    verification_status: VerificationStatus
    session_id: str
    session_scope: str
    backup_established: bool
    backup_verified: bool


@dataclass(frozen=True)
class AuthPolicyConfig:
    """Explicit operational auth policy; omitted in production to fail closed."""

    otp_length: int
    otp_ttl_seconds: int
    otp_max_attempts: int
    otp_max_dispatch_per_window: int
    otp_max_attempt_per_window: int
    otp_rate_window_seconds: int
    session_ttl_days: int
    nonce_ttl_seconds: int

    def __post_init__(self) -> None:
        if not (4 <= self.otp_length <= 10):
            raise ValueError("otp_length must be between 4 and 10.")
        if not (60 <= self.otp_ttl_seconds <= 900):
            raise ValueError("otp_ttl_seconds must be between 60 and 900.")
        if not (1 <= self.otp_max_attempts <= 10):
            raise ValueError("otp_max_attempts must be between 1 and 10.")
        if self.otp_max_dispatch_per_window < 1 or self.otp_max_attempt_per_window < 1:
            raise ValueError("Rate-limit window budgets must be >= 1.")
        if not (60 <= self.otp_rate_window_seconds <= 86400):
            raise ValueError("otp_rate_window_seconds must be between 60 and 86400.")
        if self.session_ttl_days < 1 or self.nonce_ttl_seconds < 30:
            raise ValueError("Session and nonce TTLs must be positive.")


class AuthOutcome(Enum):
    APPLIED = "applied"
    REJECTED = "rejected"
    CONTENTION = "contention"


class AuthReason(Enum):
    AUTH_POLICY_UNCONFIGURED = "authentication_unavailable"
    UNDERAGE = "underage"
    INVALID_DOB = "invalid_dob"
    FUTURE_DOB = "future_dob"
    ADULT_DECLARATION_REQUIRED = "adult_declaration_required"
    INVALID_DISPLAY_NAME = "invalid_display_name"
    INVALID_PHONE = "invalid_phone"
    INVALID_INPUT = "invalid_input"
    PHONE_ALREADY_REGISTERED = "phone_already_registered"
    PHONE_ALREADY_VERIFIED = "phone_already_verified"
    PHONE_NOT_VERIFIED = "phone_not_verified"
    GOOGLE_SUB_COLLISION = "google_sub_collision"
    ACCOUNT_NOT_FOUND = "account_not_found"
    SESSION_NOT_FOUND = "session_not_found"
    SESSION_EXPIRED = "session_expired"
    SESSION_REVOKED = "session_revoked"
    SESSION_SCOPE_INVALID = "session_scope_invalid"
    OTP_EXPIRED = "otp_expired"
    OTP_USED = "otp_used"
    OTP_EXHAUSTED = "otp_exhausted"
    OTP_WRONG_CODE = "otp_wrong_code"
    OTP_MISMATCH = "otp_mismatch"
    RATE_LIMITED = "rate_limited"
    SMS_UNAVAILABLE = "sms_unavailable"
    SMS_FAILED = "sms_failed"
    GOOGLE_UNAVAILABLE = "google_unavailable"
    GOOGLE_VERIFICATION_FAILED = "google_verification_failed"
    NONCE_INVALID = "nonce_invalid"
    BACKUP_REQUIRED = "backup_required"
    BACKUP_ALREADY_ESTABLISHED = "backup_already_established"
    NO_ACTIVE_RECOVERY_SET = "no_active_recovery_set"
    RECOVERY_CODE_INVALID = "recovery_code_invalid"
    ONBOARDING_INCOMPLETE = "onboarding_incomplete"
    RECOVERY_FAILED = "recovery_failed"
    PERSISTENCE_UNAVAILABLE = "persistence_unavailable"


@dataclass(frozen=True)
class OnboardingStartResult:
    outcome: AuthOutcome
    account_id: str | None = None
    session_token: str | None = None
    session_id: str | None = None
    calculated_age: int | None = None
    reason: AuthReason | None = None


@dataclass(frozen=True)
class OtpRequestResult:
    outcome: AuthOutcome
    challenge_id: str | None = None
    expires_in_seconds: int = 0
    otp_length: int = 0
    reason: AuthReason | None = None


@dataclass(frozen=True)
class OnboardingPhoneVerifyResult:
    outcome: AuthOutcome
    phone_verified: bool = False
    next_step: str | None = None
    reason: AuthReason | None = None


@dataclass(frozen=True)
class NonceResult:
    outcome: AuthOutcome
    nonce: str | None = None
    expires_in_seconds: int = 0
    reason: AuthReason | None = None


@dataclass(frozen=True)
class SigninVerifyResult:
    outcome: AuthOutcome
    account_id: str | None = None
    session_token: str | None = None
    session_id: str | None = None
    backup_verification_required: bool = False
    backup_method: str | None = None
    next_step: str | None = None
    reason: AuthReason | None = None


@dataclass(frozen=True)
class BackupSetupResult:
    outcome: AuthOutcome
    method: str | None = None
    recovery_codes: list[str] | None = None
    set_id: str | None = None
    onboarding_complete: bool = False
    reason: AuthReason | None = None


@dataclass(frozen=True)
class SimpleAuthResult:
    outcome: AuthOutcome
    reason: AuthReason | None = None


@dataclass(frozen=True)
class SessionVerifyResult:
    outcome: AuthOutcome
    actor: VerifiedActorView | None = None
    backup_method: str | None = None
    reason: AuthReason | None = None


@dataclass(frozen=True)
class SessionSummaryView:
    session_id: str
    session_scope: str
    backup_verified: bool
    created_at: datetime
    expires_at: datetime
    is_current: bool


@dataclass(frozen=True)
class SessionListResult:
    outcome: AuthOutcome
    sessions: tuple[SessionSummaryView, ...] = ()
    reason: AuthReason | None = None


@dataclass(frozen=True)
class DobCorrectionResult:
    outcome: AuthOutcome
    request_id: str | None = None
    status: str | None = None
    reason: AuthReason | None = None


@dataclass(frozen=True)
class RecoveryStartResult:
    outcome: AuthOutcome
    session_token: str | None = None
    session_id: str | None = None
    session_scope: str | None = None
    reason: AuthReason | None = None


@dataclass(frozen=True)
class PhoneReplaceResult:
    outcome: AuthOutcome
    session_token: str | None = None
    session_id: str | None = None
    reason: AuthReason | None = None


@dataclass(frozen=True)
class PublicActorProfile:
    display_name: str
    age: int


class AuthService:
    """Orchestrates account lifecycle, OTP challenges, backup setup, recovery, and sessions."""

    def __init__(
        self,
        uow: AuthUnitOfWork,
        *,
        secret_pepper: bytes,
        policy: AuthPolicyConfig | None = None,
        sms_provider: SmsProvider | None = None,
        google_verifier: GoogleTokenVerifier | None = None,
    ) -> None:
        if len(secret_pepper) < 16:
            raise ValueError("secret_pepper must be at least 16 bytes.")
        self._uow = uow
        self._pepper = secret_pepper
        self._policy = policy
        self._sms: SmsProvider = sms_provider or FailClosedSmsProvider()
        self._google: GoogleTokenVerifier = google_verifier or FailClosedGoogleTokenVerifier()

    def _require_policy(self) -> AuthPolicyConfig | None:
        return self._policy

    def _issue_session(
        self,
        tx: AuthTransaction,
        *,
        account_id: str,
        session_scope: str,
        backup_verified: bool,
        device_fingerprint: str | None,
        now: datetime,
        policy: AuthPolicyConfig,
    ) -> tuple[SessionRecord, str]:
        session_id = str(uuid.uuid4())
        secret = generate_session_secret()
        secret_hash = hash_session_secret(secret, self._pepper)
        fp_hash = (
            hmac_digest(self._pepper, "device", device_fingerprint.strip())
            if device_fingerprint and device_fingerprint.strip()
            else None
        )
        rec = tx.insert_session(
            session_id=session_id,
            account_id=account_id,
            session_secret_hash=secret_hash,
            device_fingerprint_hash=fp_hash,
            session_scope=session_scope,
            backup_verified=backup_verified,
            expires_at=now + timedelta(days=policy.session_ttl_days),
        )
        return rec, f"{session_id}.{secret}"

    def _hash_phone_safe(self, phone_e164: str) -> tuple[str, str] | None:
        try:
            normalized = normalize_phone_e164(phone_e164)
        except ValueError:
            return None
        return normalized, hash_phone_e164(normalized, self._pepper)

    def start_onboarding(
        self,
        *,
        display_name: str,
        declared_dob: date,
        adult_declaration_accepted: bool,
        device_fingerprint: str | None = None,
    ) -> OnboardingStartResult:
        policy = self._require_policy()
        if policy is None:
            return OnboardingStartResult(
                outcome=AuthOutcome.REJECTED,
                reason=AuthReason.AUTH_POLICY_UNCONFIGURED,
            )
        if not adult_declaration_accepted:
            return OnboardingStartResult(
                outcome=AuthOutcome.REJECTED,
                reason=AuthReason.ADULT_DECLARATION_REQUIRED,
            )
        cleaned_name = display_name.strip()
        if not cleaned_name or len(cleaned_name) > 100:
            return OnboardingStartResult(
                outcome=AuthOutcome.REJECTED,
                reason=AuthReason.INVALID_DISPLAY_NAME,
            )

        try:
            with self._uow.write_transaction() as tx:
                now = tx.read_clock()
                age_eval = evaluate_age_declaration(declared_dob, now)
                if age_eval.kind is AgeKind.REJECTED:
                    reason_map = {
                        "underage": AuthReason.UNDERAGE,
                        "invalid_dob": AuthReason.INVALID_DOB,
                        "future_dob": AuthReason.FUTURE_DOB,
                    }
                    return OnboardingStartResult(
                        outcome=AuthOutcome.REJECTED,
                        reason=reason_map.get(
                            age_eval.reason.value if age_eval.reason else "",
                            AuthReason.INVALID_DOB,
                        ),
                    )
                account = tx.insert_account(
                    account_id=str(uuid.uuid4()),
                    display_name=cleaned_name,
                    declared_dob=declared_dob,
                    declaration_accepted_at=now,
                )
                session, token = self._issue_session(
                    tx,
                    account_id=account.account_id,
                    session_scope="onboarding",
                    backup_verified=False,
                    device_fingerprint=device_fingerprint,
                    now=now,
                    policy=policy,
                )
                return OnboardingStartResult(
                    outcome=AuthOutcome.APPLIED,
                    account_id=account.account_id,
                    session_token=token,
                    session_id=session.session_id,
                    calculated_age=age_eval.calculated_age,
                )
        except AuthPersistenceError:
            return OnboardingStartResult(
                outcome=AuthOutcome.CONTENTION,
                reason=AuthReason.PERSISTENCE_UNAVAILABLE,
            )

    def request_onboarding_phone_otp(
        self,
        *,
        account_id: str,
        session_scope: str,
        phone_e164: str,
    ) -> OtpRequestResult:
        policy = self._require_policy()
        if policy is None:
            return OtpRequestResult(
                outcome=AuthOutcome.REJECTED,
                reason=AuthReason.AUTH_POLICY_UNCONFIGURED,
            )
        if session_scope != "onboarding":
            return OtpRequestResult(
                outcome=AuthOutcome.REJECTED,
                reason=AuthReason.SESSION_SCOPE_INVALID,
            )
        parsed = self._hash_phone_safe(phone_e164)
        if parsed is None:
            return OtpRequestResult(
                outcome=AuthOutcome.REJECTED,
                reason=AuthReason.INVALID_PHONE,
            )
        normalized_e164, phone_hash = parsed

        # PR22-R1 / PR22-C1: commit challenge first, then dispatch SMS outside transaction locks.
        prepared_challenge_id: str | None = None
        otp_code: str | None = None
        try:
            with self._uow.write_transaction() as tx:
                now = tx.read_clock()
                account = tx.find_account_by_id_for_update(account_id)
                if account is None:
                    return OtpRequestResult(
                        outcome=AuthOutcome.REJECTED,
                        reason=AuthReason.ACCOUNT_NOT_FOUND,
                    )
                if account.phone_hash is not None or account.phone_verified_at is not None:
                    return OtpRequestResult(
                        outcome=AuthOutcome.REJECTED,
                        reason=AuthReason.PHONE_ALREADY_VERIFIED,
                    )
                prep = self._prepare_otp_in_tx(
                    tx,
                    now=now,
                    phone_hash=phone_hash,
                    purpose="phone_verify",
                    account_id=account_id,
                    policy=policy,
                )
                if isinstance(prep, OtpRequestResult):
                    return prep
                prepared_challenge_id, otp_code = prep
        except AuthPersistenceError:
            return OtpRequestResult(
                outcome=AuthOutcome.CONTENTION,
                reason=AuthReason.PERSISTENCE_UNAVAILABLE,
            )

        assert prepared_challenge_id is not None and otp_code is not None
        return self._deliver_committed_otp(
            challenge_id=prepared_challenge_id,
            phone_e164=normalized_e164,
            otp_code=otp_code,
            policy=policy,
        )

    def verify_onboarding_phone_otp(
        self,
        *,
        account_id: str,
        session_scope: str,
        phone_e164: str,
        otp_code: str,
    ) -> OnboardingPhoneVerifyResult:
        policy = self._require_policy()
        if policy is None:
            return OnboardingPhoneVerifyResult(
                outcome=AuthOutcome.REJECTED,
                reason=AuthReason.AUTH_POLICY_UNCONFIGURED,
            )
        if session_scope != "onboarding":
            return OnboardingPhoneVerifyResult(
                outcome=AuthOutcome.REJECTED,
                reason=AuthReason.SESSION_SCOPE_INVALID,
            )
        parsed = self._hash_phone_safe(phone_e164)
        if parsed is None:
            return OnboardingPhoneVerifyResult(
                outcome=AuthOutcome.REJECTED,
                reason=AuthReason.INVALID_PHONE,
            )
        _, phone_hash = parsed

        try:
            with self._uow.write_transaction() as tx:
                # Evaluate expiry and rate limits using time observed after the lock wait.
                account = tx.find_account_by_id_for_update(account_id)
                now = tx.read_clock()
                if account is None:
                    return OnboardingPhoneVerifyResult(
                        outcome=AuthOutcome.REJECTED,
                        reason=AuthReason.ACCOUNT_NOT_FOUND,
                    )
                if account.phone_hash is not None or account.phone_verified_at is not None:
                    return OnboardingPhoneVerifyResult(
                        outcome=AuthOutcome.REJECTED,
                        reason=AuthReason.PHONE_ALREADY_VERIFIED,
                    )

                window_start = _otp_window_start(
                    now, window_seconds=policy.otp_rate_window_seconds
                )
                attempt_count = tx.increment_otp_attempt(
                    phone_hash=phone_hash, window_start=window_start
                )
                if attempt_count > policy.otp_max_attempt_per_window:
                    return OnboardingPhoneVerifyResult(
                        outcome=AuthOutcome.REJECTED,
                        reason=AuthReason.RATE_LIMITED,
                    )

                challenge = tx.find_latest_otp_challenge(
                    phone_hash=phone_hash, purpose="phone_verify"
                )
                if challenge is None:
                    return OnboardingPhoneVerifyResult(
                        outcome=AuthOutcome.REJECTED,
                        reason=AuthReason.OTP_MISMATCH,
                    )

                # A rate-limit row lock may also have delayed this transaction.
                now = tx.read_clock()
                verdict = verify_otp(
                    StoredOtpChallenge(
                        account_id=challenge.account_id,
                        phone_hash=challenge.phone_hash,
                        purpose=challenge.purpose,
                        otp_hash=challenge.otp_hash,
                        expires_at=challenge.expires_at,
                        invalidated_at=challenge.invalidated_at,
                        used_at=challenge.used_at,
                        attempt_count=challenge.attempt_count,
                        nonce=challenge.nonce,
                    ),
                    candidate_otp=otp_code,
                    phone_hash=phone_hash,
                    purpose="phone_verify",
                    pepper=self._pepper,
                    evaluated_at=now,
                    otp_length=policy.otp_length,
                    max_attempts=policy.otp_max_attempts,
                    expected_account_id=account_id,
                )
                if verdict.kind is OtpVerifyKind.REJECTED:
                    tx.increment_otp_attempts(challenge.challenge_id)
                    return OnboardingPhoneVerifyResult(
                        outcome=AuthOutcome.REJECTED,
                        reason=_map_otp_reject_reason(verdict.reason),
                    )

                if not tx.mark_otp_used(challenge.challenge_id, now):
                    return OnboardingPhoneVerifyResult(
                        outcome=AuthOutcome.REJECTED,
                        reason=AuthReason.OTP_USED,
                    )

                existing = tx.find_account_by_phone_hash(phone_hash)
                if existing is not None and existing.account_id != account_id:
                    return OnboardingPhoneVerifyResult(
                        outcome=AuthOutcome.REJECTED,
                        reason=AuthReason.PHONE_ALREADY_REGISTERED,
                    )

                updated = tx.set_account_verified_phone_if_unverified(
                    account_id=account_id, phone_hash=phone_hash, verified_at=now
                )
                if updated is None:
                    raise AuthStateConflictError("Phone already verified concurrently")
                return OnboardingPhoneVerifyResult(
                    outcome=AuthOutcome.APPLIED,
                    phone_verified=True,
                    next_step="backup_setup",
                )
        except AuthStateConflictError:
            return OnboardingPhoneVerifyResult(
                outcome=AuthOutcome.REJECTED,
                reason=AuthReason.PHONE_ALREADY_VERIFIED,
            )
        except AuthDuplicateError:
            return OnboardingPhoneVerifyResult(
                outcome=AuthOutcome.REJECTED,
                reason=AuthReason.PHONE_ALREADY_REGISTERED,
            )
        except AuthPersistenceError:
            return OnboardingPhoneVerifyResult(
                outcome=AuthOutcome.CONTENTION,
                reason=AuthReason.PERSISTENCE_UNAVAILABLE,
            )

    def issue_auth_nonce(
        self,
        *,
        purpose: str,
        account_id: str | None = None,
    ) -> NonceResult:
        policy = self._require_policy()
        if policy is None:
            return NonceResult(
                outcome=AuthOutcome.REJECTED,
                reason=AuthReason.AUTH_POLICY_UNCONFIGURED,
            )
        if purpose not in ("link_google", "new_device_backup", "recovery_start"):
            return NonceResult(outcome=AuthOutcome.REJECTED, reason=AuthReason.INVALID_INPUT)
        if purpose in ("link_google", "new_device_backup") and account_id is None:
            return NonceResult(outcome=AuthOutcome.REJECTED, reason=AuthReason.SESSION_SCOPE_INVALID)

        nonce = generate_nonce()
        try:
            with self._uow.write_transaction() as tx:
                now = tx.read_clock()
                tx.insert_auth_nonce(
                    nonce=nonce,
                    account_id=account_id,
                    purpose=purpose,
                    expires_at=now + timedelta(seconds=policy.nonce_ttl_seconds),
                )
            return NonceResult(
                outcome=AuthOutcome.APPLIED,
                nonce=nonce,
                expires_in_seconds=policy.nonce_ttl_seconds,
            )
        except AuthPersistenceError:
            return NonceResult(
                outcome=AuthOutcome.CONTENTION,
                reason=AuthReason.PERSISTENCE_UNAVAILABLE,
            )

    def link_google_backup(
        self,
        *,
        account_id: str,
        session_id: str,
        session_scope: str,
        id_token: str,
        nonce: str,
    ) -> BackupSetupResult:
        if self._require_policy() is None:
            return BackupSetupResult(
                outcome=AuthOutcome.REJECTED,
                reason=AuthReason.AUTH_POLICY_UNCONFIGURED,
            )
        if session_scope != "onboarding":
            return BackupSetupResult(
                outcome=AuthOutcome.REJECTED,
                reason=AuthReason.SESSION_SCOPE_INVALID,
            )

        try:
            identity = self._google.verify(id_token, expected_nonce=nonce)
        except GoogleVerificationUnavailableError:
            return BackupSetupResult(
                outcome=AuthOutcome.REJECTED,
                reason=AuthReason.GOOGLE_UNAVAILABLE,
            )
        except GoogleVerificationError:
            return BackupSetupResult(
                outcome=AuthOutcome.REJECTED,
                reason=AuthReason.GOOGLE_VERIFICATION_FAILED,
            )

        try:
            with self._uow.write_transaction() as tx:
                now = tx.read_clock()
                # PR22-R5: serialize recovery set generation/acknowledgment on account row.
                account = tx.find_account_by_id_for_update(account_id)
                if account is None:
                    return BackupSetupResult(
                        outcome=AuthOutcome.REJECTED, reason=AuthReason.ACCOUNT_NOT_FOUND
                    )
                if account.phone_hash is None or account.phone_verified_at is None:
                    return BackupSetupResult(
                        outcome=AuthOutcome.REJECTED, reason=AuthReason.PHONE_NOT_VERIFIED
                    )
                if account.onboarding_complete or tx.get_backup_method(account_id) is not None:
                    return BackupSetupResult(
                        outcome=AuthOutcome.REJECTED,
                        reason=AuthReason.BACKUP_ALREADY_ESTABLISHED,
                    )

                if not tx.consume_auth_nonce(
                    nonce=nonce, account_id=account_id, purpose="link_google", used_at=now
                ):
                    return BackupSetupResult(
                        outcome=AuthOutcome.REJECTED, reason=AuthReason.NONCE_INVALID
                    )

                existing_owner = tx.find_account_by_google_sub(identity.sub)
                if existing_owner is not None and existing_owner.account_id != account_id:
                    return BackupSetupResult(
                        outcome=AuthOutcome.REJECTED,
                        reason=AuthReason.GOOGLE_SUB_COLLISION,
                    )

                tx.insert_google_link(
                    account_id=account_id,
                    google_sub=identity.sub,
                    nonce_used=nonce,
                    linked_at=now,
                )
                tx.upsert_backup_method(
                    account_id=account_id, method="google", established_at=now
                )
                tx.mark_onboarding_complete(account_id, now)
                tx.update_session_access(
                    session_id=session_id, session_scope="full", backup_verified=True
                )
                # PR22-R1: revoke all other onboarding sessions once onboarding completes.
                tx.revoke_sessions_by_scope(
                    account_id=account_id,
                    session_scope="onboarding",
                    keep_session_id=session_id,
                    revoked_at=now,
                )
                return BackupSetupResult(
                    outcome=AuthOutcome.APPLIED,
                    method="google",
                    onboarding_complete=True,
                )
        except AuthDuplicateError:
            return BackupSetupResult(
                outcome=AuthOutcome.REJECTED,
                reason=AuthReason.GOOGLE_SUB_COLLISION,
            )
        except AuthPersistenceError:
            return BackupSetupResult(
                outcome=AuthOutcome.CONTENTION,
                reason=AuthReason.PERSISTENCE_UNAVAILABLE,
            )

    def generate_recovery_codes(
        self,
        *,
        account_id: str,
        session_scope: str,
    ) -> BackupSetupResult:
        if self._require_policy() is None:
            return BackupSetupResult(
                outcome=AuthOutcome.REJECTED,
                reason=AuthReason.AUTH_POLICY_UNCONFIGURED,
            )
        if session_scope not in ("onboarding", "full"):
            return BackupSetupResult(
                outcome=AuthOutcome.REJECTED,
                reason=AuthReason.SESSION_SCOPE_INVALID,
            )

        try:
            with self._uow.write_transaction() as tx:
                now = tx.read_clock()
                # PR22-R5: serialize recovery set generation/acknowledgment on account row.
                account = tx.find_account_by_id_for_update(account_id)
                if account is None:
                    return BackupSetupResult(
                        outcome=AuthOutcome.REJECTED, reason=AuthReason.ACCOUNT_NOT_FOUND
                    )
                if account.phone_hash is None or account.phone_verified_at is None:
                    return BackupSetupResult(
                        outcome=AuthOutcome.REJECTED, reason=AuthReason.PHONE_NOT_VERIFIED
                    )
                if session_scope == "onboarding" and account.onboarding_complete:
                    return BackupSetupResult(
                        outcome=AuthOutcome.REJECTED, reason=AuthReason.SESSION_SCOPE_INVALID
                    )
                existing_backup = tx.get_backup_method(account_id)
                if existing_backup is not None and existing_backup.method == "google":
                    return BackupSetupResult(
                        outcome=AuthOutcome.REJECTED,
                        reason=AuthReason.BACKUP_ALREADY_ESTABLISHED,
                    )

                # PR22-R5: supersede only unacknowledged pending sets; preserve the working
                # acknowledged backup set until the replacement set is explicitly acknowledged.
                tx.supersede_unacknowledged_recovery_sets(account_id=account_id, superseded_at=now)
                plain_codes = generate_recovery_codes()
                set_id = str(uuid.uuid4())
                tx.insert_recovery_code_set(
                    set_id=set_id, account_id=account_id, created_at=now
                )
                for code in plain_codes:
                    tx.insert_recovery_code(
                        code_id=str(uuid.uuid4()),
                        set_id=set_id,
                        code_hash=hash_recovery_code(code, self._pepper),
                    )
                return BackupSetupResult(
                    outcome=AuthOutcome.APPLIED,
                    method="recovery_codes",
                    recovery_codes=plain_codes,
                    set_id=set_id,
                    onboarding_complete=account.onboarding_complete,
                )
        except AuthPersistenceError:
            return BackupSetupResult(
                outcome=AuthOutcome.CONTENTION,
                reason=AuthReason.PERSISTENCE_UNAVAILABLE,
            )

    def acknowledge_recovery_codes(
        self,
        *,
        account_id: str,
        session_id: str,
        session_scope: str,
        set_id: str,
    ) -> BackupSetupResult:
        if self._require_policy() is None:
            return BackupSetupResult(
                outcome=AuthOutcome.REJECTED,
                reason=AuthReason.AUTH_POLICY_UNCONFIGURED,
            )
        if session_scope not in ("onboarding", "full"):
            return BackupSetupResult(
                outcome=AuthOutcome.REJECTED,
                reason=AuthReason.SESSION_SCOPE_INVALID,
            )
        if not set_id or not set_id.strip():
            return BackupSetupResult(
                outcome=AuthOutcome.REJECTED,
                reason=AuthReason.INVALID_INPUT,
            )
        try:
            uuid.UUID(set_id.strip())
        except ValueError:
            return BackupSetupResult(
                outcome=AuthOutcome.REJECTED,
                reason=AuthReason.INVALID_INPUT,
            )
        clean_set_id = set_id.strip()

        try:
            with self._uow.write_transaction() as tx:
                now = tx.read_clock()
                # PR22-R5: serialize recovery set generation/acknowledgment on account row.
                account = tx.find_account_by_id_for_update(account_id)
                if account is None:
                    return BackupSetupResult(
                        outcome=AuthOutcome.REJECTED, reason=AuthReason.ACCOUNT_NOT_FOUND
                    )
                if account.phone_hash is None or account.phone_verified_at is None:
                    return BackupSetupResult(
                        outcome=AuthOutcome.REJECTED, reason=AuthReason.PHONE_NOT_VERIFIED
                    )
                # PR22-R1: A retained onboarding session MUST NOT elevate once onboarding completed.
                if session_scope == "onboarding" and (
                    account.onboarding_complete or tx.get_backup_method(account_id) is not None
                ):
                    return BackupSetupResult(
                        outcome=AuthOutcome.REJECTED,
                        reason=AuthReason.SESSION_SCOPE_INVALID,
                    )

                # PR22-R5: Lock exact displayed set_id and verify it belongs to this account & is unsuperseded.
                target_set = tx.find_recovery_set_by_id_for_update(
                    account_id=account_id, set_id=clean_set_id
                )
                if target_set is None or target_set.superseded_at is not None:
                    return BackupSetupResult(
                        outcome=AuthOutcome.REJECTED,
                        reason=AuthReason.NO_ACTIVE_RECOVERY_SET,
                    )

                tx.supersede_other_recovery_sets(
                    account_id=account_id, keep_set_id=clean_set_id, superseded_at=now
                )
                if not tx.acknowledge_recovery_set(clean_set_id):
                    raise AuthStateConflictError("Target recovery code set was superseded")
                tx.upsert_backup_method(
                    account_id=account_id, method="recovery_codes", established_at=now
                )
                tx.mark_onboarding_complete(account_id, now)
                if session_scope == "onboarding":
                    tx.update_session_access(
                        session_id=session_id, session_scope="full", backup_verified=True
                    )
                    tx.revoke_sessions_by_scope(
                        account_id=account_id,
                        session_scope="onboarding",
                        keep_session_id=session_id,
                        revoked_at=now,
                    )
                return BackupSetupResult(
                    outcome=AuthOutcome.APPLIED,
                    method="recovery_codes",
                    set_id=clean_set_id,
                    onboarding_complete=True,
                )
        except AuthStateConflictError:
            return BackupSetupResult(
                outcome=AuthOutcome.REJECTED,
                reason=AuthReason.NO_ACTIVE_RECOVERY_SET,
            )
        except AuthPersistenceError:
            return BackupSetupResult(
                outcome=AuthOutcome.CONTENTION,
                reason=AuthReason.PERSISTENCE_UNAVAILABLE,
            )

    def request_signin_otp(self, *, phone_e164: str) -> OtpRequestResult:
        """Stage-1 uniform OTP request for sign-in (never reveals account existence)."""
        policy = self._require_policy()
        if policy is None:
            return OtpRequestResult(
                outcome=AuthOutcome.REJECTED,
                reason=AuthReason.AUTH_POLICY_UNCONFIGURED,
            )
        parsed = self._hash_phone_safe(phone_e164)
        if parsed is None:
            return OtpRequestResult(outcome=AuthOutcome.REJECTED, reason=AuthReason.INVALID_PHONE)
        normalized_e164, phone_hash = parsed

        prepared_challenge_id: str | None = None
        otp_code: str | None = None
        try:
            with self._uow.write_transaction() as tx:
                now = tx.read_clock()
                account = tx.find_account_by_phone_hash(phone_hash)
                window_start = _otp_window_start(
                    now, window_seconds=policy.otp_rate_window_seconds
                )
                dispatch_count = tx.increment_otp_dispatch(
                    phone_hash=phone_hash, window_start=window_start
                )
                if dispatch_count > policy.otp_max_dispatch_per_window:
                    return OtpRequestResult(
                        outcome=AuthOutcome.REJECTED, reason=AuthReason.RATE_LIMITED
                    )
                if account is None:
                    return OtpRequestResult(
                        outcome=AuthOutcome.APPLIED,
                        challenge_id=str(uuid.uuid4()),
                        expires_in_seconds=policy.otp_ttl_seconds,
                        otp_length=policy.otp_length,
                    )

                prep = self._prepare_otp_in_tx(
                    tx,
                    now=now,
                    phone_hash=phone_hash,
                    purpose="new_device",
                    account_id=account.account_id,
                    policy=policy,
                    already_counted_dispatch=True,
                )
                if isinstance(prep, OtpRequestResult):
                    return prep
                prepared_challenge_id, otp_code = prep
        except AuthPersistenceError:
            return OtpRequestResult(
                outcome=AuthOutcome.CONTENTION,
                reason=AuthReason.PERSISTENCE_UNAVAILABLE,
            )

        assert prepared_challenge_id is not None and otp_code is not None
        return self._deliver_committed_otp(
            challenge_id=prepared_challenge_id,
            phone_e164=normalized_e164,
            otp_code=otp_code,
            policy=policy,
        )

    def verify_signin_otp(
        self,
        *,
        phone_e164: str,
        otp_code: str,
        device_fingerprint: str | None = None,
    ) -> SigninVerifyResult:
        policy = self._require_policy()
        if policy is None:
            return SigninVerifyResult(
                outcome=AuthOutcome.REJECTED,
                reason=AuthReason.AUTH_POLICY_UNCONFIGURED,
            )
        parsed = self._hash_phone_safe(phone_e164)
        if parsed is None:
            return SigninVerifyResult(outcome=AuthOutcome.REJECTED, reason=AuthReason.INVALID_PHONE)
        _, phone_hash = parsed

        try:
            with self._uow.write_transaction() as tx:
                now = tx.read_clock()
                window_start = _otp_window_start(
                    now, window_seconds=policy.otp_rate_window_seconds
                )
                attempt_count = tx.increment_otp_attempt(
                    phone_hash=phone_hash, window_start=window_start
                )
                if attempt_count > policy.otp_max_attempt_per_window:
                    return SigninVerifyResult(
                        outcome=AuthOutcome.REJECTED, reason=AuthReason.RATE_LIMITED
                    )

                challenge = tx.find_latest_otp_challenge(
                    phone_hash=phone_hash, purpose="new_device"
                )
                if challenge is None:
                    return SigninVerifyResult(
                        outcome=AuthOutcome.REJECTED, reason=AuthReason.OTP_MISMATCH
                    )

                verdict = verify_otp(
                    StoredOtpChallenge(
                        account_id=challenge.account_id,
                        phone_hash=challenge.phone_hash,
                        purpose=challenge.purpose,
                        otp_hash=challenge.otp_hash,
                        expires_at=challenge.expires_at,
                        invalidated_at=challenge.invalidated_at,
                        used_at=challenge.used_at,
                        attempt_count=challenge.attempt_count,
                        nonce=challenge.nonce,
                    ),
                    candidate_otp=otp_code,
                    phone_hash=phone_hash,
                    purpose="new_device",
                    pepper=self._pepper,
                    evaluated_at=now,
                    otp_length=policy.otp_length,
                    max_attempts=policy.otp_max_attempts,
                )
                if verdict.kind is OtpVerifyKind.REJECTED:
                    tx.increment_otp_attempts(challenge.challenge_id)
                    return SigninVerifyResult(
                        outcome=AuthOutcome.REJECTED,
                        reason=_map_otp_reject_reason(verdict.reason),
                    )
                if not tx.mark_otp_used(challenge.challenge_id, now):
                    return SigninVerifyResult(
                        outcome=AuthOutcome.REJECTED, reason=AuthReason.OTP_USED
                    )

                account = tx.find_account_by_phone_hash(phone_hash)
                if account is None:
                    return SigninVerifyResult(
                        outcome=AuthOutcome.REJECTED, reason=AuthReason.ACCOUNT_NOT_FOUND
                    )

                backup = tx.get_backup_method(account.account_id)
                if not account.onboarding_complete or backup is None:
                    # PR22-R1: invalidate any earlier onboarding sessions when issuing a new one.
                    tx.revoke_sessions_by_scope(
                        account_id=account.account_id,
                        session_scope="onboarding",
                        keep_session_id=None,
                        revoked_at=now,
                    )
                    session, token = self._issue_session(
                        tx,
                        account_id=account.account_id,
                        session_scope="onboarding",
                        backup_verified=False,
                        device_fingerprint=device_fingerprint,
                        now=now,
                        policy=policy,
                    )
                    return SigninVerifyResult(
                        outcome=AuthOutcome.APPLIED,
                        account_id=account.account_id,
                        session_token=token,
                        session_id=session.session_id,
                        backup_verification_required=False,
                        backup_method=None,
                        next_step="backup_setup",
                    )

                session, token = self._issue_session(
                    tx,
                    account_id=account.account_id,
                    session_scope="new_device_pending_backup",
                    backup_verified=False,
                    device_fingerprint=device_fingerprint,
                    now=now,
                    policy=policy,
                )
                return SigninVerifyResult(
                    outcome=AuthOutcome.APPLIED,
                    account_id=account.account_id,
                    session_token=token,
                    session_id=session.session_id,
                    backup_verification_required=True,
                    backup_method=backup.method,
                    next_step="verify_backup",
                )
        except AuthPersistenceError:
            return SigninVerifyResult(
                outcome=AuthOutcome.CONTENTION,
                reason=AuthReason.PERSISTENCE_UNAVAILABLE,
            )

    def verify_new_device_backup(
        self,
        *,
        session_id: str,
        account_id: str,
        session_scope: str,
        google_id_token: str | None = None,
        nonce: str | None = None,
        recovery_code: str | None = None,
    ) -> SimpleAuthResult:
        if self._require_policy() is None:
            return SimpleAuthResult(
                outcome=AuthOutcome.REJECTED, reason=AuthReason.AUTH_POLICY_UNCONFIGURED
            )
        if session_scope != "new_device_pending_backup":
            return SimpleAuthResult(
                outcome=AuthOutcome.REJECTED, reason=AuthReason.SESSION_SCOPE_INVALID
            )

        try:
            with self._uow.write_transaction() as tx:
                now = tx.read_clock()
                backup = tx.get_backup_method(account_id)
                if backup is None:
                    return SimpleAuthResult(
                        outcome=AuthOutcome.REJECTED, reason=AuthReason.BACKUP_REQUIRED
                    )

                if backup.method == "google":
                    if not google_id_token or not nonce:
                        return SimpleAuthResult(
                            outcome=AuthOutcome.REJECTED, reason=AuthReason.INVALID_INPUT
                        )
                    try:
                        identity = self._google.verify(google_id_token, expected_nonce=nonce)
                    except GoogleVerificationUnavailableError:
                        return SimpleAuthResult(
                            outcome=AuthOutcome.REJECTED, reason=AuthReason.GOOGLE_UNAVAILABLE
                        )
                    except GoogleVerificationError:
                        return SimpleAuthResult(
                            outcome=AuthOutcome.REJECTED,
                            reason=AuthReason.GOOGLE_VERIFICATION_FAILED,
                        )
                    if not tx.consume_auth_nonce(
                        nonce=nonce,
                        account_id=account_id,
                        purpose="new_device_backup",
                        used_at=now,
                    ):
                        return SimpleAuthResult(
                            outcome=AuthOutcome.REJECTED, reason=AuthReason.NONCE_INVALID
                        )
                    linked = tx.find_account_by_google_sub(identity.sub)
                    if linked is None or linked.account_id != account_id:
                        return SimpleAuthResult(
                            outcome=AuthOutcome.REJECTED,
                            reason=AuthReason.GOOGLE_VERIFICATION_FAILED,
                        )
                else:
                    if not recovery_code or not recovery_code.strip():
                        return SimpleAuthResult(
                            outcome=AuthOutcome.REJECTED, reason=AuthReason.INVALID_INPUT
                        )
                    active_set = tx.find_active_recovery_set(account_id)
                    if active_set is None or not active_set.acknowledged:
                        return SimpleAuthResult(
                            outcome=AuthOutcome.REJECTED,
                            reason=AuthReason.NO_ACTIVE_RECOVERY_SET,
                        )
                    consumed = tx.consume_recovery_code(
                        set_id=active_set.set_id,
                        code_hash=hash_recovery_code(recovery_code, self._pepper),
                        used_at=now,
                    )
                    if not consumed:
                        return SimpleAuthResult(
                            outcome=AuthOutcome.REJECTED,
                            reason=AuthReason.RECOVERY_CODE_INVALID,
                        )

                tx.update_session_access(
                    session_id=session_id, session_scope="full", backup_verified=True
                )
                return SimpleAuthResult(outcome=AuthOutcome.APPLIED)
        except AuthPersistenceError:
            return SimpleAuthResult(
                outcome=AuthOutcome.CONTENTION,
                reason=AuthReason.PERSISTENCE_UNAVAILABLE,
            )

    def start_recovery(
        self,
        *,
        method: str,
        google_id_token: str | None = None,
        nonce: str | None = None,
        phone_e164: str | None = None,
        recovery_code: str | None = None,
        device_fingerprint: str | None = None,
    ) -> RecoveryStartResult:
        policy = self._require_policy()
        if policy is None:
            return RecoveryStartResult(
                outcome=AuthOutcome.REJECTED, reason=AuthReason.AUTH_POLICY_UNCONFIGURED
            )
        if method == "google":
            if not google_id_token or not nonce:
                return RecoveryStartResult(
                    outcome=AuthOutcome.REJECTED, reason=AuthReason.INVALID_INPUT
                )
            try:
                identity = self._google.verify(google_id_token, expected_nonce=nonce)
            except GoogleVerificationUnavailableError:
                return RecoveryStartResult(
                    outcome=AuthOutcome.REJECTED, reason=AuthReason.GOOGLE_UNAVAILABLE
                )
            except GoogleVerificationError:
                return RecoveryStartResult(
                    outcome=AuthOutcome.REJECTED, reason=AuthReason.RECOVERY_FAILED
                )

            try:
                with self._uow.write_transaction() as tx:
                    now = tx.read_clock()
                    if not tx.consume_auth_nonce(
                        nonce=nonce,
                        account_id=None,
                        purpose="recovery_start",
                        used_at=now,
                    ):
                        return RecoveryStartResult(
                            outcome=AuthOutcome.REJECTED, reason=AuthReason.NONCE_INVALID
                        )
                    account = tx.find_account_by_google_sub(identity.sub)
                    if account is None:
                        return RecoveryStartResult(
                            outcome=AuthOutcome.REJECTED, reason=AuthReason.RECOVERY_FAILED
                        )
                    session, token = self._issue_session(
                        tx,
                        account_id=account.account_id,
                        session_scope="recovery_restricted",
                        backup_verified=True,
                        device_fingerprint=device_fingerprint,
                        now=now,
                        policy=policy,
                    )
                    return RecoveryStartResult(
                        outcome=AuthOutcome.APPLIED,
                        session_token=token,
                        session_id=session.session_id,
                        session_scope="recovery_restricted",
                    )
            except AuthPersistenceError:
                return RecoveryStartResult(
                    outcome=AuthOutcome.CONTENTION,
                    reason=AuthReason.PERSISTENCE_UNAVAILABLE,
                )

        if method == "recovery_codes":
            if not phone_e164 or not recovery_code:
                return RecoveryStartResult(
                    outcome=AuthOutcome.REJECTED, reason=AuthReason.INVALID_INPUT
                )
            parsed = self._hash_phone_safe(phone_e164)
            if parsed is None:
                return RecoveryStartResult(
                    outcome=AuthOutcome.REJECTED, reason=AuthReason.INVALID_PHONE
                )
            _, phone_hash = parsed
            try:
                with self._uow.write_transaction() as tx:
                    now = tx.read_clock()
                    account = tx.find_account_by_phone_hash(phone_hash)
                    if account is None:
                        return RecoveryStartResult(
                            outcome=AuthOutcome.REJECTED, reason=AuthReason.RECOVERY_FAILED
                        )
                    active_set = tx.find_active_recovery_set(account.account_id)
                    if active_set is None or not active_set.acknowledged:
                        return RecoveryStartResult(
                            outcome=AuthOutcome.REJECTED, reason=AuthReason.RECOVERY_FAILED
                        )
                    consumed = tx.consume_recovery_code(
                        set_id=active_set.set_id,
                        code_hash=hash_recovery_code(recovery_code, self._pepper),
                        used_at=now,
                    )
                    if not consumed:
                        return RecoveryStartResult(
                            outcome=AuthOutcome.REJECTED, reason=AuthReason.RECOVERY_FAILED
                        )
                    session, token = self._issue_session(
                        tx,
                        account_id=account.account_id,
                        session_scope="recovery_restricted",
                        backup_verified=True,
                        device_fingerprint=device_fingerprint,
                        now=now,
                        policy=policy,
                    )
                    return RecoveryStartResult(
                        outcome=AuthOutcome.APPLIED,
                        session_token=token,
                        session_id=session.session_id,
                        session_scope="recovery_restricted",
                    )
            except AuthPersistenceError:
                return RecoveryStartResult(
                    outcome=AuthOutcome.CONTENTION,
                    reason=AuthReason.PERSISTENCE_UNAVAILABLE,
                )

        return RecoveryStartResult(outcome=AuthOutcome.REJECTED, reason=AuthReason.INVALID_INPUT)

    def request_phone_replace_otp(
        self,
        *,
        account_id: str,
        session_scope: str,
        new_phone_e164: str,
    ) -> OtpRequestResult:
        policy = self._require_policy()
        if policy is None:
            return OtpRequestResult(
                outcome=AuthOutcome.REJECTED, reason=AuthReason.AUTH_POLICY_UNCONFIGURED
            )
        if session_scope != "recovery_restricted":
            return OtpRequestResult(
                outcome=AuthOutcome.REJECTED, reason=AuthReason.SESSION_SCOPE_INVALID
            )
        parsed = self._hash_phone_safe(new_phone_e164)
        if parsed is None:
            return OtpRequestResult(outcome=AuthOutcome.REJECTED, reason=AuthReason.INVALID_PHONE)
        normalized_e164, phone_hash = parsed
        prepared_challenge_id: str | None = None
        otp_code: str | None = None
        try:
            with self._uow.write_transaction() as tx:
                now = tx.read_clock()
                prep = self._prepare_otp_in_tx(
                    tx,
                    now=now,
                    phone_hash=phone_hash,
                    purpose="phone_replace",
                    account_id=account_id,
                    policy=policy,
                )
                if isinstance(prep, OtpRequestResult):
                    return prep
                prepared_challenge_id, otp_code = prep
        except AuthPersistenceError:
            return OtpRequestResult(
                outcome=AuthOutcome.CONTENTION,
                reason=AuthReason.PERSISTENCE_UNAVAILABLE,
            )

        assert prepared_challenge_id is not None and otp_code is not None
        return self._deliver_committed_otp(
            challenge_id=prepared_challenge_id,
            phone_e164=normalized_e164,
            otp_code=otp_code,
            policy=policy,
        )

    def complete_phone_replace(
        self,
        *,
        account_id: str,
        session_id: str,
        session_scope: str,
        new_phone_e164: str,
        otp_code: str,
    ) -> PhoneReplaceResult:
        policy = self._require_policy()
        if policy is None:
            return PhoneReplaceResult(
                outcome=AuthOutcome.REJECTED, reason=AuthReason.AUTH_POLICY_UNCONFIGURED
            )
        if session_scope != "recovery_restricted":
            return PhoneReplaceResult(
                outcome=AuthOutcome.REJECTED, reason=AuthReason.SESSION_SCOPE_INVALID
            )
        parsed = self._hash_phone_safe(new_phone_e164)
        if parsed is None:
            return PhoneReplaceResult(
                outcome=AuthOutcome.REJECTED, reason=AuthReason.INVALID_PHONE
            )
        _, new_phone_hash = parsed

        try:
            with self._uow.write_transaction() as tx:
                now = tx.read_clock()
                window_start = _otp_window_start(
                    now, window_seconds=policy.otp_rate_window_seconds
                )
                attempt_count = tx.increment_otp_attempt(
                    phone_hash=new_phone_hash, window_start=window_start
                )
                if attempt_count > policy.otp_max_attempt_per_window:
                    return PhoneReplaceResult(
                        outcome=AuthOutcome.REJECTED, reason=AuthReason.RATE_LIMITED
                    )

                challenge = tx.find_latest_otp_challenge(
                    phone_hash=new_phone_hash, purpose="phone_replace"
                )
                if challenge is None:
                    return PhoneReplaceResult(
                        outcome=AuthOutcome.REJECTED, reason=AuthReason.OTP_MISMATCH
                    )

                verdict = verify_otp(
                    StoredOtpChallenge(
                        account_id=challenge.account_id,
                        phone_hash=challenge.phone_hash,
                        purpose=challenge.purpose,
                        otp_hash=challenge.otp_hash,
                        expires_at=challenge.expires_at,
                        invalidated_at=challenge.invalidated_at,
                        used_at=challenge.used_at,
                        attempt_count=challenge.attempt_count,
                        nonce=challenge.nonce,
                    ),
                    candidate_otp=otp_code,
                    phone_hash=new_phone_hash,
                    purpose="phone_replace",
                    pepper=self._pepper,
                    evaluated_at=now,
                    otp_length=policy.otp_length,
                    max_attempts=policy.otp_max_attempts,
                    expected_account_id=account_id,
                )
                if verdict.kind is OtpVerifyKind.REJECTED:
                    tx.increment_otp_attempts(challenge.challenge_id)
                    return PhoneReplaceResult(
                        outcome=AuthOutcome.REJECTED,
                        reason=_map_otp_reject_reason(verdict.reason),
                    )
                if not tx.mark_otp_used(challenge.challenge_id, now):
                    return PhoneReplaceResult(
                        outcome=AuthOutcome.REJECTED, reason=AuthReason.OTP_USED
                    )

                existing = tx.find_account_by_phone_hash(new_phone_hash)
                if existing is not None and existing.account_id != account_id:
                    return PhoneReplaceResult(
                        outcome=AuthOutcome.REJECTED,
                        reason=AuthReason.PHONE_ALREADY_REGISTERED,
                    )

                tx.set_account_verified_phone(
                    account_id=account_id, phone_hash=new_phone_hash, verified_at=now
                )
                tx.revoke_other_sessions(
                    account_id=account_id, keep_session_id=session_id, revoked_at=now
                )
                tx.revoke_session(session_id, now)
                new_session, new_token = self._issue_session(
                    tx,
                    account_id=account_id,
                    session_scope="full",
                    backup_verified=True,
                    device_fingerprint=None,
                    now=now,
                    policy=policy,
                )
                return PhoneReplaceResult(
                    outcome=AuthOutcome.APPLIED,
                    session_token=new_token,
                    session_id=new_session.session_id,
                )
        except AuthDuplicateError:
            return PhoneReplaceResult(
                outcome=AuthOutcome.REJECTED,
                reason=AuthReason.PHONE_ALREADY_REGISTERED,
            )
        except AuthPersistenceError:
            return PhoneReplaceResult(
                outcome=AuthOutcome.CONTENTION,
                reason=AuthReason.PERSISTENCE_UNAVAILABLE,
            )

    def verify_session_token(self, bearer_token: str) -> SessionVerifyResult:
        if self._require_policy() is None:
            return SessionVerifyResult(
                outcome=AuthOutcome.CONTENTION, reason=AuthReason.AUTH_POLICY_UNCONFIGURED
            )
        parts = bearer_token.split(".", 1)
        if len(parts) != 2 or not parts[0] or not parts[1]:
            return SessionVerifyResult(
                outcome=AuthOutcome.REJECTED, reason=AuthReason.SESSION_NOT_FOUND
            )
        session_id, secret = parts[0], parts[1]
        try:
            uuid.UUID(session_id)
        except ValueError:
            return SessionVerifyResult(
                outcome=AuthOutcome.REJECTED, reason=AuthReason.SESSION_NOT_FOUND
            )

        try:
            with self._uow.write_transaction() as tx:
                now = tx.read_clock()
                session = tx.find_session(session_id)
                if session is None:
                    return SessionVerifyResult(
                        outcome=AuthOutcome.REJECTED, reason=AuthReason.SESSION_NOT_FOUND
                    )
                if session.revoked_at is not None:
                    return SessionVerifyResult(
                        outcome=AuthOutcome.REJECTED, reason=AuthReason.SESSION_REVOKED
                    )
                if now.astimezone(timezone.utc) >= session.expires_at.astimezone(timezone.utc):
                    return SessionVerifyResult(
                        outcome=AuthOutcome.REJECTED, reason=AuthReason.SESSION_EXPIRED
                    )
                if not hmac.compare_digest(
                    hash_session_secret(secret, self._pepper), session.session_secret_hash
                ):
                    return SessionVerifyResult(
                        outcome=AuthOutcome.REJECTED, reason=AuthReason.SESSION_NOT_FOUND
                    )

                account = tx.find_account_by_id(session.account_id)
                if account is None:
                    return SessionVerifyResult(
                        outcome=AuthOutcome.REJECTED, reason=AuthReason.ACCOUNT_NOT_FOUND
                    )

                backup = tx.get_backup_method(account.account_id)
                backup_established = backup is not None
                phone_verified = account.phone_hash is not None and account.phone_verified_at is not None

                age_eval = evaluate_age_declaration(account.declared_dob, now)
                calculated_age = (
                    age_eval.calculated_age if age_eval.kind is AgeKind.ACCEPTED else None
                )

                if session.session_scope == "recovery_restricted":
                    state = VerificationStatus.RECOVERY_RESTRICTED
                elif not phone_verified:
                    state = VerificationStatus.PHONE_UNVERIFIED
                elif calculated_age is None or calculated_age < 18:
                    state = VerificationStatus.AGE_DECLARATION_REQUIRED
                elif not backup_established or not account.onboarding_complete:
                    state = VerificationStatus.BACKUP_REQUIRED
                elif (
                    not session.backup_verified
                    or session.session_scope == "new_device_pending_backup"
                ):
                    state = VerificationStatus.NEW_DEVICE_BACKUP_REQUIRED
                else:
                    state = VerificationStatus.ELIGIBLE

                actor = VerifiedActorView(
                    actor_id=account.account_id,
                    display_name=account.display_name,
                    declared_age=calculated_age,
                    mobile_verified=phone_verified,
                    adult_declaration_accepted=True,
                    verification_status=state,
                    session_id=session.session_id,
                    session_scope=session.session_scope,
                    backup_established=backup_established,
                    backup_verified=session.backup_verified,
                )
                return SessionVerifyResult(
                    outcome=AuthOutcome.APPLIED,
                    actor=actor,
                    backup_method=backup.method if backup else None,
                )
        except AuthPersistenceError:
            return SessionVerifyResult(
                outcome=AuthOutcome.CONTENTION,
                reason=AuthReason.PERSISTENCE_UNAVAILABLE,
            )

    def logout(self, *, session_id: str, account_id: str) -> SimpleAuthResult:
        try:
            with self._uow.write_transaction() as tx:
                now = tx.read_clock()
                session = tx.find_session(session_id)
                if session is None or session.account_id != account_id:
                    return SimpleAuthResult(
                        outcome=AuthOutcome.REJECTED, reason=AuthReason.SESSION_NOT_FOUND
                    )
                if session.revoked_at is None:
                    tx.revoke_session(session_id, now)
                return SimpleAuthResult(outcome=AuthOutcome.APPLIED)
        except AuthPersistenceError:
            return SimpleAuthResult(
                outcome=AuthOutcome.CONTENTION, reason=AuthReason.PERSISTENCE_UNAVAILABLE
            )

    def revoke_session(
        self,
        *,
        actor_account_id: str,
        current_session_id: str,
        session_scope: str,
        target_session_id: str | None = None,
        revoke_all_other: bool = False,
    ) -> SimpleAuthResult:
        if session_scope not in ("full", "recovery_restricted"):
            return SimpleAuthResult(
                outcome=AuthOutcome.REJECTED, reason=AuthReason.SESSION_SCOPE_INVALID
            )
        try:
            with self._uow.write_transaction() as tx:
                now = tx.read_clock()
                if revoke_all_other:
                    tx.revoke_other_sessions(
                        account_id=actor_account_id,
                        keep_session_id=current_session_id,
                        revoked_at=now,
                    )
                    return SimpleAuthResult(outcome=AuthOutcome.APPLIED)
                if not target_session_id:
                    return SimpleAuthResult(
                        outcome=AuthOutcome.REJECTED, reason=AuthReason.INVALID_INPUT
                    )
                target = tx.find_session(target_session_id)
                if target is None or target.account_id != actor_account_id:
                    return SimpleAuthResult(
                        outcome=AuthOutcome.REJECTED, reason=AuthReason.SESSION_NOT_FOUND
                    )
                tx.revoke_session(target_session_id, now)
                return SimpleAuthResult(outcome=AuthOutcome.APPLIED)
        except AuthPersistenceError:
            return SimpleAuthResult(
                outcome=AuthOutcome.CONTENTION, reason=AuthReason.PERSISTENCE_UNAVAILABLE
            )

    def list_sessions(
        self, *, account_id: str, current_session_id: str
    ) -> SessionListResult:
        try:
            with self._uow.write_transaction() as tx:
                now = tx.read_clock()
                rows = tx.list_active_sessions(account_id, now)
                views = tuple(
                    SessionSummaryView(
                        session_id=row.session_id,
                        session_scope=row.session_scope,
                        backup_verified=row.backup_verified,
                        created_at=row.created_at,
                        expires_at=row.expires_at,
                        is_current=(row.session_id == current_session_id),
                    )
                    for row in rows
                )
                return SessionListResult(outcome=AuthOutcome.APPLIED, sessions=views)
        except AuthPersistenceError:
            return SessionListResult(
                outcome=AuthOutcome.CONTENTION, reason=AuthReason.PERSISTENCE_UNAVAILABLE
            )

    def submit_dob_correction_request(
        self,
        *,
        account_id: str,
        session_scope: str,
        requested_dob: date,
        reason: str,
    ) -> DobCorrectionResult:
        if session_scope != "full":
            return DobCorrectionResult(
                outcome=AuthOutcome.REJECTED, reason=AuthReason.SESSION_SCOPE_INVALID
            )
        cleaned_reason = reason.strip()
        if not cleaned_reason or len(cleaned_reason) > 2000:
            return DobCorrectionResult(
                outcome=AuthOutcome.REJECTED, reason=AuthReason.INVALID_INPUT
            )

        try:
            with self._uow.write_transaction() as tx:
                now = tx.read_clock()
                today = now.astimezone(timezone.utc).date()
                if requested_dob > today or requested_dob.year < 1900:
                    return DobCorrectionResult(
                        outcome=AuthOutcome.REJECTED, reason=AuthReason.INVALID_DOB
                    )
                account = tx.find_account_by_id(account_id)
                if account is None:
                    return DobCorrectionResult(
                        outcome=AuthOutcome.REJECTED, reason=AuthReason.ACCOUNT_NOT_FOUND
                    )
                req = tx.insert_dob_correction_request(
                    request_id=str(uuid.uuid4()),
                    account_id=account_id,
                    requested_dob=requested_dob,
                    reason=cleaned_reason,
                    created_at=now,
                )
                return DobCorrectionResult(
                    outcome=AuthOutcome.APPLIED,
                    request_id=req.request_id,
                    status=req.status,
                )
        except AuthPersistenceError:
            return DobCorrectionResult(
                outcome=AuthOutcome.CONTENTION, reason=AuthReason.PERSISTENCE_UNAVAILABLE
            )

    def delete_account(self, *, account_id: str, session_scope: str) -> SimpleAuthResult:
        """Atomically resolve active meetup obligations and delete the account + DOB."""
        if session_scope not in ("full", "onboarding"):
            return SimpleAuthResult(
                outcome=AuthOutcome.REJECTED, reason=AuthReason.SESSION_SCOPE_INVALID
            )
        try:
            with self._uow.write_transaction() as tx:
                deleted = tx.delete_account_and_resolve_meetups(account_id)
                if not deleted:
                    return SimpleAuthResult(
                        outcome=AuthOutcome.REJECTED, reason=AuthReason.ACCOUNT_NOT_FOUND
                    )
                return SimpleAuthResult(outcome=AuthOutcome.APPLIED)
        except AuthPersistenceError:
            return SimpleAuthResult(
                outcome=AuthOutcome.CONTENTION, reason=AuthReason.PERSISTENCE_UNAVAILABLE
            )

    def resolve_public_profile(self, actor_id: str) -> PublicActorProfile | None:
        try:
            uuid.UUID(actor_id)
        except ValueError:
            return None
        try:
            with self._uow.write_transaction() as tx:
                now = tx.read_clock()
                account = tx.find_account_by_id(actor_id)
                if account is None:
                    return None
                age_eval = evaluate_age_declaration(account.declared_dob, now)
                if age_eval.kind is not AgeKind.ACCEPTED or age_eval.calculated_age is None:
                    return None
                return PublicActorProfile(
                    display_name=account.display_name, age=age_eval.calculated_age
                )
        except AuthPersistenceError:
            return None

    def _prepare_otp_in_tx(
        self,
        tx: AuthTransaction,
        *,
        now: datetime,
        phone_hash: str,
        purpose: str,
        account_id: str | None,
        policy: AuthPolicyConfig,
        already_counted_dispatch: bool = False,
    ) -> tuple[str, str] | OtpRequestResult:
        if not already_counted_dispatch:
            window_start = _otp_window_start(
                now, window_seconds=policy.otp_rate_window_seconds
            )
            dispatch_count = tx.increment_otp_dispatch(
                phone_hash=phone_hash, window_start=window_start
            )
            if dispatch_count > policy.otp_max_dispatch_per_window:
                return OtpRequestResult(
                    outcome=AuthOutcome.REJECTED, reason=AuthReason.RATE_LIMITED
                )

        tx.invalidate_otp_challenges(
            phone_hash=phone_hash, purpose=purpose, invalidated_at=now
        )
        otp_code = generate_otp_code(otp_length=policy.otp_length)
        nonce = generate_nonce()
        challenge = tx.insert_otp_challenge(
            challenge_id=str(uuid.uuid4()),
            account_id=account_id,
            phone_hash=phone_hash,
            purpose=purpose,
            otp_hash=hash_otp(otp_code, nonce, self._pepper),
            expires_at=otp_expires_at(now, ttl_seconds=policy.otp_ttl_seconds),
            nonce=nonce,
        )
        return challenge.challenge_id, otp_code

    def _deliver_committed_otp(
        self,
        *,
        challenge_id: str,
        phone_e164: str,
        otp_code: str,
        policy: AuthPolicyConfig,
    ) -> OtpRequestResult:
        """PR22-C1: dispatch SMS strictly *after* challenge TX commits."""
        try:
            self._sms.send_otp(phone_e164=phone_e164, otp_code=otp_code)
            return OtpRequestResult(
                outcome=AuthOutcome.APPLIED,
                challenge_id=challenge_id,
                expires_in_seconds=policy.otp_ttl_seconds,
                otp_length=policy.otp_length,
            )
        except SmsUnavailableError:
            self._best_effort_invalidate_challenge(challenge_id)
            return OtpRequestResult(
                outcome=AuthOutcome.REJECTED, reason=AuthReason.SMS_UNAVAILABLE
            )
        except SmsRateLimitedError:
            self._best_effort_invalidate_challenge(challenge_id)
            return OtpRequestResult(
                outcome=AuthOutcome.REJECTED, reason=AuthReason.RATE_LIMITED
            )
        except SmsDispatchError:
            # Ambiguous / failed post-commit dispatch: keep challenge valid until expiry
            # or resend so a carrier timeout that still delivered can still verify cleanly.
            return OtpRequestResult(
                outcome=AuthOutcome.REJECTED, reason=AuthReason.SMS_FAILED
            )

    def _best_effort_invalidate_challenge(self, challenge_id: str) -> None:
        try:
            with self._uow.write_transaction() as comp_tx:
                comp_tx.invalidate_otp_challenge_by_id(challenge_id, comp_tx.read_clock())
        except AuthPersistenceError:
            pass


def _otp_window_start(evaluated_at: datetime, *, window_seconds: int) -> datetime:
    epoch_seconds = int(evaluated_at.astimezone(timezone.utc).timestamp())
    bucket = (epoch_seconds // window_seconds) * window_seconds
    return datetime.fromtimestamp(bucket, tz=timezone.utc)


def _map_otp_reject_reason(reason: OtpVerifyReason) -> AuthReason:
    mapping = {
        OtpVerifyReason.EXPIRED: AuthReason.OTP_EXPIRED,
        OtpVerifyReason.INVALIDATED: AuthReason.OTP_MISMATCH,
        OtpVerifyReason.USED: AuthReason.OTP_USED,
        OtpVerifyReason.EXHAUSTED: AuthReason.OTP_EXHAUSTED,
        OtpVerifyReason.WRONG_CODE: AuthReason.OTP_WRONG_CODE,
        OtpVerifyReason.PURPOSE_MISMATCH: AuthReason.OTP_MISMATCH,
        OtpVerifyReason.PHONE_MISMATCH: AuthReason.OTP_MISMATCH,
        OtpVerifyReason.ACCOUNT_MISMATCH: AuthReason.OTP_MISMATCH,
    }
    return mapping.get(reason, AuthReason.OTP_WRONG_CODE)
