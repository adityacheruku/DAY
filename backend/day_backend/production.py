"""Offline composition of the connected service with explicit dependencies.

Deployment configuration, catalog sourcing and provider activation require separate
review. Constructing this application does not connect to external services.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Any, Protocol

from fastapi import FastAPI

from day_backend.adapters.auth_providers import (
    JwksGoogleTokenVerifier,
    MetaWhatsAppCloudOtpProvider,
    TrustedProxyConfig,
)
from day_backend.adapters.postgres.auth_repository import PgAuthUnitOfWork
from day_backend.adapters.postgres.repository import PostgresMeetupUnitOfWork
from day_backend.application.auth_services import AuthPolicyConfig, AuthService
from day_backend.application.services import MeetupParticipationService
from day_backend.transport.app import create_slice_app
from day_backend.transport.fixtures import FixtureCatalog


class Catalog(Protocol):
    """Catalog interface consumed by the connected-slice read projections."""

    def resolve_meetup(self, movie_id: str, theatre_id: str) -> Any: ...


@dataclass(frozen=True)
class _ProductionCatalog:
    """Prevent fallback to fixture actor profiles for unresolved accounts."""

    delegate: Catalog
    actors_by_id: Mapping[str, Any] = field(
        default_factory=lambda: MappingProxyType({}), init=False
    )

    def resolve_meetup(self, movie_id: str, theatre_id: str) -> Any:
        return self.delegate.resolve_meetup(movie_id, theatre_id)

    def resolve_actor(self, actor_id: str) -> Any:
        raise LookupError("Actor profiles must come from the account service.")


def create_production_app(
    *,
    connect: Callable[[], Any],
    secret_pepper: bytes,
    policy: AuthPolicyConfig,
    otp_provider: MetaWhatsAppCloudOtpProvider,
    google_verifier: JwksGoogleTokenVerifier,
    otp_hmac_keys: Mapping[int, bytes],
    active_otp_key_version: int,
    catalog: Catalog,
    trusted_proxy_config: TrustedProxyConfig,
) -> FastAPI:
    """Build the application from caller-supplied dependencies without I/O."""
    if not callable(connect):
        raise ValueError("An explicit database connection factory is required.")
    if not isinstance(policy, AuthPolicyConfig):
        raise ValueError("An explicit authentication policy is required.")
    if type(otp_provider) is not MetaWhatsAppCloudOtpProvider:
        raise ValueError("An explicit OTP provider is required.")
    if type(google_verifier) is not JwksGoogleTokenVerifier:
        raise ValueError("An explicit Google token verifier is required.")
    if not isinstance(secret_pepper, bytes) or len(secret_pepper) < 16:
        raise ValueError("A secret pepper of at least 16 bytes is required.")
    if (
        not isinstance(otp_hmac_keys, Mapping)
        or not otp_hmac_keys
        or any(
            type(version) is not int or version < 1
            or type(key) is not bytes or len(key) < 16
            for version, key in otp_hmac_keys.items()
        )
        or type(active_otp_key_version) is not int
        or active_otp_key_version not in otp_hmac_keys
    ):
        raise ValueError("Explicit valid versioned OTP HMAC keys are required.")
    if (
        not catalog
        or isinstance(catalog, FixtureCatalog)
        or not callable(getattr(catalog, "resolve_meetup", None))
    ):
        raise ValueError("An explicit non-fixture catalog is required.")
    if not isinstance(trusted_proxy_config, TrustedProxyConfig):
        raise ValueError("An explicit trusted-proxy configuration is required.")
    trusted_proxy_config.parsed_networks()

    auth_service = AuthService(
        PgAuthUnitOfWork(connect),
        secret_pepper=secret_pepper,
        policy=policy,
        otp_provider=otp_provider,
        google_verifier=google_verifier,
        otp_hmac_keys=otp_hmac_keys,
        active_otp_key_version=active_otp_key_version,
    )
    meetup_service = MeetupParticipationService(PostgresMeetupUnitOfWork(connect))
    return create_slice_app(
        service=meetup_service,
        auth_service=auth_service,
        include_auth_routes=True,
        catalog=_ProductionCatalog(catalog),
        trusted_proxy_config=trusted_proxy_config,
    )
