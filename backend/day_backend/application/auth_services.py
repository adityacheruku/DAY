"""Application services for account onboarding, auth, recovery, and sessions.

Orchestrates domain evaluators and persistence ports without importing HTTP,
SQL, or network packages. Never logs plaintext phone numbers, DOBs, OTPs,
recovery codes, or session secrets.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from enum import Enum
import hmac
import uuid

from day_backend.application.auth_ports import (
    AccountRecord,
    AuthContentionError,
    AuthDuplicateError,
    AuthPersistenceError,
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
    OTP_TTL_SECONDS,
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


# Conservative scaffolding defaults (explicitly configurable, not prod-approved).
_SESSION_TTL_DAYS = 90
_NONCE_TTL_SECONDS = 300
_OTP_MAX_DISPATCH_PER_WINDOW = 3
_OTP_MAX_ATTEMPT_PER_WINDOW = 10


class AuthOutcome(Enum):
    APPLIED = "applied"
    REJECTED = "rejected"
    CONTENTION = "contention"


class AuthReason(Enum):
    UNDERAGE = "underage"
    INVALID_DOB = "invalid_dob"
    FUTURE_DOB = "future_dob"
    ADULT_DECLARATION_REQUIRED = "adult_declaration_required"
    INVALID_DISPLAY_NAME = "invalid_display_name"
    INVALID_PHONE = "invalid_phone"
    INVALID_INPUT = "invalid_input"
    PHONE_ALREADY_REGISTERED = "phone_already_registered"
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
    expires_in_seconds: int = OTP_TTL_SECONDS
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
    expires_in_seconds: int = _NONCE_TTL_SECONDS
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
        sms_provider: SmsProvider | None = None,
        google_verifier: GoogleTokenVerifier | None = None,
    ) -> None:
        if len(secret_pepper) < 16:
            raise ValueError("secret_pepper must be at least 16 bytes.")
        self._uow = uow
        self._pepper = secret_pepper
        self._sms: SmsProvider = sms_provider or FailClosedSmsProvider()
        self._google: GoogleTokenVerifier = google_verifier or FailClosedGoogleTokenVerifier()

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------

    def _issue_session(
        self,
        tx: AuthTransaction,
        *,
        account_id: str,
        session_scope: str,
        backup_verified: bool,
        device_fingerprint: str | None,
        now: datetime,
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
            expires_at=now + timedelta(days=_SESSION_TTL_DAYS),
        )
        return rec, f"{session_id}.{secret}"

    def _hash_phone_safe(self, phone_e164: str) -> tuple[str, str] | None:
        try:
            normalized = normalize_phone_e164(phone_e164)
        except ValueError:
            return None
        return normalized, hash_phone_e164(normalized, self._pepper)

    # ------------------------------------------------------------------
    # Onboarding step 1: DOB + 18+ declaration
    # ------------------------------------------------------------------

    def start_onboarding(
        self,
        *,
        display_name: str,
        declared_dob: date,
        adult_declaration_accepted: bool,
        device_fingerprint: str | None = None,
    ) -> OnboardingStartResult:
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

    # ------------------------------------------------------------------
    # Onboarding step 2: phone OTP request & verify
    # ------------------------------------------------------------------

    def request_onboarding_phone_otp(
        self,
        *,
        account_id: str,
        session_scope: str,
        phone_e164: str,
    ) -> OtpRequestResult:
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
        return self._dispatch_otp(
            phone_hash=phone_hash,
            phone_e164=normalized_e164,
            purpose="phone_verify",
            account_id=account_id,
            actually_send=True,
        )

    def verify_onboarding_phone_otp(
        self,
        *,
        account_id: str,
        session_scope: str,
        phone_e164: str,
        otp_code: str,
    ) -> OnboardingPhoneVerifyResult:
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
                now = tx.read_clock()
                account = tx.find_account_by_id(account_id)
                if account is None:
                    return OnboardingPhoneVerifyResult(
                        outcome=AuthOutcome.REJECTED,
                        reason=AuthReason.ACCOUNT_NOT_FOUND,
                    )

                window_start = _otp_window_start(now)
                attempt_count = tx.increment_otp_attempt(
                    phone_hash=phone_hash, window_start=window_start
                )
                if attempt_count > _OTP_MAX_ATTEMPT_PER_WINDOW:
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

                # Post-OTP collision check: never silently merge or reassign!
                existing = tx.find_account_by_phone_hash(phone_hash)
                if existing is not None and existing.account_id != account_id:
                    return OnboardingPhoneVerifyResult(
                        outcome=AuthOutcome.REJECTED,
                        reason=AuthReason.PHONE_ALREADY_REGISTERED,
                    )

                tx.set_account_verified_phone(
                    account_id=account_id, phone_hash=phone_hash, verified_at=now
                )
                return OnboardingPhoneVerifyResult(
                    outcome=AuthOutcome.APPLIED,
                    phone_verified=True,
                    next_step="backup_setup",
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

    # ------------------------------------------------------------------
    # Single-use server nonce issuance for Google Sign-In
    # ------------------------------------------------------------------

    def issue_auth_nonce(
        self,
        *,
        purpose: str,
        account_id: str | None = None,
    ) -> NonceResult:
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
                    expires_at=now + timedelta(seconds=_NONCE_TTL_SECONDS),
                )
            return NonceResult(
                outcome=AuthOutcome.APPLIED,
                nonce=nonce,
                expires_in_seconds=_NONCE_TTL_SECONDS,
            )
        except AuthPersistenceError:
            return NonceResult(
                outcome=AuthOutcome.CONTENTION,
                reason=AuthReason.PERSISTENCE_UNAVAILABLE,
            )

    # ------------------------------------------------------------------
    # Onboarding step 3: establish backup method
    # ------------------------------------------------------------------

    def link_google_backup(
        self,
        *,
        account_id: str,
        session_id: str,
        session_scope: str,
        id_token: str,
        nonce: str,
    ) -> BackupSetupResult:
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
                account = tx.find_account_by_id(account_id)
                if account is None:
                    return BackupSetupResult(
                        outcome=AuthOutcome.REJECTED, reason=AuthReason.ACCOUNT_NOT_FOUND
                    )
                if account.phone_hash is None or account.phone_verified_at is None:
                    return BackupSetupResult(
                        outcome=AuthOutcome.REJECTED, reason=AuthReason.PHONE_NOT_VERIFIED
                    )
                if tx.get_backup_method(account_id) is not None:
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
        if session_scope not in ("onboarding", "full"):
            return BackupSetupResult(
                outcome=AuthOutcome.REJECTED,
                reason=AuthReason.SESSION_SCOPE_INVALID,
            )

        try:
            with self._uow.write_transaction() as tx:
                now = tx.read_clock()
                account = tx.find_account_by_id(account_id)
                if account is None:
                    return BackupSetupResult(
                        outcome=AuthOutcome.REJECTED, reason=AuthReason.ACCOUNT_NOT_FOUND
                    )
                if account.phone_hash is None or account.phone_verified_at is None:
                    return BackupSetupResult(
                        outcome=AuthOutcome.REJECTED, reason=AuthReason.PHONE_NOT_VERIFIED
                    )
                existing_backup = tx.get_backup_method(account_id)
                if existing_backup is not None and existing_backup.method == "google":
                    return BackupSetupResult(
                        outcome=AuthOutcome.REJECTED,
                        reason=AuthReason.BACKUP_ALREADY_ESTABLISHED,
                    )

                # Supersede any prior active/unacknowledged set so old codes stop working
                tx.supersede_active_recovery_set(account_id=account_id, superseded_at=now)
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
    ) -> BackupSetupResult:
        if session_scope not in ("onboarding", "full"):
            return BackupSetupResult(
                outcome=AuthOutcome.REJECTED,
                reason=AuthReason.SESSION_SCOPE_INVALID,
            )

        try:
            with self._uow.write_transaction() as tx:
                now = tx.read_clock()
                account = tx.find_account_by_id(account_id)
                if account is None:
                    return BackupSetupResult(
                        outcome=AuthOutcome.REJECTED, reason=AuthReason.ACCOUNT_NOT_FOUND
                    )
                if account.phone_hash is None or account.phone_verified_at is None:
                    return BackupSetupResult(
                        outcome=AuthOutcome.REJECTED, reason=AuthReason.PHONE_NOT_VERIFIED
                    )
                active_set = tx.find_active_recovery_set(account_id)
                if active_set is None:
                    return BackupSetupResult(
                        outcome=AuthOutcome.REJECTED,
                        reason=AuthReason.NO_ACTIVE_RECOVERY_SET,
                    )

                tx.acknowledge_recovery_set(active_set.set_id)
                tx.upsert_backup_method(
                    account_id=account_id, method="recovery_codes", established_at=now
                )
                tx.mark_onboarding_complete(account_id, now)
                if session_scope == "onboarding":
                    tx.update_session_access(
                        session_id=session_id, session_scope="full", backup_verified=True
                    )
                return BackupSetupResult(
                    outcome=AuthOutcome.APPLIED,
                    method="recovery_codes",
                    set_id=active_set.set_id,
                    onboarding_complete=True,
                )
        except AuthPersistenceError:
            return BackupSetupResult(
                outcome=AuthOutcome.CONTENTION,
                reason=AuthReason.PERSISTENCE_UNAVAILABLE,
            )

    # ------------------------------------------------------------------
    # Sign-in: request OTP, verify OTP, new-device backup verification
    # ------------------------------------------------------------------

    def request_signin_otp(self, *, phone_e164: str) -> OtpRequestResult:
        """Stage-1 uniform OTP request for sign-in (never reveals account existence)."""
        parsed = self._hash_phone_safe(phone_e164)
        if parsed is None:
            return OtpRequestResult(outcome=AuthOutcome.REJECTED, reason=AuthReason.INVALID_PHONE)
        normalized_e164, phone_hash = parsed

        # Check existence inside tx solely to decide whether to send SMS; still
        # enforce rate-limit and return an identical response shape even if absent.
        try:
            with self._uow.write_transaction() as tx:
                now = tx.read_clock()
                account = tx.find_account_by_phone_hash(phone_hash)
                window_start = _otp_window_start(now)
                dispatch_count = tx.increment_otp_dispatch(
                    phone_hash=phone_hash, window_start=window_start
                )
                if dispatch_count > _OTP_MAX_DISPATCH_PER_WINDOW:
                    return OtpRequestResult(
                        outcome=AuthOutcome.REJECTED, reason=AuthReason.RATE_LIMITED
                    )
                if account is None:
                    # Uniform acknowledgement without creating/disclosing account
                    return OtpRequestResult(
                        outcome=AuthOutcome.APPLIED,
                        challenge_id=str(uuid.uuid4()),
                        expires_in_seconds=OTP_TTL_SECONDS,
                    )

                tx.invalidate_otp_challenges(
                    phone_hash=phone_hash, purpose="new_device", invalidated_at=now
                )
                otp_code = generate_otp_code()
                nonce = generate_nonce()
                challenge = tx.insert_otp_challenge(
                    challenge_id=str(uuid.uuid4()),
                    account_id=account.account_id,
                    phone_hash=phone_hash,
                    purpose="new_device",
                    otp_hash=hash_otp(otp_code, nonce, self._pepper),
                    expires_at=otp_expires_at(now),
                    nonce=nonce,
                )
            return self._send_otp_only(phone_e164=normalized_e164, otp_code=otp_code, challenge_id=challenge.challenge_id)
        except AuthPersistenceError:
            return OtpRequestResult(
                outcome=AuthOutcome.CONTENTION,
                reason=AuthReason.PERSISTENCE_UNAVAILABLE,
            )

    def verify_signin_otp(
        self,
        *,
        phone_e164: str,
        otp_code: str,
        device_fingerprint: str | None = None,
    ) -> SigninVerifyResult:
        """Verify sign-in OTP; NEVER grants meetup access on SMS alone.

        Issues either:
        - 'onboarding' session (if backup not yet established)
        - 'new_device_pending_backup' session (requiring Google or recovery code step-up)
        """
        parsed = self._hash_phone_safe(phone_e164)
        if parsed is None:
            return SigninVerifyResult(outcome=AuthOutcome.REJECTED, reason=AuthReason.INVALID_PHONE)
        _, phone_hash = parsed

        try:
            with self._uow.write_transaction() as tx:
                now = tx.read_clock()
                window_start = _otp_window_start(now)
                attempt_count = tx.increment_otp_attempt(
                    phone_hash=phone_hash, window_start=window_start
                )
                if attempt_count > _OTP_MAX_ATTEMPT_PER_WINDOW:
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
                    session, token = self._issue_session(
                        tx,
                        account_id=account.account_id,
                        session_scope="onboarding",
                        backup_verified=False,
                        device_fingerprint=device_fingerprint,
                        now=now,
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

    # ------------------------------------------------------------------
    # Restricted recovery & phone replacement
    # ------------------------------------------------------------------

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
        """Start lost-phone recovery using backup factor; issues a strictly restricted session."""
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
        if session_scope != "recovery_restricted":
            return OtpRequestResult(
                outcome=AuthOutcome.REJECTED, reason=AuthReason.SESSION_SCOPE_INVALID
            )
        parsed = self._hash_phone_safe(new_phone_e164)
        if parsed is None:
            return OtpRequestResult(outcome=AuthOutcome.REJECTED, reason=AuthReason.INVALID_PHONE)
        normalized_e164, phone_hash = parsed
        return self._dispatch_otp(
            phone_hash=phone_hash,
            phone_e164=normalized_e164,
            purpose="phone_replace",
            account_id=account_id,
            actually_send=True,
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
                window_start = _otp_window_start(now)
                attempt_count = tx.increment_otp_attempt(
                    phone_hash=new_phone_hash, window_start=window_start
                )
                if attempt_count > _OTP_MAX_ATTEMPT_PER_WINDOW:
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

                # Reject collision cleanly: no silent merging / auto-reassignment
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
                # Rotate session out of recovery_restricted into a fresh full session
                tx.revoke_session(session_id, now)
                new_session, new_token = self._issue_session(
                    tx,
                    account_id=account_id,
                    session_scope="full",
                    backup_verified=True,
                    device_fingerprint=None,
                    now=now,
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

    # ------------------------------------------------------------------
    # Account lifecycle: verify session, logout, revoke, DOB correction, delete
    # ------------------------------------------------------------------

    def verify_session_token(self, bearer_token: str) -> SessionVerifyResult:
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
        """Delete the account and cascade private DOB, backups, and sessions."""
        if session_scope not in ("full", "onboarding"):
            return SimpleAuthResult(
                outcome=AuthOutcome.REJECTED, reason=AuthReason.SESSION_SCOPE_INVALID
            )
        try:
            with self._uow.write_transaction() as tx:
                deleted = tx.delete_account(account_id)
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
        """Return only name + calculated age for an account (never DOB/phone/backup)."""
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

    # ------------------------------------------------------------------
    # Internal OTP dispatch helper
    # ------------------------------------------------------------------

    def _dispatch_otp(
        self,
        *,
        phone_hash: str,
        phone_e164: str,
        purpose: str,
        account_id: str | None,
        actually_send: bool,
    ) -> OtpRequestResult:
        try:
            with self._uow.write_transaction() as tx:
                now = tx.read_clock()
                window_start = _otp_window_start(now)
                dispatch_count = tx.increment_otp_dispatch(
                    phone_hash=phone_hash, window_start=window_start
                )
                if dispatch_count > _OTP_MAX_DISPATCH_PER_WINDOW:
                    return OtpRequestResult(
                        outcome=AuthOutcome.REJECTED, reason=AuthReason.RATE_LIMITED
                    )

                tx.invalidate_otp_challenges(
                    phone_hash=phone_hash, purpose=purpose, invalidated_at=now
                )
                otp_code = generate_otp_code()
                nonce = generate_nonce()
                challenge = tx.insert_otp_challenge(
                    challenge_id=str(uuid.uuid4()),
                    account_id=account_id,
                    phone_hash=phone_hash,
                    purpose=purpose,
                    otp_hash=hash_otp(otp_code, nonce, self._pepper),
                    expires_at=otp_expires_at(now),
                    nonce=nonce,
                )
            if not actually_send:
                return OtpRequestResult(
                    outcome=AuthOutcome.APPLIED,
                    challenge_id=challenge.challenge_id,
                    expires_in_seconds=OTP_TTL_SECONDS,
                )
            return self._send_otp_only(
                phone_e164=phone_e164,
                otp_code=otp_code,
                challenge_id=challenge.challenge_id,
            )
        except AuthPersistenceError:
            return OtpRequestResult(
                outcome=AuthOutcome.CONTENTION,
                reason=AuthReason.PERSISTENCE_UNAVAILABLE,
            )

    def _send_otp_only(
        self, *, phone_e164: str, otp_code: str, challenge_id: str
    ) -> OtpRequestResult:
        try:
            self._sms.send_otp(phone_e164=phone_e164, otp_code=otp_code)
            return OtpRequestResult(
                outcome=AuthOutcome.APPLIED,
                challenge_id=challenge_id,
                expires_in_seconds=OTP_TTL_SECONDS,
            )
        except SmsUnavailableError:
            return OtpRequestResult(
                outcome=AuthOutcome.REJECTED, reason=AuthReason.SMS_UNAVAILABLE
            )
        except SmsRateLimitedError:
            return OtpRequestResult(
                outcome=AuthOutcome.REJECTED, reason=AuthReason.RATE_LIMITED
            )
        except SmsDispatchError:
            return OtpRequestResult(
                outcome=AuthOutcome.REJECTED, reason=AuthReason.SMS_FAILED
            )


def _otp_window_start(evaluated_at: datetime) -> datetime:
    utc = evaluated_at.astimezone(timezone.utc)
    return utc.replace(minute=0, second=0, microsecond=0)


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
