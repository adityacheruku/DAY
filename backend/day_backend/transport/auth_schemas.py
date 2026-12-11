"""Pydantic transport schemas for DAY authentication, onboarding, and recovery."""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictStr


class OnboardingStartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: StrictStr = Field(min_length=1, max_length=100)
    declared_dob: date
    adult_declaration_accepted: StrictBool
    device_fingerprint: StrictStr | None = Field(default=None, max_length=256)


class OnboardingStartResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    account_id: str
    session_token: str
    session_id: str
    calculated_age: int
    next_step: Literal["phone_verification"]


class PhoneOtpRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    phone_e164: StrictStr = Field(min_length=6, max_length=20)
    channel: Literal["whatsapp", "sms"] | None = None
    device_fingerprint: StrictStr | None = Field(default=None, max_length=256)


class OtpDispatchResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    challenge_id: str
    expires_in_seconds: int
    otp_length: int
    channel: Literal["whatsapp", "sms"] = "whatsapp"


class PhoneOtpVerifyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    phone_e164: StrictStr = Field(min_length=6, max_length=20)
    otp_code: StrictStr = Field(min_length=4, max_length=12)


class OnboardingPhoneVerifyResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    phone_verified: bool
    next_step: Literal["backup_setup"]


class AuthNonceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    purpose: Literal["link_google", "new_device_backup", "recovery_start"]


class AuthNonceResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nonce: str
    expires_in_seconds: int


class LinkGoogleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id_token: StrictStr = Field(min_length=1, max_length=8192)
    nonce: StrictStr = Field(min_length=1, max_length=256)


class GoogleSigninRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id_token: StrictStr = Field(min_length=1, max_length=8192)
    nonce: StrictStr = Field(min_length=1, max_length=256)
    device_fingerprint: StrictStr | None = Field(default=None, max_length=256)


class GoogleSigninResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    account_id: str
    session_token: str
    session_id: str
    new_account: bool
    next_step: Literal["profile", "meetups"]


class ProfileCompleteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: StrictStr = Field(min_length=1, max_length=100)
    declared_dob: date
    adult_declaration_accepted: StrictBool


class ProfileCompleteResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    calculated_age: int


class BackupSetupResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    method: Literal["google", "recovery_codes"]
    onboarding_complete: bool


class RecoveryCodesGenerateResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    set_id: str
    recovery_codes: list[str]
    acknowledged: bool


class AcknowledgeRecoveryCodesRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    set_id: StrictStr = Field(min_length=1, max_length=128)


class SigninVerifyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    phone_e164: StrictStr = Field(min_length=6, max_length=20)
    otp_code: StrictStr = Field(min_length=4, max_length=12)
    device_fingerprint: StrictStr | None = Field(default=None, max_length=256)


class SigninVerifyResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    account_id: str
    session_token: str
    session_id: str
    backup_verification_required: bool
    backup_method: Literal["google", "recovery_codes"] | None = None
    next_step: Literal["backup_setup", "verify_backup"]


class VerifyNewDeviceBackupRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    google_id_token: StrictStr | None = Field(default=None, max_length=8192)
    nonce: StrictStr | None = Field(default=None, max_length=256)
    recovery_code: StrictStr | None = Field(default=None, max_length=64)


class SimpleStatusResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: str


class DobCorrectionStatusPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: str
    status: Literal["pending", "approved", "rejected"]
    created_at: datetime
    reviewed_at: datetime | None = None
    outcome_message: str


class AccountStatusResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    account_id: str
    session_id: str | None
    display_name: str | None
    declared_age: int | None
    mobile_verified: bool
    backup_established: bool
    backup_method: Literal["google", "recovery_codes"] | None = None
    backup_verified: bool
    session_scope: str
    verification_state: str
    access_eligible: bool
    latest_dob_correction: DobCorrectionStatusPayload | None = None


class RevokeSessionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: StrictStr | None = Field(default=None, max_length=128)
    revoke_all_other: StrictBool = False


class SessionItemPayload(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: str
    session_scope: str
    backup_verified: bool
    created_at: datetime
    expires_at: datetime
    is_current: bool


class SessionListResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    sessions: list[SessionItemPayload]


class DobCorrectionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    requested_dob: date
    reason: StrictStr = Field(min_length=1, max_length=2000)


class DobCorrectionResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    request_id: str
    status: Literal["pending", "approved", "rejected"]


class RecoveryStartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    method: Literal["google", "recovery_codes"]
    google_id_token: StrictStr | None = Field(default=None, max_length=8192)
    nonce: StrictStr | None = Field(default=None, max_length=256)
    phone_e164: StrictStr | None = Field(default=None, max_length=20)
    recovery_code: StrictStr | None = Field(default=None, max_length=64)
    device_fingerprint: StrictStr | None = Field(default=None, max_length=256)


class RecoveryStartResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_token: str
    session_id: str
    session_scope: Literal["recovery_restricted"]
    next_step: Literal["phone_replace"]


class PhoneReplaceOtpRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    new_phone_e164: StrictStr = Field(min_length=6, max_length=20)
    channel: Literal["whatsapp", "sms"] | None = None
    device_fingerprint: StrictStr | None = Field(default=None, max_length=256)


class PhoneReplaceRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    new_phone_e164: StrictStr = Field(min_length=6, max_length=20)
    otp_code: StrictStr = Field(min_length=4, max_length=12)


class PhoneReplaceResponse(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: Literal["replaced"]
    session_token: str
    session_id: str
