"""Explicit fail-closed access boundary for the B01 connected slice.

Initial access uses verified mobile plus a self-declared 18+ attestation
(not verified adulthood). Verification uncertainty remains unresolved (never
fraud proof) with correction/retry and appeal guidance. Production defaults
fail closed; test and dev token verifiers belong strictly in test/dev wiring.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from typing import Protocol


class VerificationState(Enum):
    ELIGIBLE = "eligible"
    PHONE_UNVERIFIED = "phone_unverified"
    AGE_DECLARATION_REQUIRED = "age_declaration_required"
    UNCERTAIN_PENDING_APPEAL = "uncertain_pending_appeal"


@dataclass(frozen=True)
class AuthenticatedActor:
    actor_id: str
    display_name: str
    declared_age: int | None
    mobile_verified: bool
    adult_declaration_accepted: bool
    verification_state: VerificationState


class AccessBoundaryError(RuntimeError):
    """Sanitized access-boundary failure safe for HTTP transport mapping."""


class AuthenticationUnavailableError(AccessBoundaryError):
    """Raised when live authentication verification is unconfigured (503)."""


class AuthenticationRequiredError(AccessBoundaryError):
    """Raised when Bearer credentials are missing or invalid (401)."""


class AccessEligibilityError(AccessBoundaryError):
    """Raised when an authenticated actor has incomplete or uncertain eligibility (403)."""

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


def parse_bearer_token(authorization_header: str | None) -> str:
    """Extract an opaque Bearer token; rejects caller-supplied actor IDs."""
    if not authorization_header:
        raise AuthenticationRequiredError("Bearer authentication is required.")
    scheme, _, token = authorization_header.strip().partition(" ")
    if scheme.lower() != "bearer" or not token.strip():
        raise AuthenticationRequiredError("Bearer authentication is required.")
    return token.strip()


def require_eligible_actor(actor: AuthenticatedActor) -> AuthenticatedActor:
    """Enforce verified mobile + 18+ declaration; keep uncertainty non-punitive."""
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
    if not actor.mobile_verified or actor.verification_state is VerificationState.PHONE_UNVERIFIED:
        raise AccessEligibilityError(
            code="mobile_verification_required",
            message="Complete mobile verification before accessing meetups.",
            retry_supported=True,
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
    return actor
