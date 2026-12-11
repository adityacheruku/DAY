"""FastAPI router and standalone app factory for DAY auth, onboarding, and recovery."""

from typing import Annotated

from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Request, Security, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from day_backend.adapters.auth_providers import TrustedProxyConfig, extract_client_ip
from day_backend.application.auth_services import (
    AuthOutcome,
    AuthReason,
    AuthService,
    VerificationStatus,
)
from day_backend.transport.auth import (
    AccessBoundary,
    AuthenticatedActor,
    AuthenticationRequiredError,
    AuthenticationUnavailableError,
    FailClosedAccessBoundary,
    SessionAccessBoundary,
)
from day_backend.transport.auth_schemas import (
    AccountStatusResponse,
    AcknowledgeRecoveryCodesRequest,
    AuthNonceRequest,
    AuthNonceResponse,
    BackupSetupResponse,
    DobCorrectionRequest,
    DobCorrectionResponse,
    GoogleSigninRequest,
    GoogleSigninResponse,
    DobCorrectionStatusPayload,
    LinkGoogleRequest,
    OnboardingPhoneVerifyResponse,
    OnboardingStartRequest,
    OnboardingStartResponse,
    OtpDispatchResponse,
    PhoneOtpRequest,
    PhoneOtpVerifyRequest,
    PhoneReplaceOtpRequest,
    PhoneReplaceRequest,
    PhoneReplaceResponse,
    ProfileCompleteRequest,
    ProfileCompleteResponse,
    RecoveryCodesGenerateResponse,
    RecoveryStartRequest,
    RecoveryStartResponse,
    RevokeSessionRequest,
    SessionItemPayload,
    SessionListResponse,
    SigninVerifyRequest,
    SigninVerifyResponse,
    SimpleStatusResponse,
    VerifyNewDeviceBackupRequest,
)
from day_backend.transport.schemas import ErrorEnvelope


def _auth_error(reason: AuthReason | None) -> HTTPException:
    r = reason or AuthReason.INVALID_INPUT
    status_code = status.HTTP_400_BAD_REQUEST
    message = "Request could not be completed."

    if r in (
        AuthReason.UNDERAGE,
        AuthReason.ADULT_DECLARATION_REQUIRED,
        AuthReason.AGE_RESTRICTED,
        AuthReason.SESSION_SCOPE_INVALID,
        AuthReason.PHONE_NOT_VERIFIED,
        AuthReason.BACKUP_REQUIRED,
        AuthReason.ONBOARDING_INCOMPLETE,
        AuthReason.GOOGLE_SIGNIN_DISABLED,
        AuthReason.PROFILE_INCOMPLETE,
    ):
        status_code = status.HTTP_403_FORBIDDEN
    elif r in (
        AuthReason.ACCOUNT_NOT_FOUND,
        AuthReason.SESSION_NOT_FOUND,
        AuthReason.NO_ACTIVE_RECOVERY_SET,
    ):
        status_code = status.HTTP_404_NOT_FOUND
    elif r in (
        AuthReason.PHONE_ALREADY_REGISTERED,
        AuthReason.PHONE_ALREADY_VERIFIED,
        AuthReason.GOOGLE_SUB_COLLISION,
        AuthReason.BACKUP_ALREADY_ESTABLISHED,
        AuthReason.OTP_USED,
        AuthReason.UPWARD_AGE_CORRECTION_BLOCKED,
        AuthReason.PROFILE_ALREADY_COMPLETE,
    ):
        status_code = status.HTTP_409_CONFLICT
    elif r in (
        AuthReason.RATE_LIMITED,
        AuthReason.OTP_COOLDOWN,
        AuthReason.DOB_CORRECTION_RATE_LIMITED,
    ):
        status_code = status.HTTP_429_TOO_MANY_REQUESTS
    elif r in (
        AuthReason.SMS_UNAVAILABLE,
        AuthReason.SMS_FAILED,
        AuthReason.GOOGLE_UNAVAILABLE,
        AuthReason.PERSISTENCE_UNAVAILABLE,
        AuthReason.AUTH_POLICY_UNCONFIGURED,
    ):
        status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    elif r in (
        AuthReason.SESSION_EXPIRED,
        AuthReason.SESSION_REVOKED,
        AuthReason.RECOVERY_FAILED,
        AuthReason.GOOGLE_VERIFICATION_FAILED,
        AuthReason.RECOVERY_CODE_INVALID,
        AuthReason.NONCE_INVALID,
    ):
        status_code = status.HTTP_401_UNAUTHORIZED

    messages = {
        AuthReason.UNDERAGE: "You must be 18 or older to create a Day account.",
        AuthReason.ADULT_DECLARATION_REQUIRED: "You must confirm that you are 18 or older.",
        AuthReason.AGE_RESTRICTED: "This account is currently restricted from 18+ meetups.",
        AuthReason.INVALID_DOB: "Enter a valid date of birth.",
        AuthReason.FUTURE_DOB: "Date of birth cannot be in the future.",
        AuthReason.INVALID_DISPLAY_NAME: "Display name must be 1 to 100 characters.",
        AuthReason.INVALID_PHONE: "Enter a valid mobile number with country code (E.164).",
        AuthReason.CHANNEL_UNSUPPORTED: "Requested verification delivery channel is unavailable.",
        AuthReason.PHONE_ALREADY_REGISTERED: "This phone number is already linked to an existing account.",
        AuthReason.PHONE_ALREADY_VERIFIED: "A mobile number is already verified for this account.",
        AuthReason.PHONE_NOT_VERIFIED: "Verify your mobile number before establishing a backup method.",
        AuthReason.GOOGLE_SUB_COLLISION: "This Google account is already linked to another Day account.",
        AuthReason.OTP_COOLDOWN: "Please wait before requesting another verification code.",
        AuthReason.RATE_LIMITED: "Too many verification attempts. Please wait and try again later.",
        AuthReason.DOB_CORRECTION_RATE_LIMITED: "Only one date-of-birth correction request may be submitted every 30 days.",
        AuthReason.UPWARD_AGE_CORRECTION_BLOCKED: "Corrections from under-18 to 18+ cannot be approved until an approved verification method exists.",
        AuthReason.SMS_UNAVAILABLE: "OTP delivery provider is not configured in this environment.",
        AuthReason.SMS_FAILED: "Verification code delivery could not be confirmed. If you received a code, enter it below or retry after cooldown.",
        AuthReason.GOOGLE_UNAVAILABLE: "Google Sign-In verification is not configured in this environment.",
        AuthReason.OTP_EXPIRED: "Verification code expired. Request a new code.",
        AuthReason.OTP_USED: "Verification code was already used.",
        AuthReason.OTP_EXHAUSTED: "Too many incorrect codes. Request a new verification code.",
        AuthReason.OTP_WRONG_CODE: "Incorrect verification code.",
        AuthReason.OTP_MISMATCH: "No matching active verification challenge was found.",
        AuthReason.NONCE_INVALID: "Verification challenge expired or already used. Retry.",
        AuthReason.GOOGLE_VERIFICATION_FAILED: "Google Sign-In verification failed.",
        AuthReason.RECOVERY_CODE_INVALID: "Recovery code is invalid or already used.",
        AuthReason.RECOVERY_FAILED: "Could not verify recovery credentials.",
        AuthReason.SESSION_SCOPE_INVALID: "This session cannot perform the requested step.",
        AuthReason.GOOGLE_SIGNIN_DISABLED: "Google sign-in is not available in this environment.",
        AuthReason.PROFILE_ALREADY_COMPLETE: "Your profile is already complete.",
        AuthReason.PROFILE_INCOMPLETE: "Complete your profile before this step.",
        AuthReason.BACKUP_ALREADY_ESTABLISHED: "A backup sign-in method is already configured.",
        AuthReason.PERSISTENCE_UNAVAILABLE: "The service is temporarily unavailable.",
        AuthReason.AUTH_POLICY_UNCONFIGURED: "The service is temporarily unavailable.",
    }
    message = messages.get(r, message)
    return HTTPException(
        status_code=status_code,
        detail=ErrorEnvelope(code=r.value, message=message).model_dump(),
    )


def create_auth_router(
    *,
    auth_service: AuthService | None = None,
    access_boundary: AccessBoundary | None = None,
    trusted_proxy_config: TrustedProxyConfig | None = None,
) -> APIRouter:
    """Create the `/auth/v1/*` router over AuthService (fail-closed if unconfigured)."""
    router = APIRouter(prefix="/auth/v1", tags=["auth-onboarding"])
    boundary: AccessBoundary = (
        access_boundary
        if access_boundary is not None
        else (
            SessionAccessBoundary(auth_service)
            if auth_service is not None
            else FailClosedAccessBoundary()
        )
    )
    bearer_scheme = HTTPBearer(
        auto_error=False,
        scheme_name="BearerAuth",
        description="Opaque session Bearer token.",
    )

    def _require_auth_service() -> AuthService:
        if auth_service is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=ErrorEnvelope(
                    code="authentication_unavailable",
                    message="Authentication service is not configured for this environment.",
                ).model_dump(),
            )
        return auth_service

    def _authenticate(
        _credentials: Annotated[HTTPAuthorizationCredentials | None, Security(bearer_scheme)] = None,
        authorization: Annotated[str | None, Header(alias="Authorization", include_in_schema=False)] = None,
    ) -> AuthenticatedActor:
        try:
            return boundary.authenticate(authorization)
        except AuthenticationUnavailableError as exc:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail=ErrorEnvelope(code="authentication_unavailable", message=str(exc)).model_dump(),
            ) from None
        except AuthenticationRequiredError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=ErrorEnvelope(code="authentication_required", message=str(exc)).model_dump(),
            ) from None

    def _optional_authenticate(
        _credentials: Annotated[HTTPAuthorizationCredentials | None, Security(bearer_scheme)] = None,
        authorization: Annotated[str | None, Header(alias="Authorization", include_in_schema=False)] = None,
    ) -> AuthenticatedActor | None:
        if not authorization:
            return None
        return _authenticate(_credentials, authorization)

    @router.post(
        "/onboarding/start",
        status_code=status.HTTP_201_CREATED,
        response_model=OnboardingStartResponse,
        responses={400: {"model": ErrorEnvelope}, 403: {"model": ErrorEnvelope}, 503: {"model": ErrorEnvelope}},
    )
    def start_onboarding(
        payload: OnboardingStartRequest,
        svc: Annotated[AuthService, Depends(_require_auth_service)],
    ) -> OnboardingStartResponse:
        res = svc.start_onboarding(
            display_name=payload.display_name,
            declared_dob=payload.declared_dob,
            adult_declaration_accepted=payload.adult_declaration_accepted,
            device_fingerprint=payload.device_fingerprint,
        )
        if res.outcome is not AuthOutcome.APPLIED:
            raise _auth_error(res.reason)
        assert res.account_id and res.session_token and res.session_id and res.calculated_age is not None
        return OnboardingStartResponse(
            account_id=res.account_id,
            session_token=res.session_token,
            session_id=res.session_id,
            calculated_age=res.calculated_age,
            next_step="phone_verification",
        )

    def _client_ip(
        request: Request,
        x_forwarded_for: Annotated[str | None, Header(alias="X-Forwarded-For", include_in_schema=False)] = None,
    ) -> str | None:
        peer = request.client.host if request.client is not None else None
        return extract_client_ip(peer, x_forwarded_for, trusted_proxy_config)

    @router.post(
        "/onboarding/phone/request-otp",
        response_model=OtpDispatchResponse,
        responses={400: {"model": ErrorEnvelope}, 401: {"model": ErrorEnvelope}, 403: {"model": ErrorEnvelope}, 409: {"model": ErrorEnvelope}, 429: {"model": ErrorEnvelope}, 503: {"model": ErrorEnvelope}},
    )
    def request_onboarding_phone_otp(
        payload: PhoneOtpRequest,
        actor: Annotated[AuthenticatedActor, Depends(_authenticate)],
        svc: Annotated[AuthService, Depends(_require_auth_service)],
        client_ip: Annotated[str | None, Depends(_client_ip)],
    ) -> OtpDispatchResponse:
        res = svc.request_onboarding_phone_otp(
            account_id=actor.actor_id,
            session_scope=actor.session_scope,
            phone_e164=payload.phone_e164,
            channel=payload.channel,
            device_fingerprint=payload.device_fingerprint,
            client_ip=client_ip,
        )
        if res.outcome is not AuthOutcome.APPLIED:
            raise _auth_error(res.reason)
        assert res.challenge_id
        return OtpDispatchResponse(
            challenge_id=res.challenge_id,
            expires_in_seconds=res.expires_in_seconds,
            otp_length=res.otp_length,
            channel=(res.channel or "whatsapp"),  # type: ignore[arg-type]
        )

    @router.post(
        "/onboarding/phone/verify-otp",
        response_model=OnboardingPhoneVerifyResponse,
        responses={400: {"model": ErrorEnvelope}, 401: {"model": ErrorEnvelope}, 403: {"model": ErrorEnvelope}, 409: {"model": ErrorEnvelope}, 429: {"model": ErrorEnvelope}, 503: {"model": ErrorEnvelope}},
    )
    def verify_onboarding_phone_otp(
        payload: PhoneOtpVerifyRequest,
        actor: Annotated[AuthenticatedActor, Depends(_authenticate)],
        svc: Annotated[AuthService, Depends(_require_auth_service)],
    ) -> OnboardingPhoneVerifyResponse:
        res = svc.verify_onboarding_phone_otp(
            account_id=actor.actor_id,
            session_scope=actor.session_scope,
            phone_e164=payload.phone_e164,
            otp_code=payload.otp_code,
        )
        if res.outcome is not AuthOutcome.APPLIED:
            raise _auth_error(res.reason)
        return OnboardingPhoneVerifyResponse(
            phone_verified=res.phone_verified,
            next_step="backup_setup",
        )

    @router.post(
        "/signin/google/nonce",
        response_model=AuthNonceResponse,
        responses={403: {"model": ErrorEnvelope}, 429: {"model": ErrorEnvelope}, 503: {"model": ErrorEnvelope}},
    )
    def issue_google_signin_nonce(
        svc: Annotated[AuthService, Depends(_require_auth_service)],
        client_ip: Annotated[str | None, Depends(_client_ip)],
    ) -> AuthNonceResponse:
        res = svc.issue_auth_nonce(purpose="google_signin", client_ip=client_ip)
        if res.outcome is not AuthOutcome.APPLIED:
            raise _auth_error(res.reason)
        assert res.nonce
        return AuthNonceResponse(nonce=res.nonce, expires_in_seconds=res.expires_in_seconds)

    @router.post(
        "/signin/google",
        response_model=GoogleSigninResponse,
        responses={401: {"model": ErrorEnvelope}, 403: {"model": ErrorEnvelope}, 409: {"model": ErrorEnvelope}, 503: {"model": ErrorEnvelope}},
    )
    def signin_with_google(
        payload: GoogleSigninRequest,
        svc: Annotated[AuthService, Depends(_require_auth_service)],
    ) -> GoogleSigninResponse:
        res = svc.signin_with_google(
            id_token=payload.id_token,
            nonce=payload.nonce,
            device_fingerprint=payload.device_fingerprint,
        )
        if res.outcome is not AuthOutcome.APPLIED:
            raise _auth_error(res.reason)
        assert res.account_id and res.session_token and res.session_id
        return GoogleSigninResponse(
            account_id=res.account_id,
            session_token=res.session_token,
            session_id=res.session_id,
            new_account=res.new_account,
            next_step="meetups" if res.profile_complete else "profile",
        )

    @router.post(
        "/profile/complete",
        response_model=ProfileCompleteResponse,
        responses={400: {"model": ErrorEnvelope}, 401: {"model": ErrorEnvelope}, 403: {"model": ErrorEnvelope}, 409: {"model": ErrorEnvelope}, 503: {"model": ErrorEnvelope}},
    )
    def complete_profile(
        payload: ProfileCompleteRequest,
        actor: Annotated[AuthenticatedActor, Depends(_authenticate)],
        svc: Annotated[AuthService, Depends(_require_auth_service)],
    ) -> ProfileCompleteResponse:
        res = svc.complete_profile(
            account_id=actor.actor_id,
            session_scope=actor.session_scope,
            display_name=payload.display_name,
            declared_dob=payload.declared_dob,
            adult_declaration_accepted=payload.adult_declaration_accepted,
        )
        if res.outcome is not AuthOutcome.APPLIED:
            raise _auth_error(res.reason)
        assert res.calculated_age is not None
        return ProfileCompleteResponse(calculated_age=res.calculated_age)

    @router.post(
        "/auth/nonce",
        response_model=AuthNonceResponse,
        responses={400: {"model": ErrorEnvelope}, 401: {"model": ErrorEnvelope}, 403: {"model": ErrorEnvelope}, 429: {"model": ErrorEnvelope}, 503: {"model": ErrorEnvelope}},
    )
    def issue_auth_nonce(
        payload: AuthNonceRequest,
        actor: Annotated[AuthenticatedActor | None, Depends(_optional_authenticate)],
        svc: Annotated[AuthService, Depends(_require_auth_service)],
        client_ip: Annotated[str | None, Depends(_client_ip)],
    ) -> AuthNonceResponse:
        if payload.purpose in ("link_google", "new_device_backup") and actor is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=ErrorEnvelope(
                    code="authentication_required",
                    message="Bearer authentication is required for this nonce purpose.",
                ).model_dump(),
            )
        account_id = actor.actor_id if (actor is not None and payload.purpose != "recovery_start") else None
        res = svc.issue_auth_nonce(purpose=payload.purpose, account_id=account_id, client_ip=client_ip)
        if res.outcome is not AuthOutcome.APPLIED:
            raise _auth_error(res.reason)
        assert res.nonce
        return AuthNonceResponse(nonce=res.nonce, expires_in_seconds=res.expires_in_seconds)

    @router.post(
        "/onboarding/backup/link-google",
        response_model=BackupSetupResponse,
        responses={400: {"model": ErrorEnvelope}, 401: {"model": ErrorEnvelope}, 403: {"model": ErrorEnvelope}, 409: {"model": ErrorEnvelope}, 503: {"model": ErrorEnvelope}},
    )
    def link_google_backup(
        payload: LinkGoogleRequest,
        actor: Annotated[AuthenticatedActor, Depends(_authenticate)],
        svc: Annotated[AuthService, Depends(_require_auth_service)],
    ) -> BackupSetupResponse:
        assert actor.session_id is not None
        res = svc.link_google_backup(
            account_id=actor.actor_id,
            session_id=actor.session_id,
            session_scope=actor.session_scope,
            id_token=payload.id_token,
            nonce=payload.nonce,
        )
        if res.outcome is not AuthOutcome.APPLIED:
            raise _auth_error(res.reason)
        return BackupSetupResponse(method="google", onboarding_complete=res.onboarding_complete)

    @router.post(
        "/onboarding/backup/recovery-codes/generate",
        response_model=RecoveryCodesGenerateResponse,
        responses={401: {"model": ErrorEnvelope}, 403: {"model": ErrorEnvelope}, 409: {"model": ErrorEnvelope}, 503: {"model": ErrorEnvelope}},
    )
    def generate_recovery_codes(
        actor: Annotated[AuthenticatedActor, Depends(_authenticate)],
        svc: Annotated[AuthService, Depends(_require_auth_service)],
    ) -> RecoveryCodesGenerateResponse:
        res = svc.generate_recovery_codes(
            account_id=actor.actor_id,
            session_scope=actor.session_scope,
        )
        if res.outcome is not AuthOutcome.APPLIED:
            raise _auth_error(res.reason)
        assert res.set_id and res.recovery_codes is not None
        return RecoveryCodesGenerateResponse(
            set_id=res.set_id,
            recovery_codes=res.recovery_codes,
            acknowledged=False,
        )

    @router.post(
        "/onboarding/backup/recovery-codes/acknowledge",
        response_model=BackupSetupResponse,
        responses={400: {"model": ErrorEnvelope}, 401: {"model": ErrorEnvelope}, 403: {"model": ErrorEnvelope}, 404: {"model": ErrorEnvelope}, 503: {"model": ErrorEnvelope}},
    )
    def acknowledge_recovery_codes(
        payload: AcknowledgeRecoveryCodesRequest,
        actor: Annotated[AuthenticatedActor, Depends(_authenticate)],
        svc: Annotated[AuthService, Depends(_require_auth_service)],
    ) -> BackupSetupResponse:
        assert actor.session_id is not None
        res = svc.acknowledge_recovery_codes(
            account_id=actor.actor_id,
            session_id=actor.session_id,
            session_scope=actor.session_scope,
            set_id=payload.set_id,
        )
        if res.outcome is not AuthOutcome.APPLIED:
            raise _auth_error(res.reason)
        return BackupSetupResponse(method="recovery_codes", onboarding_complete=res.onboarding_complete)

    @router.post(
        "/signin/request-otp",
        response_model=OtpDispatchResponse,
        responses={400: {"model": ErrorEnvelope}, 429: {"model": ErrorEnvelope}, 503: {"model": ErrorEnvelope}},
    )
    def request_signin_otp(
        payload: PhoneOtpRequest,
        svc: Annotated[AuthService, Depends(_require_auth_service)],
        client_ip: Annotated[str | None, Depends(_client_ip)],
    ) -> OtpDispatchResponse:
        res = svc.request_signin_otp(
            phone_e164=payload.phone_e164,
            channel=payload.channel,
            device_fingerprint=payload.device_fingerprint,
            client_ip=client_ip,
        )
        if res.outcome is not AuthOutcome.APPLIED:
            raise _auth_error(res.reason)
        assert res.challenge_id
        return OtpDispatchResponse(
            challenge_id=res.challenge_id,
            expires_in_seconds=res.expires_in_seconds,
            otp_length=res.otp_length,
            channel=(res.channel or "whatsapp"),  # type: ignore[arg-type]
        )

    @router.post(
        "/signin/verify-otp",
        response_model=SigninVerifyResponse,
        responses={400: {"model": ErrorEnvelope}, 404: {"model": ErrorEnvelope}, 409: {"model": ErrorEnvelope}, 429: {"model": ErrorEnvelope}, 503: {"model": ErrorEnvelope}},
    )
    def verify_signin_otp(
        payload: SigninVerifyRequest,
        svc: Annotated[AuthService, Depends(_require_auth_service)],
    ) -> SigninVerifyResponse:
        res = svc.verify_signin_otp(
            phone_e164=payload.phone_e164,
            otp_code=payload.otp_code,
            device_fingerprint=payload.device_fingerprint,
        )
        if res.outcome is not AuthOutcome.APPLIED:
            raise _auth_error(res.reason)
        assert res.account_id and res.session_token and res.session_id and res.next_step
        return SigninVerifyResponse(
            account_id=res.account_id,
            session_token=res.session_token,
            session_id=res.session_id,
            backup_verification_required=res.backup_verification_required,
            backup_method=res.backup_method,  # type: ignore[arg-type]
            next_step=res.next_step,  # type: ignore[arg-type]
        )

    @router.post(
        "/signin/new-device/verify-backup",
        response_model=SimpleStatusResponse,
        responses={400: {"model": ErrorEnvelope}, 401: {"model": ErrorEnvelope}, 403: {"model": ErrorEnvelope}, 503: {"model": ErrorEnvelope}},
    )
    def verify_new_device_backup(
        payload: VerifyNewDeviceBackupRequest,
        actor: Annotated[AuthenticatedActor, Depends(_authenticate)],
        svc: Annotated[AuthService, Depends(_require_auth_service)],
    ) -> SimpleStatusResponse:
        assert actor.session_id is not None
        res = svc.verify_new_device_backup(
            session_id=actor.session_id,
            account_id=actor.actor_id,
            session_scope=actor.session_scope,
            google_id_token=payload.google_id_token,
            nonce=payload.nonce,
            recovery_code=payload.recovery_code,
        )
        if res.outcome is not AuthOutcome.APPLIED:
            raise _auth_error(res.reason)
        return SimpleStatusResponse(status="verified")

    @router.get(
        "/account/status",
        response_model=AccountStatusResponse,
        responses={401: {"model": ErrorEnvelope}, 503: {"model": ErrorEnvelope}},
    )
    def get_account_status(
        svc: Annotated[AuthService, Depends(_require_auth_service)],
        authorization: Annotated[str | None, Header(alias="Authorization", include_in_schema=False)] = None,
        _credentials: Annotated[HTTPAuthorizationCredentials | None, Security(bearer_scheme)] = None,
    ) -> AccountStatusResponse:
        from day_backend.transport.auth import parse_bearer_token

        try:
            token = parse_bearer_token(authorization)
        except AuthenticationRequiredError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=ErrorEnvelope(code="authentication_required", message=str(exc)).model_dump(),
            ) from None
        res = svc.verify_session_token(token)
        if res.outcome is AuthOutcome.CONTENTION:
            raise _auth_error(res.reason)
        if res.outcome is not AuthOutcome.APPLIED or res.actor is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail=ErrorEnvelope(
                    code="authentication_required",
                    message="Session token is missing, invalid, expired, or revoked.",
                ).model_dump(),
            )
        actor = res.actor
        eligible = (
            (actor.mobile_verified or not actor.phone_verification_required)
            and actor.adult_declaration_accepted
            and actor.backup_established
            and actor.backup_verified
            and actor.session_scope == "full"
            and actor.verification_status is VerificationStatus.ELIGIBLE
            and actor.declared_age is not None
            and actor.declared_age >= 18
        )
        dob_summary = (
            DobCorrectionStatusPayload(
                request_id=actor.latest_dob_correction.request_id,
                status=actor.latest_dob_correction.status,  # type: ignore[arg-type]
                created_at=actor.latest_dob_correction.created_at,
                reviewed_at=actor.latest_dob_correction.reviewed_at,
                outcome_message=actor.latest_dob_correction.outcome_message,
            )
            if actor.latest_dob_correction is not None
            else None
        )
        return AccountStatusResponse(
            account_id=actor.actor_id,
            session_id=actor.session_id,
            display_name=actor.display_name,
            declared_age=actor.declared_age,
            mobile_verified=actor.mobile_verified,
            backup_established=actor.backup_established,
            backup_method=res.backup_method,  # type: ignore[arg-type]
            backup_verified=actor.backup_verified,
            session_scope=actor.session_scope,
            verification_state=actor.verification_status.value,
            access_eligible=eligible,
            latest_dob_correction=dob_summary,
        )

    @router.post(
        "/account/logout",
        response_model=SimpleStatusResponse,
        responses={401: {"model": ErrorEnvelope}, 404: {"model": ErrorEnvelope}, 503: {"model": ErrorEnvelope}},
    )
    def logout(
        actor: Annotated[AuthenticatedActor, Depends(_authenticate)],
        svc: Annotated[AuthService, Depends(_require_auth_service)],
    ) -> SimpleStatusResponse:
        assert actor.session_id is not None
        res = svc.logout(session_id=actor.session_id, account_id=actor.actor_id)
        if res.outcome is not AuthOutcome.APPLIED:
            raise _auth_error(res.reason)
        return SimpleStatusResponse(status="logged_out")

    @router.post(
        "/account/revoke-session",
        response_model=SimpleStatusResponse,
        responses={400: {"model": ErrorEnvelope}, 401: {"model": ErrorEnvelope}, 403: {"model": ErrorEnvelope}, 404: {"model": ErrorEnvelope}, 503: {"model": ErrorEnvelope}},
    )
    def revoke_session(
        payload: RevokeSessionRequest,
        actor: Annotated[AuthenticatedActor, Depends(_authenticate)],
        svc: Annotated[AuthService, Depends(_require_auth_service)],
    ) -> SimpleStatusResponse:
        assert actor.session_id is not None
        res = svc.revoke_session(
            actor_account_id=actor.actor_id,
            current_session_id=actor.session_id,
            session_scope=actor.session_scope,
            target_session_id=payload.session_id,
            revoke_all_other=payload.revoke_all_other,
        )
        if res.outcome is not AuthOutcome.APPLIED:
            raise _auth_error(res.reason)
        return SimpleStatusResponse(status="revoked")

    @router.get(
        "/account/sessions",
        response_model=SessionListResponse,
        responses={401: {"model": ErrorEnvelope}, 403: {"model": ErrorEnvelope}, 503: {"model": ErrorEnvelope}},
    )
    def list_sessions(
        actor: Annotated[AuthenticatedActor, Depends(_authenticate)],
        svc: Annotated[AuthService, Depends(_require_auth_service)],
    ) -> SessionListResponse:
        if actor.session_scope not in ("full", "recovery_restricted"):
            raise _auth_error(AuthReason.SESSION_SCOPE_INVALID)
        assert actor.session_id is not None
        res = svc.list_sessions(account_id=actor.actor_id, current_session_id=actor.session_id)
        if res.outcome is not AuthOutcome.APPLIED:
            raise _auth_error(res.reason)
        return SessionListResponse(
            sessions=[
                SessionItemPayload(
                    session_id=s.session_id,
                    session_scope=s.session_scope,
                    backup_verified=s.backup_verified,
                    created_at=s.created_at,
                    expires_at=s.expires_at,
                    is_current=s.is_current,
                )
                for s in res.sessions
            ]
        )

    @router.post(
        "/account/dob-correction-request",
        status_code=status.HTTP_201_CREATED,
        response_model=DobCorrectionResponse,
        responses={400: {"model": ErrorEnvelope}, 401: {"model": ErrorEnvelope}, 403: {"model": ErrorEnvelope}, 429: {"model": ErrorEnvelope}, 503: {"model": ErrorEnvelope}},
    )
    def submit_dob_correction_request(
        payload: DobCorrectionRequest,
        actor: Annotated[AuthenticatedActor, Depends(_authenticate)],
        svc: Annotated[AuthService, Depends(_require_auth_service)],
    ) -> DobCorrectionResponse:
        res = svc.submit_dob_correction_request(
            account_id=actor.actor_id,
            session_scope=actor.session_scope,
            requested_dob=payload.requested_dob,
            reason=payload.reason,
        )
        if res.outcome is not AuthOutcome.APPLIED:
            raise _auth_error(res.reason)
        assert res.request_id and res.status
        return DobCorrectionResponse(
            request_id=res.request_id,
            status=res.status,  # type: ignore[arg-type]
        )

    @router.post(
        "/account/delete",
        response_model=SimpleStatusResponse,
        responses={401: {"model": ErrorEnvelope}, 403: {"model": ErrorEnvelope}, 404: {"model": ErrorEnvelope}, 503: {"model": ErrorEnvelope}},
    )
    def delete_account(
        actor: Annotated[AuthenticatedActor, Depends(_authenticate)],
        svc: Annotated[AuthService, Depends(_require_auth_service)],
    ) -> SimpleStatusResponse:
        res = svc.delete_account(account_id=actor.actor_id, session_scope=actor.session_scope)
        if res.outcome is not AuthOutcome.APPLIED:
            raise _auth_error(res.reason)
        return SimpleStatusResponse(status="deleted")

    @router.post(
        "/recovery/start",
        response_model=RecoveryStartResponse,
        responses={400: {"model": ErrorEnvelope}, 401: {"model": ErrorEnvelope}, 503: {"model": ErrorEnvelope}},
    )
    def start_recovery(
        payload: RecoveryStartRequest,
        svc: Annotated[AuthService, Depends(_require_auth_service)],
    ) -> RecoveryStartResponse:
        res = svc.start_recovery(
            method=payload.method,
            google_id_token=payload.google_id_token,
            nonce=payload.nonce,
            phone_e164=payload.phone_e164,
            recovery_code=payload.recovery_code,
            device_fingerprint=payload.device_fingerprint,
        )
        if res.outcome is not AuthOutcome.APPLIED:
            raise _auth_error(res.reason)
        assert res.session_token and res.session_id
        return RecoveryStartResponse(
            session_token=res.session_token,
            session_id=res.session_id,
            session_scope="recovery_restricted",
            next_step="phone_replace",
        )

    @router.post(
        "/recovery/phone-replace/request-otp",
        response_model=OtpDispatchResponse,
        responses={400: {"model": ErrorEnvelope}, 401: {"model": ErrorEnvelope}, 403: {"model": ErrorEnvelope}, 429: {"model": ErrorEnvelope}, 503: {"model": ErrorEnvelope}},
    )
    def request_phone_replace_otp(
        payload: PhoneReplaceOtpRequest,
        actor: Annotated[AuthenticatedActor, Depends(_authenticate)],
        svc: Annotated[AuthService, Depends(_require_auth_service)],
        client_ip: Annotated[str | None, Depends(_client_ip)],
    ) -> OtpDispatchResponse:
        res = svc.request_phone_replace_otp(
            account_id=actor.actor_id,
            session_scope=actor.session_scope,
            new_phone_e164=payload.new_phone_e164,
            channel=payload.channel,
            device_fingerprint=payload.device_fingerprint,
            client_ip=client_ip,
        )
        if res.outcome is not AuthOutcome.APPLIED:
            raise _auth_error(res.reason)
        assert res.challenge_id
        return OtpDispatchResponse(
            challenge_id=res.challenge_id,
            expires_in_seconds=res.expires_in_seconds,
            otp_length=res.otp_length,
            channel=(res.channel or "whatsapp"),  # type: ignore[arg-type]
        )

    @router.post(
        "/recovery/phone-replace",
        response_model=PhoneReplaceResponse,
        responses={400: {"model": ErrorEnvelope}, 401: {"model": ErrorEnvelope}, 403: {"model": ErrorEnvelope}, 409: {"model": ErrorEnvelope}, 429: {"model": ErrorEnvelope}, 503: {"model": ErrorEnvelope}},
    )
    def complete_phone_replace(
        payload: PhoneReplaceRequest,
        actor: Annotated[AuthenticatedActor, Depends(_authenticate)],
        svc: Annotated[AuthService, Depends(_require_auth_service)],
    ) -> PhoneReplaceResponse:
        assert actor.session_id is not None
        res = svc.complete_phone_replace(
            account_id=actor.actor_id,
            session_id=actor.session_id,
            session_scope=actor.session_scope,
            new_phone_e164=payload.new_phone_e164,
            otp_code=payload.otp_code,
        )
        if res.outcome is not AuthOutcome.APPLIED:
            raise _auth_error(res.reason)
        assert res.session_token and res.session_id
        return PhoneReplaceResponse(
            status="replaced",
            session_token=res.session_token,
            session_id=res.session_id,
        )

    return router


def create_auth_app(
    *,
    auth_service: AuthService | None = None,
    access_boundary: AccessBoundary | None = None,
    trusted_proxy_config: TrustedProxyConfig | None = None,
) -> FastAPI:
    """Create the standalone FastAPI application matching docs/api/auth-onboarding-openapi.yaml."""
    app = FastAPI(
        title="Day Auth & Onboarding API",
        version="0.1.0",
        description=(
            "Account onboarding, mobile OTP verification, backup sign-in methods, "
            "and restricted lost-phone recovery for Day."
        ),
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    @app.exception_handler(HTTPException)
    async def _http_exception_handler(_request, exc: HTTPException) -> JSONResponse:
        if isinstance(exc.detail, dict) and "code" in exc.detail:
            return JSONResponse(status_code=exc.status_code, content=exc.detail)
        return JSONResponse(
            status_code=exc.status_code,
            content=ErrorEnvelope(
                code="request_error",
                message=str(exc.detail or "Request failed."),
            ).model_dump(),
        )

    @app.exception_handler(RequestValidationError)
    async def _validation_exception_handler(_request, _exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            content=ErrorEnvelope(
                code="validation_error",
                message="Submitted payload failed validation.",
            ).model_dump(),
        )

    app.include_router(
        create_auth_router(
            auth_service=auth_service,
            access_boundary=access_boundary,
            trusted_proxy_config=trusted_proxy_config,
        )
    )

    default_openapi = app.openapi

    def _auth_openapi() -> dict[str, object]:
        if app.openapi_schema is not None:
            return app.openapi_schema
        schema = default_openapi()
        schemas = schema.get("components", {}).get("schemas", {})
        for ops in schema.get("paths", {}).values():
            if not isinstance(ops, dict):
                continue
            for op in ops.values():
                if not isinstance(op, dict):
                    continue
                resps = op.get("responses", {})
                if isinstance(resps, dict) and "422" in resps:
                    resps["422"] = {
                        "description": "Validation Error",
                        "content": {
                            "application/json": {
                                "schema": {"$ref": "#/components/schemas/ErrorEnvelope"}
                            }
                        },
                    }
        if isinstance(schemas, dict):
            schemas.pop("HTTPValidationError", None)
            schemas.pop("ValidationError", None)
        app.openapi_schema = schema
        return schema

    app.openapi = _auth_openapi  # type: ignore[method-assign]
    return app
