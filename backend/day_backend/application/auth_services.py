"""Application services for account onboarding, auth, recovery, and sessions.

Orchestrates domain evaluators and persistence ports without importing HTTP,
SQL, or network packages. Never logs plaintext phone numbers, DOBs, OTPs,
recovery codes, or session secrets. Fails closed when approved AuthPolicyConfig
or live providers are not supplied.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from enum import Enum
import hashlib
import hmac
import ipaddress
import uuid

from day_backend.application.auth_ports import (
    AuthDuplicateError,
    AuthPersistenceError,
    AuthStateConflictError,
    AuthTransaction,
    AuthUnitOfWork,
    DobCorrectionRequestRecord,
    DobReviewAuditEventRecord,
    FailClosedGoogleTokenVerifier,
    FailClosedOtpProvider,
    GoogleTokenVerifier,
    GoogleVerificationError,
    GoogleVerificationUnavailableError,
    LegacySmsProviderAdapter,
    OtpDispatchAmbiguousError,
    OtpDispatchError,
    OtpDispatchRejectedError,
    OtpProvider,
    OtpRateLimitedError,
    OtpUnavailableError,
    SessionRecord,
    SmsProvider,
)
from day_backend.domain.auth_core import (
    AgeKind,
    OtpVerifyKind,
    OtpVerifyReason,
    StoredOtpChallenge,
    compute_age_years,
    derive_otp_code,
    evaluate_age_declaration,
    generate_nonce,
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
    AGE_RESTRICTED = "age_restricted"
    PROFILE_INCOMPLETE = "profile_incomplete"
    BACKUP_REQUIRED = "backup_required"
    NEW_DEVICE_BACKUP_REQUIRED = "new_device_backup_required"
    RECOVERY_RESTRICTED = "recovery_restricted"


@dataclass(frozen=True)
class DobCorrectionStatusSummary:
    request_id: str
    status: str  # 'pending' | 'approved' | 'rejected'
    created_at: datetime
    reviewed_at: datetime | None
    outcome_message: str


@dataclass(frozen=True)
class VerifiedActorView:
    actor_id: str
    display_name: str | None
    declared_age: int | None
    mobile_verified: bool
    adult_declaration_accepted: bool
    verification_status: VerificationStatus
    session_id: str
    session_scope: str
    backup_established: bool
    backup_verified: bool
    latest_dob_correction: DobCorrectionStatusSummary | None = None
    phone_verification_required: bool = True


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
    otp_resend_cooldown_seconds: int = 45
    otp_max_sends_per_challenge: int = 4
    otp_max_dispatch_per_ip_window: int = 20
    otp_max_dispatch_per_device_window: int = 10
    dob_correction_cooldown_days: int = 30
    dob_review_note_retention_days: int = 90
    default_otp_channel: str = "whatsapp"
    sms_fallback_enabled: bool = False
    # Nonce issuance budgets (issue #25). Pilot defaults; override via DAY_NONCE_* env vars.
    nonce_max_per_ip_window: int = 10
    nonce_max_per_account_window: int = 20
    nonce_rate_window_seconds: int = 3600
    nonce_purge_batch: int = 200
    nonce_purge_grace_seconds: int = 3600
    # D-046: when False (invited pilot) a verified mobile is not required for meetup access and
    # Google-first sign-in is available. True keeps the D-004 behavior unchanged.
    phone_verification_required: bool = True
    google_signin_nonce_max_per_ip_window: int = 10

    def __post_init__(self) -> None:
        if not (1 <= self.google_signin_nonce_max_per_ip_window <= 1000):
            raise ValueError("google_signin_nonce_max_per_ip_window must be between 1 and 1000.")
        if not (1 <= self.nonce_max_per_ip_window <= 1000):
            raise ValueError("nonce_max_per_ip_window must be between 1 and 1000.")
        if not (1 <= self.nonce_max_per_account_window <= 1000):
            raise ValueError("nonce_max_per_account_window must be between 1 and 1000.")
        if not (60 <= self.nonce_rate_window_seconds <= 86400):
            raise ValueError("nonce_rate_window_seconds must be between 60 and 86400.")
        if not (1 <= self.nonce_purge_batch <= 1000):
            raise ValueError("nonce_purge_batch must be between 1 and 1000.")
        if not (0 <= self.nonce_purge_grace_seconds <= 86400):
            raise ValueError("nonce_purge_grace_seconds must be between 0 and 86400.")
        if not (4 <= self.otp_length <= 10):
            raise ValueError("otp_length must be between 4 and 10.")
        if not (60 <= self.otp_ttl_seconds <= 900):
            raise ValueError("otp_ttl_seconds must be between 60 and 900.")
        if not (1 <= self.otp_max_attempts <= 10):
            raise ValueError("otp_max_attempts must be between 1 and 10.")
        if (
            self.otp_max_dispatch_per_window < 1
            or self.otp_max_attempt_per_window < 1
            or self.otp_max_dispatch_per_ip_window < 1
            or self.otp_max_dispatch_per_device_window < 1
        ):
            raise ValueError("Rate-limit window budgets must be >= 1.")
        if not (60 <= self.otp_rate_window_seconds <= 86400):
            raise ValueError("otp_rate_window_seconds must be between 60 and 86400.")
        if not (0 <= self.otp_resend_cooldown_seconds <= 300):
            raise ValueError("otp_resend_cooldown_seconds must be between 0 and 300.")
        if not (1 <= self.otp_max_sends_per_challenge <= 10):
            raise ValueError("otp_max_sends_per_challenge must be between 1 and 10.")
        if not (1 <= self.dob_correction_cooldown_days <= 365):
            raise ValueError("dob_correction_cooldown_days must be between 1 and 365.")
        if self.dob_review_note_retention_days < 1:
            raise ValueError("dob_review_note_retention_days must be >= 1.")
        if self.default_otp_channel not in ("whatsapp", "sms"):
            raise ValueError("default_otp_channel must be 'whatsapp' or 'sms'.")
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
    AGE_RESTRICTED = "age_restricted"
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
    OTP_COOLDOWN = "otp_cooldown"
    RATE_LIMITED = "rate_limited"
    SMS_UNAVAILABLE = "sms_unavailable"
    SMS_FAILED = "sms_failed"
    CHANNEL_UNSUPPORTED = "channel_unsupported"
    GOOGLE_UNAVAILABLE = "google_unavailable"
    GOOGLE_VERIFICATION_FAILED = "google_verification_failed"
    NONCE_INVALID = "nonce_invalid"
    BACKUP_REQUIRED = "backup_required"
    BACKUP_ALREADY_ESTABLISHED = "backup_already_established"
    NO_ACTIVE_RECOVERY_SET = "no_active_recovery_set"
    RECOVERY_CODE_INVALID = "recovery_code_invalid"
    ONBOARDING_INCOMPLETE = "onboarding_incomplete"
    RECOVERY_FAILED = "recovery_failed"
    DOB_CORRECTION_RATE_LIMITED = "dob_correction_rate_limited"
    DOB_CORRECTION_NOT_FOUND = "dob_correction_not_found"
    DOB_CORRECTION_ALREADY_DECIDED = "dob_correction_already_decided"
    UPWARD_AGE_CORRECTION_BLOCKED = "upward_age_correction_blocked"
    REVIEWER_UNAUTHENTICATED = "reviewer_unauthenticated"
    REVIEWER_FORBIDDEN = "reviewer_forbidden"
    PERSISTENCE_UNAVAILABLE = "persistence_unavailable"
    GOOGLE_SIGNIN_DISABLED = "google_signin_disabled"
    PROFILE_ALREADY_COMPLETE = "profile_already_complete"
    PROFILE_INCOMPLETE = "profile_incomplete"


@dataclass(frozen=True)
class GoogleSigninResult:
    outcome: AuthOutcome
    account_id: str | None = None
    session_token: str | None = None
    session_id: str | None = None
    new_account: bool = False
    profile_complete: bool = False
    reason: AuthReason | None = None


@dataclass(frozen=True)
class ProfileCompleteResult:
    outcome: AuthOutcome
    calculated_age: int | None = None
    reason: AuthReason | None = None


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
    channel: str | None = None
    delivery_status: str | None = None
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
    age: int | None
    unavailable: bool = False


class AuthService:
    """Orchestrates account lifecycle, OTP challenges, backup setup, recovery, and sessions."""

    def __init__(
        self,
        uow: AuthUnitOfWork,
        *,
        secret_pepper: bytes,
        policy: AuthPolicyConfig | None = None,
        otp_provider: OtpProvider | None = None,
        sms_provider: SmsProvider | None = None,
        google_verifier: GoogleTokenVerifier | None = None,
        otp_hmac_keys: Mapping[int, bytes] | None = None,
        active_otp_key_version: int = 1,
    ) -> None:
        if len(secret_pepper) < 16:
            raise ValueError("secret_pepper must be at least 16 bytes.")
        self._uow = uow
        self._pepper = secret_pepper
        self._policy = policy
        if otp_provider is not None:
            self._otp: OtpProvider = otp_provider
        elif sms_provider is not None:
            self._otp = LegacySmsProviderAdapter(sms_provider)
        else:
            self._otp = FailClosedOtpProvider()
        self._google: GoogleTokenVerifier = google_verifier or FailClosedGoogleTokenVerifier()

        if otp_hmac_keys is not None:
            if not otp_hmac_keys:
                raise ValueError("otp_hmac_keys cannot be empty when supplied.")
            for ver, key in otp_hmac_keys.items():
                if ver < 1 or len(key) < 16:
                    raise ValueError("Each OTP HMAC key must have version >= 1 and length >= 16 bytes.")
            if active_otp_key_version not in otp_hmac_keys:
                raise ValueError("active_otp_key_version must exist in otp_hmac_keys.")
            self._otp_keys: dict[int, bytes] = dict(otp_hmac_keys)
            self._active_key_version = active_otp_key_version
        else:
            derived = hmac.new(secret_pepper, b"day-otp-derivation-key-v1", hashlib.sha256).digest()
            self._otp_keys = {1: derived}
            self._active_key_version = 1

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

    def _resolve_channel(self, channel: str | None, policy: AuthPolicyConfig) -> str | None:
        chosen = (channel or policy.default_otp_channel).strip().lower()
        if chosen == "whatsapp":
            return "whatsapp"
        if chosen == "sms" and policy.sms_fallback_enabled:
            return "sms"
        return None

    def request_onboarding_phone_otp(
        self,
        *,
        account_id: str,
        session_scope: str,
        phone_e164: str,
        channel: str | None = None,
        device_fingerprint: str | None = None,
        client_ip: str | None = None,
    ) -> OtpRequestResult:
        policy = self._require_policy()
        if policy is None:
            return OtpRequestResult(
                outcome=AuthOutcome.REJECTED,
                reason=AuthReason.AUTH_POLICY_UNCONFIGURED,
            )
        if not policy.phone_verification_required:
            # D-046 / #64 R6: phone verification is off, so refuse before any database work.
            return OtpRequestResult(outcome=AuthOutcome.REJECTED, reason=AuthReason.SMS_UNAVAILABLE)
        if session_scope != "onboarding":
            return OtpRequestResult(
                outcome=AuthOutcome.REJECTED,
                reason=AuthReason.SESSION_SCOPE_INVALID,
            )
        resolved_channel = self._resolve_channel(channel, policy)
        if resolved_channel is None:
            return OtpRequestResult(
                outcome=AuthOutcome.REJECTED,
                reason=AuthReason.CHANNEL_UNSUPPORTED,
            )
        parsed = self._hash_phone_safe(phone_e164)
        if parsed is None:
            return OtpRequestResult(
                outcome=AuthOutcome.REJECTED,
                reason=AuthReason.INVALID_PHONE,
            )
        normalized_e164, phone_hash = parsed

        # PR22-R1 / PR22-C1 / PR22-C2: serialize same-challenge state in TX #1, then dispatch outside TX.
        prepared: _PreparedOtpDispatch | None = None
        try:
            with self._uow.write_transaction() as tx:
                account = tx.find_account_by_id_for_update(account_id)
                now = tx.read_clock()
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
                    channel=resolved_channel,
                    device_fingerprint=device_fingerprint,
                    client_ip=client_ip,
                )
                if isinstance(prep, OtpRequestResult):
                    return prep
                prepared = prep
        except AuthPersistenceError:
            return OtpRequestResult(
                outcome=AuthOutcome.CONTENTION,
                reason=AuthReason.PERSISTENCE_UNAVAILABLE,
            )

        assert prepared is not None
        return self._deliver_committed_otp(
            prepared=prepared,
            phone_e164=normalized_e164,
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
                account = tx.find_account_by_id_for_update(account_id)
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

                reject_reason = self._verify_and_consume_otp_in_tx(
                    tx,
                    phone_hash=phone_hash,
                    purpose="phone_verify",
                    candidate_otp=otp_code,
                    policy=policy,
                    expected_account_id=account_id,
                    match_account=True,
                )
                if reject_reason is not None:
                    return OnboardingPhoneVerifyResult(
                        outcome=AuthOutcome.REJECTED,
                        reason=reject_reason,
                    )

                now = tx.read_clock()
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
        client_ip: str | None = None,
    ) -> NonceResult:
        policy = self._require_policy()
        if policy is None:
            return NonceResult(
                outcome=AuthOutcome.REJECTED,
                reason=AuthReason.AUTH_POLICY_UNCONFIGURED,
            )
        if purpose not in ("link_google", "new_device_backup", "recovery_start", "google_signin"):
            return NonceResult(outcome=AuthOutcome.REJECTED, reason=AuthReason.INVALID_INPUT)
        if purpose == "google_signin" and policy.phone_verification_required:
            return NonceResult(outcome=AuthOutcome.REJECTED, reason=AuthReason.GOOGLE_SIGNIN_DISABLED)
        if purpose in ("link_google", "new_device_backup") and account_id is None:
            return NonceResult(outcome=AuthOutcome.REJECTED, reason=AuthReason.SESSION_SCOPE_INVALID)

        # Budget key: anonymous recovery -> hashed client IP (one shared bucket when unknown);
        # authenticated purposes -> hashed account id. Raw values are never stored.
        if purpose in ("recovery_start", "google_signin"):
            if purpose == "google_signin":
                scope_kind, limit = "nonce_signin", policy.google_signin_nonce_max_per_ip_window
            else:
                scope_kind, limit = "nonce_ip", policy.nonce_max_per_ip_window
            ip = _nonce_ip_bucket(client_ip)
            scope_key = (
                hmac_digest(self._pepper, "nonce-ip", ip)
                if ip
                else hmac_digest(self._pepper, "nonce-ip-unknown")
            )
        else:
            scope_kind, limit = "nonce_acct", policy.nonce_max_per_account_window
            scope_key = hmac_digest(self._pepper, "nonce-acct", str(account_id))

        nonce = generate_nonce()
        try:
            with self._uow.write_transaction() as tx:
                now = tx.read_clock()
                window_start = _otp_window_start(now, window_seconds=policy.nonce_rate_window_seconds)
                count = tx.increment_abuse_counter(
                    scope_kind=scope_kind,
                    scope_key_hash=scope_key,
                    window_start=window_start,
                    kind="dispatch",
                )
                if count > limit:
                    # Return (never raise) so the transaction commits and the counter persists.
                    return NonceResult(outcome=AuthOutcome.REJECTED, reason=AuthReason.RATE_LIMITED)
                tx.insert_auth_nonce(
                    nonce=nonce,
                    account_id=account_id,
                    purpose=purpose,
                    expires_at=now + timedelta(seconds=policy.nonce_ttl_seconds),
                )
                # Bounded opportunistic cleanup; no scheduler exists, so traffic drives it.
                tx.purge_expired_auth_nonces(
                    cutoff=now - timedelta(seconds=policy.nonce_purge_grace_seconds),
                    limit=policy.nonce_purge_batch,
                )
                tx.purge_old_nonce_counters(
                    cutoff=window_start - timedelta(seconds=policy.nonce_rate_window_seconds),
                    limit=policy.nonce_purge_batch,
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

    def signin_with_google(
        self,
        *,
        id_token: str,
        nonce: str,
        device_fingerprint: str | None = None,
    ) -> GoogleSigninResult:
        """Google-first sign-in (D-046): existing link -> session; new sub -> new account."""
        policy = self._require_policy()
        if policy is None:
            return GoogleSigninResult(
                outcome=AuthOutcome.REJECTED, reason=AuthReason.AUTH_POLICY_UNCONFIGURED
            )
        if policy.phone_verification_required:
            return GoogleSigninResult(
                outcome=AuthOutcome.REJECTED, reason=AuthReason.GOOGLE_SIGNIN_DISABLED
            )
        try:
            identity = self._google.verify(id_token, expected_nonce=nonce)
        except GoogleVerificationUnavailableError:
            return GoogleSigninResult(
                outcome=AuthOutcome.REJECTED, reason=AuthReason.GOOGLE_UNAVAILABLE
            )
        except GoogleVerificationError:
            return GoogleSigninResult(
                outcome=AuthOutcome.REJECTED, reason=AuthReason.GOOGLE_VERIFICATION_FAILED
            )

        try:
            with self._uow.write_transaction() as tx:
                now = tx.read_clock()
                if not tx.consume_auth_nonce(
                    nonce=nonce, account_id=None, purpose="google_signin", used_at=now
                ):
                    return GoogleSigninResult(
                        outcome=AuthOutcome.REJECTED, reason=AuthReason.NONCE_INVALID
                    )
                account = tx.find_account_by_google_sub(identity.sub)
                new_account = account is None
                if account is None:
                    account = tx.insert_account_without_profile(
                        account_id=str(uuid.uuid4()), created_at=now
                    )
                    tx.insert_google_link(
                        account_id=account.account_id,
                        google_sub=identity.sub,
                        nonce_used=nonce,
                        linked_at=now,
                    )
                    tx.upsert_backup_method(
                        account_id=account.account_id, method="google", established_at=now
                    )
                    tx.mark_onboarding_complete(account.account_id, now)
                session, token = self._issue_session(
                    tx,
                    account_id=account.account_id,
                    session_scope="full",
                    backup_verified=True,
                    device_fingerprint=device_fingerprint,
                    now=now,
                    policy=policy,
                )
                return GoogleSigninResult(
                    outcome=AuthOutcome.APPLIED,
                    account_id=account.account_id,
                    session_token=token,
                    session_id=session.session_id,
                    new_account=new_account,
                    profile_complete=account.declared_dob is not None,
                )
        except AuthDuplicateError:
            # Two first sign-ins with the same Google subject raced; the caller retries.
            return GoogleSigninResult(
                outcome=AuthOutcome.CONTENTION, reason=AuthReason.PERSISTENCE_UNAVAILABLE
            )
        except AuthPersistenceError:
            return GoogleSigninResult(
                outcome=AuthOutcome.CONTENTION, reason=AuthReason.PERSISTENCE_UNAVAILABLE
            )

    def complete_profile(
        self,
        *,
        account_id: str,
        session_scope: str,
        display_name: str,
        declared_dob: date,
        adult_declaration_accepted: bool,
    ) -> ProfileCompleteResult:
        """Set name, private DOB and 18+ declaration together, once, with the existing age rules."""
        if self._require_policy() is None:
            return ProfileCompleteResult(
                outcome=AuthOutcome.REJECTED, reason=AuthReason.AUTH_POLICY_UNCONFIGURED
            )
        if session_scope != "full":
            return ProfileCompleteResult(
                outcome=AuthOutcome.REJECTED, reason=AuthReason.SESSION_SCOPE_INVALID
            )
        if not adult_declaration_accepted:
            return ProfileCompleteResult(
                outcome=AuthOutcome.REJECTED, reason=AuthReason.ADULT_DECLARATION_REQUIRED
            )
        cleaned_name = display_name.strip()
        if not cleaned_name or len(cleaned_name) > 100:
            return ProfileCompleteResult(
                outcome=AuthOutcome.REJECTED, reason=AuthReason.INVALID_DISPLAY_NAME
            )
        try:
            with self._uow.write_transaction() as tx:
                account = tx.find_account_by_id_for_update(account_id)
                now = tx.read_clock()
                if account is None:
                    return ProfileCompleteResult(
                        outcome=AuthOutcome.REJECTED, reason=AuthReason.ACCOUNT_NOT_FOUND
                    )
                if account.declared_dob is not None:
                    return ProfileCompleteResult(
                        outcome=AuthOutcome.REJECTED, reason=AuthReason.PROFILE_ALREADY_COMPLETE
                    )
                age_eval = evaluate_age_declaration(declared_dob, now)
                if age_eval.kind is AgeKind.REJECTED:
                    reason_map = {
                        "underage": AuthReason.UNDERAGE,
                        "invalid_dob": AuthReason.INVALID_DOB,
                        "future_dob": AuthReason.FUTURE_DOB,
                    }
                    return ProfileCompleteResult(
                        outcome=AuthOutcome.REJECTED,
                        reason=reason_map.get(
                            age_eval.reason.value if age_eval.reason else "",
                            AuthReason.INVALID_DOB,
                        ),
                    )
                updated = tx.set_account_profile_if_missing(
                    account_id=account_id,
                    display_name=cleaned_name,
                    declared_dob=declared_dob,
                    declaration_accepted_at=now,
                )
                if updated is None:
                    return ProfileCompleteResult(
                        outcome=AuthOutcome.REJECTED, reason=AuthReason.PROFILE_ALREADY_COMPLETE
                    )
                return ProfileCompleteResult(
                    outcome=AuthOutcome.APPLIED, calculated_age=age_eval.calculated_age
                )
        except AuthPersistenceError:
            return ProfileCompleteResult(
                outcome=AuthOutcome.CONTENTION, reason=AuthReason.PERSISTENCE_UNAVAILABLE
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

    def request_signin_otp(
        self,
        *,
        phone_e164: str,
        channel: str | None = None,
        device_fingerprint: str | None = None,
        client_ip: str | None = None,
    ) -> OtpRequestResult:
        """Stage-1 uniform OTP request for sign-in (never reveals account existence)."""
        policy = self._require_policy()
        if policy is None:
            return OtpRequestResult(
                outcome=AuthOutcome.REJECTED,
                reason=AuthReason.AUTH_POLICY_UNCONFIGURED,
            )
        if not policy.phone_verification_required:
            # D-046 / #64 R6: phone verification is off, so refuse before any database work.
            return OtpRequestResult(outcome=AuthOutcome.REJECTED, reason=AuthReason.SMS_UNAVAILABLE)
        resolved_channel = self._resolve_channel(channel, policy)
        if resolved_channel is None:
            return OtpRequestResult(
                outcome=AuthOutcome.REJECTED,
                reason=AuthReason.CHANNEL_UNSUPPORTED,
            )
        parsed = self._hash_phone_safe(phone_e164)
        if parsed is None:
            return OtpRequestResult(outcome=AuthOutcome.REJECTED, reason=AuthReason.INVALID_PHONE)
        normalized_e164, phone_hash = parsed

        prepared: _PreparedOtpDispatch | None = None
        try:
            with self._uow.write_transaction() as tx:
                now = tx.read_clock()
                tx.acquire_otp_binding_lock(
                    phone_hash=phone_hash, purpose="new_device", account_id=None
                )
                now = tx.read_clock()
                rate_reject = self._enforce_dispatch_abuse_budgets(
                    tx,
                    now=now,
                    phone_hash=phone_hash,
                    device_fingerprint=device_fingerprint,
                    client_ip=client_ip,
                    policy=policy,
                )
                if rate_reject is not None:
                    return rate_reject

                account = tx.find_account_by_phone_hash(phone_hash)
                if account is None:
                    return OtpRequestResult(
                        outcome=AuthOutcome.APPLIED,
                        challenge_id=str(uuid.uuid4()),
                        expires_in_seconds=policy.otp_ttl_seconds,
                        otp_length=policy.otp_length,
                        channel=resolved_channel,
                        delivery_status="sent",
                    )

                prep = self._prepare_otp_in_tx(
                    tx,
                    now=now,
                    phone_hash=phone_hash,
                    purpose="new_device",
                    account_id=account.account_id,
                    policy=policy,
                    channel=resolved_channel,
                    device_fingerprint=device_fingerprint,
                    client_ip=client_ip,
                    already_counted_dispatch=True,
                )
                if isinstance(prep, OtpRequestResult):
                    return prep
                prepared = prep
        except AuthPersistenceError:
            return OtpRequestResult(
                outcome=AuthOutcome.CONTENTION,
                reason=AuthReason.PERSISTENCE_UNAVAILABLE,
            )

        assert prepared is not None
        return self._deliver_committed_otp(
            prepared=prepared,
            phone_e164=normalized_e164,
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
                account = tx.find_account_by_phone_hash(phone_hash)
                reject_reason = self._verify_and_consume_otp_in_tx(
                    tx,
                    phone_hash=phone_hash,
                    purpose="new_device",
                    candidate_otp=otp_code,
                    policy=policy,
                    expected_account_id=account.account_id if account is not None else None,
                    match_account=account is not None,
                )
                if reject_reason is not None:
                    return SigninVerifyResult(
                        outcome=AuthOutcome.REJECTED,
                        reason=reject_reason,
                    )

                if account is None:
                    return SigninVerifyResult(
                        outcome=AuthOutcome.REJECTED, reason=AuthReason.ACCOUNT_NOT_FOUND
                    )
                now = tx.read_clock()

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

        # Perform Google signature/JWKS verification strictly outside database locks.
        verified_google_sub: str | None = None
        if google_id_token is not None:
            if not nonce:
                return SimpleAuthResult(
                    outcome=AuthOutcome.REJECTED, reason=AuthReason.INVALID_INPUT
                )
            try:
                verified_google_sub = self._google.verify(
                    google_id_token, expected_nonce=nonce
                ).sub
            except GoogleVerificationUnavailableError:
                return SimpleAuthResult(
                    outcome=AuthOutcome.REJECTED, reason=AuthReason.GOOGLE_UNAVAILABLE
                )
            except GoogleVerificationError:
                return SimpleAuthResult(
                    outcome=AuthOutcome.REJECTED,
                    reason=AuthReason.GOOGLE_VERIFICATION_FAILED,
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
                    if verified_google_sub is None or not nonce:
                        return SimpleAuthResult(
                            outcome=AuthOutcome.REJECTED, reason=AuthReason.INVALID_INPUT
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
                    linked = tx.find_account_by_google_sub(verified_google_sub)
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
        channel: str | None = None,
        device_fingerprint: str | None = None,
        client_ip: str | None = None,
    ) -> OtpRequestResult:
        policy = self._require_policy()
        if policy is None:
            return OtpRequestResult(
                outcome=AuthOutcome.REJECTED, reason=AuthReason.AUTH_POLICY_UNCONFIGURED
            )
        if not policy.phone_verification_required:
            # D-046 / #64 R6: phone verification is off, so refuse before any database work.
            return OtpRequestResult(outcome=AuthOutcome.REJECTED, reason=AuthReason.SMS_UNAVAILABLE)
        if session_scope != "recovery_restricted":
            return OtpRequestResult(
                outcome=AuthOutcome.REJECTED, reason=AuthReason.SESSION_SCOPE_INVALID
            )
        resolved_channel = self._resolve_channel(channel, policy)
        if resolved_channel is None:
            return OtpRequestResult(
                outcome=AuthOutcome.REJECTED, reason=AuthReason.CHANNEL_UNSUPPORTED
            )
        parsed = self._hash_phone_safe(new_phone_e164)
        if parsed is None:
            return OtpRequestResult(outcome=AuthOutcome.REJECTED, reason=AuthReason.INVALID_PHONE)
        normalized_e164, phone_hash = parsed
        prepared: _PreparedOtpDispatch | None = None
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
                    channel=resolved_channel,
                    device_fingerprint=device_fingerprint,
                    client_ip=client_ip,
                )
                if isinstance(prep, OtpRequestResult):
                    return prep
                prepared = prep
        except AuthPersistenceError:
            return OtpRequestResult(
                outcome=AuthOutcome.CONTENTION,
                reason=AuthReason.PERSISTENCE_UNAVAILABLE,
            )

        assert prepared is not None
        return self._deliver_committed_otp(
            prepared=prepared,
            phone_e164=normalized_e164,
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
                reject_reason = self._verify_and_consume_otp_in_tx(
                    tx,
                    phone_hash=new_phone_hash,
                    purpose="phone_replace",
                    candidate_otp=otp_code,
                    policy=policy,
                    expected_account_id=account_id,
                    match_account=True,
                )
                if reject_reason is not None:
                    return PhoneReplaceResult(
                        outcome=AuthOutcome.REJECTED,
                        reason=reject_reason,
                    )

                now = tx.read_clock()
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

                phone_required = self._policy is None or self._policy.phone_verification_required
                profile_missing = account.declared_dob is None
                today = now.astimezone(timezone.utc).date()
                age_eval = (
                    None if profile_missing else evaluate_age_declaration(account.declared_dob, now)
                )
                calculated_age = (
                    compute_age_years(account.declared_dob, today)
                    if not profile_missing and account.declared_dob <= today
                    else None
                )
                latest_dob = tx.find_latest_dob_correction_request(account.account_id)
                latest_dob_summary = _to_dob_correction_summary(latest_dob)

                if session.session_scope == "recovery_restricted":
                    state = VerificationStatus.RECOVERY_RESTRICTED
                elif phone_required and not phone_verified:
                    state = VerificationStatus.PHONE_UNVERIFIED
                elif profile_missing:
                    state = VerificationStatus.PROFILE_INCOMPLETE
                elif account.age_restricted or age_eval.kind is not AgeKind.ACCEPTED:
                    state = VerificationStatus.AGE_RESTRICTED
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
                    adult_declaration_accepted=not account.age_restricted and not profile_missing,
                    verification_status=state,
                    session_id=session.session_id,
                    session_scope=session.session_scope,
                    backup_established=backup_established,
                    backup_verified=session.backup_verified,
                    latest_dob_correction=latest_dob_summary,
                    phone_verification_required=phone_required,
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
        policy = self._require_policy()
        if policy is None:
            return DobCorrectionResult(
                outcome=AuthOutcome.REJECTED, reason=AuthReason.AUTH_POLICY_UNCONFIGURED
            )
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
                # Lock account row first to serialize concurrent correction submissions.
                account = tx.find_account_by_id_for_update(account_id)
                now = tx.read_clock()
                if account is None:
                    return DobCorrectionResult(
                        outcome=AuthOutcome.REJECTED, reason=AuthReason.ACCOUNT_NOT_FOUND
                    )
                if account.declared_dob is None:
                    return DobCorrectionResult(
                        outcome=AuthOutcome.REJECTED, reason=AuthReason.PROFILE_INCOMPLETE
                    )
                today = now.astimezone(timezone.utc).date()
                if requested_dob > today or requested_dob.year < 1900:
                    return DobCorrectionResult(
                        outcome=AuthOutcome.REJECTED, reason=AuthReason.INVALID_DOB
                    )

                latest = tx.find_latest_dob_correction_request(account_id)
                if latest is not None:
                    cooldown = timedelta(days=policy.dob_correction_cooldown_days)
                    if latest.status == "pending" or (now - latest.created_at) < cooldown:
                        return DobCorrectionResult(
                            outcome=AuthOutcome.REJECTED,
                            reason=AuthReason.DOB_CORRECTION_RATE_LIMITED,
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
                if account.age_restricted or account.declared_dob is None:
                    return PublicActorProfile(display_name="Unavailable", age=None, unavailable=True)
                age_eval = evaluate_age_declaration(account.declared_dob, now)
                if age_eval.kind is not AgeKind.ACCEPTED or age_eval.calculated_age is None:
                    return PublicActorProfile(display_name="Unavailable", age=None, unavailable=True)
                return PublicActorProfile(
                    display_name=account.display_name, age=age_eval.calculated_age, unavailable=False
                )
        except AuthPersistenceError:
            return None

    def _abuse_scopes(
        self,
        *,
        phone_hash: str,
        device_fingerprint: str | None,
        client_ip: str | None,
    ) -> list[tuple[str, str]]:
        scopes: list[tuple[str, str]] = [("phone", phone_hash)]
        if device_fingerprint and device_fingerprint.strip():
            dev_hash = hmac_digest(self._pepper, "device-abuse", device_fingerprint.strip())
            scopes.append(("device", dev_hash))
        if client_ip and client_ip.strip():
            ip_hash = hmac_digest(self._pepper, "ip-abuse", client_ip.strip())
            scopes.append(("ip", ip_hash))
        scopes.sort()
        return scopes

    def _enforce_dispatch_abuse_budgets(
        self,
        tx: AuthTransaction,
        *,
        now: datetime,
        phone_hash: str,
        device_fingerprint: str | None,
        client_ip: str | None,
        policy: AuthPolicyConfig,
    ) -> OtpRequestResult | None:
        window_start = _otp_window_start(now, window_seconds=policy.otp_rate_window_seconds)
        limits = {
            "phone": policy.otp_max_dispatch_per_window,
            "device": policy.otp_max_dispatch_per_device_window,
            "ip": policy.otp_max_dispatch_per_ip_window,
        }
        for scope_kind, scope_key_hash in self._abuse_scopes(
            phone_hash=phone_hash,
            device_fingerprint=device_fingerprint,
            client_ip=client_ip,
        ):
            count = tx.increment_abuse_counter(
                scope_kind=scope_kind,
                scope_key_hash=scope_key_hash,
                window_start=window_start,
                kind="dispatch",
            )
            if scope_kind == "phone":
                legacy_count = tx.increment_otp_dispatch(
                    phone_hash=phone_hash, window_start=window_start
                )
                count = max(count, legacy_count)
            if count > limits[scope_kind]:
                return OtpRequestResult(
                    outcome=AuthOutcome.REJECTED, reason=AuthReason.RATE_LIMITED
                )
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
        channel: str = "whatsapp",
        device_fingerprint: str | None = None,
        client_ip: str | None = None,
        already_counted_dispatch: bool = False,
    ) -> _PreparedOtpDispatch | OtpRequestResult:
        tx.acquire_otp_binding_lock(
            phone_hash=phone_hash, purpose=purpose, account_id=account_id
        )
        now = tx.read_clock()

        if not already_counted_dispatch:
            rate_reject = self._enforce_dispatch_abuse_budgets(
                tx,
                now=now,
                phone_hash=phone_hash,
                device_fingerprint=device_fingerprint,
                client_ip=client_ip,
                policy=policy,
            )
            if rate_reject is not None:
                return rate_reject

        if account_id is not None and purpose in ("phone_verify", "phone_replace"):
            tx.invalidate_other_account_otp_challenges(
                account_id=account_id,
                purpose=purpose,
                keep_phone_hash=phone_hash,
                invalidated_at=now,
            )

        existing = tx.find_active_otp_challenge_for_update(
            phone_hash=phone_hash,
            purpose=purpose,
            account_id=account_id,
            match_account=True,
        )
        now = tx.read_clock()

        live_same_challenge = (
            existing is not None
            and existing.invalidated_at is None
            and existing.used_at is None
            and existing.expires_at.astimezone(timezone.utc) > now.astimezone(timezone.utc)
            and existing.attempt_count < policy.otp_max_attempts
            and existing.key_version in self._otp_keys
        )

        if live_same_challenge and existing is not None:
            if existing.last_sent_at is not None:
                elapsed = (
                    now.astimezone(timezone.utc) - existing.last_sent_at.astimezone(timezone.utc)
                ).total_seconds()
                if elapsed < policy.otp_resend_cooldown_seconds:
                    return OtpRequestResult(
                        outcome=AuthOutcome.REJECTED, reason=AuthReason.OTP_COOLDOWN
                    )
            if existing.resend_count >= policy.otp_max_sends_per_challenge:
                return OtpRequestResult(
                    outcome=AuthOutcome.REJECTED, reason=AuthReason.RATE_LIMITED
                )
            updated = tx.bump_otp_resend(
                challenge_id=existing.challenge_id,
                channel=channel,
                sent_at=now,
                expected_resend_count=existing.resend_count,
            )
            if updated is None:
                raise AuthStateConflictError("Concurrent resend update on OTP challenge")
            otp_code = derive_otp_code(
                key=self._otp_keys[updated.key_version],
                key_version=updated.key_version,
                challenge_id=updated.challenge_id,
                nonce=updated.nonce,
                phone_hash=updated.phone_hash,
                purpose=updated.purpose,
                account_id=updated.account_id,
                otp_length=policy.otp_length,
            )
            dispatch_id = str(uuid.uuid4())
            tx.insert_otp_dispatch(
                dispatch_id=dispatch_id,
                challenge_id=updated.challenge_id,
                channel=channel,
                send_seq=updated.resend_count,
                status="pending",
                created_at=now,
            )
            remaining = max(
                1,
                int(
                    (
                        updated.expires_at.astimezone(timezone.utc)
                        - now.astimezone(timezone.utc)
                    ).total_seconds()
                ),
            )
            return _PreparedOtpDispatch(
                challenge_id=updated.challenge_id,
                dispatch_id=dispatch_id,
                otp_code=otp_code,
                channel=channel,
                send_seq=updated.resend_count,
                expires_in_seconds=remaining,
            )

        if existing is not None:
            tx.invalidate_otp_challenge_by_id(existing.challenge_id, now)

        challenge_id = str(uuid.uuid4())
        nonce = generate_nonce()
        key_version = self._active_key_version
        otp_code = derive_otp_code(
            key=self._otp_keys[key_version],
            key_version=key_version,
            challenge_id=challenge_id,
            nonce=nonce,
            phone_hash=phone_hash,
            purpose=purpose,
            account_id=account_id,
            otp_length=policy.otp_length,
        )
        challenge = tx.insert_otp_challenge(
            challenge_id=challenge_id,
            account_id=account_id,
            phone_hash=phone_hash,
            purpose=purpose,
            otp_hash=hash_otp(
                otp_code,
                nonce,
                self._pepper,
                challenge_id=challenge_id,
                key_version=key_version,
            ),
            expires_at=otp_expires_at(now, ttl_seconds=policy.otp_ttl_seconds),
            nonce=nonce,
            key_version=key_version,
            channel=channel,
            resend_count=1,
            last_sent_at=now,
        )
        dispatch_id = str(uuid.uuid4())
        tx.insert_otp_dispatch(
            dispatch_id=dispatch_id,
            challenge_id=challenge.challenge_id,
            channel=channel,
            send_seq=1,
            status="pending",
            created_at=now,
        )
        return _PreparedOtpDispatch(
            challenge_id=challenge.challenge_id,
            dispatch_id=dispatch_id,
            otp_code=otp_code,
            channel=channel,
            send_seq=1,
            expires_in_seconds=policy.otp_ttl_seconds,
        )

    def _verify_and_consume_otp_in_tx(
        self,
        tx: AuthTransaction,
        *,
        phone_hash: str,
        purpose: str,
        candidate_otp: str,
        policy: AuthPolicyConfig,
        expected_account_id: str | None,
        match_account: bool,
    ) -> AuthReason | None:
        now = tx.read_clock()
        window_start = _otp_window_start(now, window_seconds=policy.otp_rate_window_seconds)
        attempt_count = tx.increment_abuse_counter(
            scope_kind="phone",
            scope_key_hash=phone_hash,
            window_start=window_start,
            kind="attempt",
        )
        legacy_attempts = tx.increment_otp_attempt(
            phone_hash=phone_hash, window_start=window_start
        )
        if max(attempt_count, legacy_attempts) > policy.otp_max_attempt_per_window:
            return AuthReason.RATE_LIMITED

        challenge = tx.find_active_otp_challenge_for_update(
            phone_hash=phone_hash,
            purpose=purpose,
            account_id=expected_account_id,
            match_account=match_account,
        )
        if challenge is None:
            return AuthReason.OTP_MISMATCH

        # PR22-C3: re-read DB clock strictly AFTER rate-limit & challenge row locks.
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
                challenge_id=challenge.challenge_id,
                key_version=challenge.key_version,
            ),
            candidate_otp=candidate_otp,
            phone_hash=phone_hash,
            purpose=purpose,
            pepper=self._pepper,
            evaluated_at=now,
            otp_length=policy.otp_length,
            max_attempts=policy.otp_max_attempts,
            expected_account_id=expected_account_id,
            allowed_key_versions=self._otp_keys.keys(),
        )
        if verdict.kind is OtpVerifyKind.REJECTED:
            if verdict.reason is OtpVerifyReason.WRONG_CODE:
                tx.increment_otp_attempts(challenge.challenge_id)
            return _map_otp_reject_reason(verdict.reason)

        if not tx.mark_otp_used(
            challenge.challenge_id, now, max_attempts=policy.otp_max_attempts
        ):
            # Re-check whether expiry/exhaustion occurred right before final atomic UPDATE.
            latest = tx.find_active_otp_challenge_for_update(
                phone_hash=phone_hash,
                purpose=purpose,
                account_id=expected_account_id,
                match_account=match_account,
            )
            if latest is None:
                return AuthReason.OTP_USED
            return AuthReason.OTP_EXPIRED
        return None

    def _deliver_committed_otp(
        self,
        *,
        prepared: _PreparedOtpDispatch,
        phone_e164: str,
        policy: AuthPolicyConfig,
    ) -> OtpRequestResult:
        """PR22-C1 / PR22-C2: dispatch OTP strictly *after* TX #1 commits."""
        try:
            receipt = self._otp.send_otp(
                phone_e164=phone_e164,
                otp_code=prepared.otp_code,
                channel=prepared.channel,
                challenge_id=prepared.challenge_id,
                send_seq=prepared.send_seq,
            )
            self._record_dispatch_outcome(
                challenge_id=prepared.challenge_id,
                dispatch_id=prepared.dispatch_id,
                status="sent",
                provider_ref=receipt.provider_ref,
                error_code=None,
                invalidate_if_never_delivered=False,
            )
            return OtpRequestResult(
                outcome=AuthOutcome.APPLIED,
                challenge_id=prepared.challenge_id,
                expires_in_seconds=prepared.expires_in_seconds,
                otp_length=policy.otp_length,
                channel=receipt.channel,
                delivery_status="sent",
            )
        except OtpUnavailableError:
            self._record_dispatch_outcome(
                challenge_id=prepared.challenge_id,
                dispatch_id=prepared.dispatch_id,
                status="failed",
                provider_ref=None,
                error_code="unavailable",
                invalidate_if_never_delivered=True,
            )
            return OtpRequestResult(
                outcome=AuthOutcome.REJECTED, reason=AuthReason.SMS_UNAVAILABLE
            )
        except OtpRateLimitedError:
            self._record_dispatch_outcome(
                challenge_id=prepared.challenge_id,
                dispatch_id=prepared.dispatch_id,
                status="failed",
                provider_ref=None,
                error_code="provider_rate_limited",
                invalidate_if_never_delivered=True,
            )
            return OtpRequestResult(
                outcome=AuthOutcome.REJECTED, reason=AuthReason.RATE_LIMITED
            )
        except OtpDispatchRejectedError:
            # Deterministic provider rejection before delivery.
            self._record_dispatch_outcome(
                challenge_id=prepared.challenge_id,
                dispatch_id=prepared.dispatch_id,
                status="failed",
                provider_ref=None,
                error_code="rejected",
                invalidate_if_never_delivered=True,
            )
            return OtpRequestResult(
                outcome=AuthOutcome.REJECTED, reason=AuthReason.SMS_FAILED
            )
        except (OtpDispatchAmbiguousError, OtpDispatchError):
            # Ambiguous outcome (provider may have delivered before timeout/lost response):
            # record 'ambiguous' and preserve the challenge so user can verify if received.
            self._record_dispatch_outcome(
                challenge_id=prepared.challenge_id,
                dispatch_id=prepared.dispatch_id,
                status="ambiguous",
                provider_ref=None,
                error_code="ambiguous",
                invalidate_if_never_delivered=False,
            )
            return OtpRequestResult(
                outcome=AuthOutcome.REJECTED, reason=AuthReason.SMS_FAILED
            )

    def _record_dispatch_outcome(
        self,
        *,
        challenge_id: str,
        dispatch_id: str,
        status: str,
        provider_ref: str | None,
        error_code: str | None,
        invalidate_if_never_delivered: bool,
    ) -> None:
        try:
            with self._uow.write_transaction() as tx:
                now = tx.read_clock()
                tx.update_otp_dispatch_status(
                    dispatch_id=dispatch_id,
                    status=status,
                    provider_ref=provider_ref,
                    error_code=error_code,
                    updated_at=now,
                )
                if invalidate_if_never_delivered and not tx.has_sent_or_ambiguous_dispatch(
                    challenge_id
                ):
                    tx.invalidate_otp_challenge_by_id(challenge_id, now)
        except AuthPersistenceError:
            pass


@dataclass(frozen=True)
class _PreparedOtpDispatch:
    challenge_id: str
    dispatch_id: str
    otp_code: str
    channel: str
    send_seq: int
    expires_in_seconds: int


def _to_dob_correction_summary(
    record: DobCorrectionRequestRecord | None,
) -> DobCorrectionStatusSummary | None:
    if record is None:
        return None
    if record.status == "pending":
        msg = "Your date-of-birth correction request is pending review. Your current age remains unchanged until a decision is made."
    elif record.status == "approved":
        if record.outcome_reason == "approved_under_18_restricted":
            msg = (
                "Your date-of-birth correction was approved. Your account is restricted from 18+ meetups "
                "and any upcoming plans or requests have been cancelled or withdrawn."
            )
        else:
            msg = "Your date-of-birth correction request was approved and your displayed age has been updated."
    else:
        msg = "Your date-of-birth correction request was declined."
    return DobCorrectionStatusSummary(
        request_id=record.request_id,
        status=record.status,
        created_at=record.created_at,
        reviewed_at=record.reviewed_at,
        outcome_message=msg,
    )


def _nonce_ip_bucket(client_ip: str | None) -> str:
    """Normalize an IP for budgeting: IPv6 -> its /64, IPv4-mapped IPv6 -> IPv4; blank -> ''."""
    raw = (client_ip or "").strip()
    try:
        addr = ipaddress.ip_address(raw)
    except ValueError:
        return raw  # e.g. 'peer:<non-ip transport>' or blank (blank = shared unknown bucket)
    if isinstance(addr, ipaddress.IPv6Address):
        if addr.ipv4_mapped is not None:
            return str(addr.ipv4_mapped)
        return str(ipaddress.ip_network(f"{addr}/64", strict=False))
    return str(addr)


_NONCE_ENV_FIELDS = {
    "DAY_NONCE_MAX_PER_IP_WINDOW": "nonce_max_per_ip_window",
    "DAY_NONCE_MAX_PER_ACCOUNT_WINDOW": "nonce_max_per_account_window",
    "DAY_NONCE_RATE_WINDOW_SECONDS": "nonce_rate_window_seconds",
    "DAY_NONCE_PURGE_BATCH": "nonce_purge_batch",
    "DAY_NONCE_PURGE_GRACE_SECONDS": "nonce_purge_grace_seconds",
    "DAY_NONCE_GOOGLE_SIGNIN_MAX_PER_IP_WINDOW": "google_signin_nonce_max_per_ip_window",
}


def nonce_policy_overrides_from_env(environ: Mapping[str, str]) -> dict[str, int]:
    """Read DAY_NONCE_* integer overrides; unset names are skipped, bad values raise ValueError.

    Use with ``dataclasses.replace(policy, **overrides)``; range checks happen in AuthPolicyConfig.
    """
    out: dict[str, int] = {}
    for env_name, field in _NONCE_ENV_FIELDS.items():
        if env_name not in environ:
            continue
        raw = environ[env_name].strip()
        if not raw.isascii() or not raw.isdigit():
            raise ValueError(f"{env_name} must be a non-negative integer.")
        out[field] = int(raw)
    return out


def _otp_window_start(evaluated_at: datetime, *, window_seconds: int) -> datetime:
    epoch_seconds = int(evaluated_at.astimezone(timezone.utc).timestamp())
    bucket = (epoch_seconds // window_seconds) * window_seconds
    return datetime.fromtimestamp(bucket, tz=timezone.utc)


def _map_otp_reject_reason(reason: OtpVerifyReason) -> AuthReason:
    mapping = {
        OtpVerifyReason.EXPIRED: AuthReason.OTP_EXPIRED,
        OtpVerifyReason.KEY_RETIRED: AuthReason.OTP_EXPIRED,
        OtpVerifyReason.INVALIDATED: AuthReason.OTP_MISMATCH,
        OtpVerifyReason.USED: AuthReason.OTP_USED,
        OtpVerifyReason.EXHAUSTED: AuthReason.OTP_EXHAUSTED,
        OtpVerifyReason.WRONG_CODE: AuthReason.OTP_WRONG_CODE,
        OtpVerifyReason.PURPOSE_MISMATCH: AuthReason.OTP_MISMATCH,
        OtpVerifyReason.PHONE_MISMATCH: AuthReason.OTP_MISMATCH,
        OtpVerifyReason.ACCOUNT_MISMATCH: AuthReason.OTP_MISMATCH,
    }
    return mapping.get(reason, AuthReason.OTP_WRONG_CODE)
