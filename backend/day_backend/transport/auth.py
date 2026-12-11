"""Explicit fail-closed access boundary for DAY connected slice and auth onboarding.

Initial access uses verified mobile plus a self-declared 18+ attestation
(not verified adulthood) and an established backup factor (Google or
acknowledged recovery codes). Restricted recovery sessions never grant meetup
access. Production defaults fail closed; test and dev verifiers belong strictly
in test/dev wiring.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Protocol


class VerificationState(Enum):
    ELIGIBLE = "eligible"
    PHONE_UNVERIFIED = "phone_unverified"
    AGE_DECLARATION_REQUIRED = "age_declaration_required"
    AGE_RESTRICTED = "age_restricted"
    PROFILE_INCOMPLETE = "profile_incomplete"
    UNCERTAIN_PENDING_APPEAL = "uncertain_pending_appeal"
    BACKUP_REQUIRED = "backup_required"
    NEW_DEVICE_BACKUP_REQUIRED = "new_device_backup_required"
    RECOVERY_RESTRICTED = "recovery_restricted"


@dataclass(frozen=True)
class AuthenticatedActor:
    actor_id: str
    display_name: str | None
    declared_age: int | None
    mobile_verified: bool
    adult_declaration_accepted: bool
    verification_state: VerificationState
    session_id: str | None = None
    session_scope: str = "full"
    backup_established: bool = True
    backup_verified: bool = True
    account_backed: bool = False
    # False only while phone verification is switched off for the invited pilot (D-046).
    phone_verification_required: bool = True


class AccessBoundaryError(RuntimeError):
    """Sanitized access-boundary failure safe for HTTP transport mapping."""


class AuthenticationUnavailableError(AccessBoundaryError):
    """Raised when live authentication verification is unconfigured (503)."""


class AuthenticationRequiredError(AccessBoundaryError):
    """Raised when Bearer credentials are missing, invalid, expired, or revoked (401)."""


class AccessEligibilityError(AccessBoundaryError):
    """Raised when an authenticated actor has incomplete, restricted, or uncertain eligibility (403)."""

    def __init__(
        self,
        *,
        code: str,
        message: str,
        retry_supported: bool = False,
        appeal_supported: bool = False,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.retry_supported = retry_supported
        self.appeal_supported = appeal_supported


class AccessBoundary(Protocol):
    """Boundary authenticating Bearer tokens into trusted internal actor claims."""

    def authenticate(self, authorization_header: str | None) -> AuthenticatedActor:
        """Validate Bearer credentials and return actor claims, or fail closed."""


class FailClosedAccessBoundary:
    """Default boundary when no verified authenticator is wired; always fails closed."""

    def authenticate(self, authorization_header: str | None) -> AuthenticatedActor:
        raise AuthenticationUnavailableError(
            "Authentication service is not configured for this environment."
        )


class SessionAccessBoundary:
    """AccessBoundary adapter validating persistent bearer sessions via AuthService."""

    def __init__(self, auth_service) -> None:
        self._auth = auth_service

    def authenticate(self, authorization_header: str | None) -> AuthenticatedActor:
        from day_backend.application.auth_services import AuthOutcome, VerificationStatus

        token = parse_bearer_token(authorization_header)
        res = self._auth.verify_session_token(token)
        if res.outcome is AuthOutcome.CONTENTION:
            raise AuthenticationUnavailableError(
                "Authentication service is temporarily unavailable."
            )
        if res.outcome is not AuthOutcome.APPLIED or res.actor is None:
            raise AuthenticationRequiredError(
                "Session token is missing, invalid, expired, or revoked."
            )
        view = res.actor
        status_map = {
            VerificationStatus.ELIGIBLE: VerificationState.ELIGIBLE,
            VerificationStatus.PHONE_UNVERIFIED: VerificationState.PHONE_UNVERIFIED,
            VerificationStatus.AGE_DECLARATION_REQUIRED: VerificationState.AGE_DECLARATION_REQUIRED,
            VerificationStatus.AGE_RESTRICTED: VerificationState.AGE_RESTRICTED,
            VerificationStatus.PROFILE_INCOMPLETE: VerificationState.PROFILE_INCOMPLETE,
            VerificationStatus.BACKUP_REQUIRED: VerificationState.BACKUP_REQUIRED,
            VerificationStatus.NEW_DEVICE_BACKUP_REQUIRED: VerificationState.NEW_DEVICE_BACKUP_REQUIRED,
            VerificationStatus.RECOVERY_RESTRICTED: VerificationState.RECOVERY_RESTRICTED,
        }
        return AuthenticatedActor(
            actor_id=view.actor_id,
            display_name=view.display_name,
            declared_age=view.declared_age,
            mobile_verified=view.mobile_verified,
            adult_declaration_accepted=view.adult_declaration_accepted,
            verification_state=status_map[view.verification_status],
            session_id=view.session_id,
            session_scope=view.session_scope,
            backup_established=view.backup_established,
            backup_verified=view.backup_verified,
            account_backed=True,
            phone_verification_required=view.phone_verification_required,
        )


def parse_bearer_token(authorization_header: str | None) -> str:
    """Extract an opaque Bearer token; rejects caller-supplied actor IDs."""
    if not authorization_header:
        raise AuthenticationRequiredError("Bearer authentication is required.")
    scheme, _, token = authorization_header.strip().partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise AuthenticationRequiredError("Bearer authentication is required.")
    return token.strip()


def require_eligible_actor(actor: AuthenticatedActor) -> AuthenticatedActor:
    """Enforce verified mobile, 18+ declaration, backup factor, and non-restricted session."""
    if actor.verification_state is VerificationState.UNCERTAIN_PENDING_APPEAL:
        raise AccessEligibilityError(
            code="verification_uncertain",
            message=(
                "Your verification could not be confirmed yet. "
                "You can correct your details and retry, or submit an appeal."
            ),
            retry_supported=True,
            appeal_supported=True,
        )
    if (
        actor.verification_state is VerificationState.RECOVERY_RESTRICTED
        or actor.session_scope == "recovery_restricted"
    ):
        raise AccessEligibilityError(
            code="recovery_session_restricted",
            message="Recovery sessions cannot access meetups. Complete phone replacement first.",
            retry_supported=False,
            appeal_supported=False,
        )
    if actor.phone_verification_required and (
        not actor.mobile_verified or actor.verification_state is VerificationState.PHONE_UNVERIFIED
    ):
        raise AccessEligibilityError(
            code="mobile_verification_required",
            message="Complete mobile verification before accessing meetups.",
            retry_supported=True,
            appeal_supported=False,
        )
    if actor.verification_state is VerificationState.PROFILE_INCOMPLETE:
        raise AccessEligibilityError(
            code="profile_incomplete",
            message="Add your name, date of birth and 18+ confirmation to join or create meetups.",
            retry_supported=True,
            appeal_supported=False,
        )
    if actor.verification_state is VerificationState.AGE_RESTRICTED:
        raise AccessEligibilityError(
            code="age_restricted",
            message="This account is currently restricted from 18+ meetups.",
            retry_supported=False,
            appeal_supported=False,
        )
    if (
        not actor.adult_declaration_accepted
        or actor.verification_state is VerificationState.AGE_DECLARATION_REQUIRED
        or actor.declared_age is None
        or actor.declared_age < 18
    ):
        raise AccessEligibilityError(
            code="adult_declaration_required",
            message="Confirm you are 18 or older before accessing meetups.",
            retry_supported=True,
            appeal_supported=False,
        )
    if not actor.backup_established or actor.verification_state is VerificationState.BACKUP_REQUIRED:
        raise AccessEligibilityError(
            code="backup_required",
            message="Link Google or save recovery codes before accessing meetups.",
            retry_supported=True,
            appeal_supported=False,
        )
    if (
        not actor.backup_verified
        or actor.verification_state is VerificationState.NEW_DEVICE_BACKUP_REQUIRED
        or actor.session_scope == "new_device_pending_backup"
    ):
        raise AccessEligibilityError(
            code="new_device_backup_required",
            message="Verify your linked Google account or a recovery code to finish signing in.",
            retry_supported=True,
            appeal_supported=False,
        )
    if actor.session_scope != "full":
        raise AccessEligibilityError(
            code="onboarding_incomplete",
            message="Complete account onboarding before accessing meetups.",
            retry_supported=True,
            appeal_supported=False,
        )
    return actor


def require_browse_actor(actor: AuthenticatedActor) -> AuthenticatedActor:
    """Browsing needs a signed-in full session; a missing profile does not block it (D-046)."""
    if (
        actor.verification_state is VerificationState.PROFILE_INCOMPLETE
        and actor.session_scope == "full"
        and actor.backup_established
        and actor.backup_verified
    ):
        return actor
    return require_eligible_actor(actor)
