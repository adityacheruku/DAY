"""Pure auth domain: age/DOB evaluation, E.164 normalization, OTP & recovery helpers.

Zero framework, transport, or storage imports. Uses Python stdlib crypto primitives
(hmac, hashlib, secrets) with keyed HMAC digests rather than custom algorithms.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from enum import Enum
import hashlib
import hmac
import re
import secrets
from typing import NamedTuple


_E164_RE = re.compile(r"^\+[1-9][0-9]{4,14}$")

RECOVERY_CODE_COUNT = 8
_RECOVERY_ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"


class AgeReason(Enum):
    UNDERAGE = "underage"
    INVALID_DOB = "invalid_dob"
    FUTURE_DOB = "future_dob"
    ACCEPTED = "accepted"


class AgeKind(Enum):
    REJECTED = "rejected"
    ACCEPTED = "accepted"


@dataclass(frozen=True)
class AgeEvaluation:
    kind: AgeKind
    reason: AgeReason | None
    calculated_age: int | None


def normalize_phone_e164(raw: str) -> str:
    """Validate and normalize an E.164 mobile number; raises ValueError on invalid input."""
    if not isinstance(raw, str):
        raise ValueError("Phone number must be a string.")
    cleaned = raw.strip().replace(" ", "").replace("-", "")
    if not _E164_RE.fullmatch(cleaned):
        raise ValueError("Phone number must be valid E.164 format (e.g. +919876543210).")
    return cleaned


def compute_age_years(declared_dob: date, on_date: date) -> int:
    """Compute completed years on ``on_date``, treating Feb 29 as Feb 28 in non-leap years."""
    try:
        birthday_this_year = declared_dob.replace(year=on_date.year)
    except ValueError:
        birthday_this_year = date(on_date.year, 2, 28)
    years = on_date.year - declared_dob.year
    if on_date < birthday_this_year:
        years -= 1
    return years


def evaluate_age_declaration(
    declared_dob: date,
    evaluated_at: datetime,
    *,
    minimum_age: int = 18,
) -> AgeEvaluation:
    """Evaluate 18+ eligibility on the authoritative UTC database clock.

    Never relies on client clocks or client-supplied ages.
    """
    if not isinstance(declared_dob, date) or isinstance(declared_dob, datetime):
        return AgeEvaluation(kind=AgeKind.REJECTED, reason=AgeReason.INVALID_DOB, calculated_age=None)
    if evaluated_at.tzinfo is None:
        raise ValueError("evaluated_at must be timezone-aware")

    today = evaluated_at.astimezone(timezone.utc).date()
    if declared_dob > today:
        return AgeEvaluation(kind=AgeKind.REJECTED, reason=AgeReason.FUTURE_DOB, calculated_age=None)
    if declared_dob.year < 1900:
        return AgeEvaluation(kind=AgeKind.REJECTED, reason=AgeReason.INVALID_DOB, calculated_age=None)

    age = compute_age_years(declared_dob, today)
    if age < minimum_age:
        return AgeEvaluation(kind=AgeKind.REJECTED, reason=AgeReason.UNDERAGE, calculated_age=age)
    return AgeEvaluation(kind=AgeKind.ACCEPTED, reason=AgeReason.ACCEPTED, calculated_age=age)


def _encode_length_prefixed(*parts: str) -> bytes:
    """Encode variable-length strings unambiguously using 4-byte big-endian length prefixes."""
    chunks: list[bytes] = []
    for part in parts:
        raw = part.encode("utf-8")
        chunks.append(len(raw).to_bytes(4, "big"))
        chunks.append(raw)
    return b"".join(chunks)


def hmac_digest(pepper: bytes, *parts: str) -> str:
    """Compute keyed HMAC-SHA256 hex digest using standard library HMAC with length-prefixed framing."""
    if len(pepper) < 16:
        raise ValueError("Secret pepper must be at least 16 bytes.")
    payload = _encode_length_prefixed(*parts)
    return hmac.new(pepper, payload, hashlib.sha256).hexdigest()


def hash_phone_e164(phone_e164: str, pepper: bytes) -> str:
    """Hash a normalized E.164 phone number with server pepper."""
    normalized = normalize_phone_e164(phone_e164)
    return hmac_digest(pepper, "phone", normalized)


def hash_otp(
    otp: str,
    nonce: str,
    pepper: bytes,
    *,
    challenge_id: str = "",
    key_version: int = 1,
) -> str:
    """Keyed HMAC-SHA256 digest for a single-use OTP challenge (never stores plaintext)."""
    if challenge_id:
        return hmac_digest(pepper, "otp-v2", f"v{key_version}", challenge_id, nonce, otp)
    return hmac_digest(pepper, "otp", nonce, otp)


def hash_session_secret(secret: str, pepper: bytes) -> str:
    """Keyed HMAC-SHA256 digest for session bearer token secret."""
    return hmac_digest(pepper, "session", secret)


def normalize_recovery_code(raw: str) -> str:
    """Normalize user-entered recovery code (uppercase, remove hyphens/spaces)."""
    return "".join(ch for ch in raw.strip().upper() if ch.isalnum())


def hash_recovery_code(raw_code: str, pepper: bytes) -> str:
    """Keyed HMAC-SHA256 digest for normalized recovery codes."""
    normalized = normalize_recovery_code(raw_code)
    return hmac_digest(pepper, "recovery_code", normalized)


def derive_otp_code(
    *,
    key: bytes,
    key_version: int,
    challenge_id: str,
    nonce: str,
    phone_hash: str,
    purpose: str,
    account_id: str | None,
    otp_length: int,
) -> str:
    """Derive a uniformly distributed numeric OTP without modulo bias or plaintext persistence.

    Uses HMAC-SHA256 over a domain-separated, length-prefixed encoding of challenge identity
    and binding, plus rejection sampling over 64-bit unsigned blocks so every d-digit output in
    [0, 10**otp_length) is exact-uniform.
    """
    if len(key) < 16:
        raise ValueError("OTP derivation key must be at least 16 bytes.")
    if key_version < 1:
        raise ValueError("key_version must be >= 1.")
    if otp_length < 4 or otp_length > 10:
        raise ValueError("otp_length must be between 4 and 10.")

    binding = _encode_length_prefixed(
        "day-otp-derive-v1",
        f"v{key_version}",
        challenge_id,
        nonce,
        phone_hash,
        purpose,
        account_id or "",
    )
    modulus = 10 ** otp_length
    # Largest multiple of modulus <= 2^64 for rejection sampling without modulo bias.
    limit = (18_446_744_073_709_551_616 // modulus) * modulus
    counter = 0
    while True:
        digest = hmac.new(key, binding + counter.to_bytes(4, "big"), hashlib.sha256).digest()
        candidate = int.from_bytes(digest[:8], "big")
        if candidate < limit:
            return f"{candidate % modulus:0{otp_length}d}"
        counter += 1


def generate_otp_code(*, otp_length: int) -> str:
    """Generate a CSPRNG numeric OTP string of configured length."""
    if otp_length < 4 or otp_length > 10:
        raise ValueError("otp_length must be between 4 and 10.")
    return f"{secrets.randbelow(10 ** otp_length):0{otp_length}d}"


def generate_nonce() -> str:
    """Generate a 128-bit URL-safe CSPRNG nonce."""
    return secrets.token_urlsafe(16)


def generate_session_secret() -> str:
    """Generate a 256-bit URL-safe CSPRNG session secret."""
    return secrets.token_urlsafe(32)


def generate_recovery_codes() -> list[str]:
    """Generate 8 human-readable CSPRNG recovery codes (XXXX-XXXX-XXXX, 60-bit each)."""
    codes: list[str] = []
    for _ in range(RECOVERY_CODE_COUNT):
        chars = "".join(secrets.choice(_RECOVERY_ALPHABET) for _ in range(12))
        codes.append(f"{chars[0:4]}-{chars[4:8]}-{chars[8:12]}")
    return codes


def otp_expires_at(created_at: datetime, *, ttl_seconds: int) -> datetime:
    if ttl_seconds <= 0:
        raise ValueError("ttl_seconds must be positive.")
    return created_at + timedelta(seconds=ttl_seconds)


class OtpVerifyReason(Enum):
    EXPIRED = "expired"
    KEY_RETIRED = "key_retired"
    INVALIDATED = "invalidated"
    USED = "used"
    EXHAUSTED = "exhausted"
    WRONG_CODE = "wrong_code"
    PURPOSE_MISMATCH = "purpose_mismatch"
    PHONE_MISMATCH = "phone_mismatch"
    ACCOUNT_MISMATCH = "account_mismatch"
    ACCEPTED = "accepted"


class OtpVerifyKind(Enum):
    REJECTED = "rejected"
    ACCEPTED = "accepted"


@dataclass(frozen=True)
class OtpVerification:
    kind: OtpVerifyKind
    reason: OtpVerifyReason


class StoredOtpChallenge(NamedTuple):
    account_id: str | None
    phone_hash: str
    purpose: str
    otp_hash: str
    expires_at: datetime
    invalidated_at: datetime | None
    used_at: datetime | None
    attempt_count: int
    nonce: str
    challenge_id: str = ""
    key_version: int = 1


def verify_otp(
    challenge: StoredOtpChallenge,
    *,
    candidate_otp: str,
    phone_hash: str,
    purpose: str,
    pepper: bytes,
    evaluated_at: datetime,
    otp_length: int,
    max_attempts: int,
    expected_account_id: str | None = None,
    allowed_key_versions: Collection[int] | None = None,
) -> OtpVerification:
    """Evaluate a candidate OTP purely against stored challenge state."""
    if challenge.phone_hash != phone_hash:
        return OtpVerification(kind=OtpVerifyKind.REJECTED, reason=OtpVerifyReason.PHONE_MISMATCH)
    if challenge.purpose != purpose:
        return OtpVerification(kind=OtpVerifyKind.REJECTED, reason=OtpVerifyReason.PURPOSE_MISMATCH)
    if expected_account_id is not None and challenge.account_id != expected_account_id:
        return OtpVerification(kind=OtpVerifyKind.REJECTED, reason=OtpVerifyReason.ACCOUNT_MISMATCH)
    if challenge.invalidated_at is not None:
        return OtpVerification(kind=OtpVerifyKind.REJECTED, reason=OtpVerifyReason.INVALIDATED)
    if challenge.used_at is not None:
        return OtpVerification(kind=OtpVerifyKind.REJECTED, reason=OtpVerifyReason.USED)
    if (
        allowed_key_versions is not None
        and challenge.key_version not in allowed_key_versions
    ):
        return OtpVerification(kind=OtpVerifyKind.REJECTED, reason=OtpVerifyReason.KEY_RETIRED)
    if evaluated_at.astimezone(timezone.utc) > challenge.expires_at.astimezone(timezone.utc):
        return OtpVerification(kind=OtpVerifyKind.REJECTED, reason=OtpVerifyReason.EXPIRED)
    if challenge.attempt_count >= max_attempts:
        return OtpVerification(kind=OtpVerifyKind.REJECTED, reason=OtpVerifyReason.EXHAUSTED)

    cleaned = candidate_otp.strip()
    if len(cleaned) != otp_length or not cleaned.isdigit():
        return OtpVerification(kind=OtpVerifyKind.REJECTED, reason=OtpVerifyReason.WRONG_CODE)

    expected_hash = hash_otp(
        cleaned,
        challenge.nonce,
        pepper,
        challenge_id=challenge.challenge_id,
        key_version=challenge.key_version,
    )
    if not hmac.compare_digest(expected_hash, challenge.otp_hash):
        return OtpVerification(kind=OtpVerifyKind.REJECTED, reason=OtpVerifyReason.WRONG_CODE)

    return OtpVerification(kind=OtpVerifyKind.ACCEPTED, reason=OtpVerifyReason.ACCEPTED)
