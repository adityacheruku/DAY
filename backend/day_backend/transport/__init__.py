"""FastAPI transport package for the B01 connected vertical slice."""

from day_backend.transport.app import create_slice_app
from day_backend.transport.auth import (
    AccessBoundary,
    AccessEligibilityError,
    AuthenticatedActor,
    AuthenticationRequiredError,
    AuthenticationUnavailableError,
    FailClosedAccessBoundary,
    VerificationState,
)
from day_backend.transport.fixtures import (
    DEFAULT_FIXTURE_CATALOG,
    FixtureActorDisplay,
    FixtureCatalog,
    FixtureMeetupDisplay,
)

__all__ = [
    "AccessBoundary",
    "AccessEligibilityError",
    "AuthenticatedActor",
    "AuthenticationRequiredError",
    "AuthenticationUnavailableError",
    "DEFAULT_FIXTURE_CATALOG",
    "FailClosedAccessBoundary",
    "FixtureActorDisplay",
    "FixtureCatalog",
    "FixtureMeetupDisplay",
    "VerificationState",
    "create_slice_app",
]
