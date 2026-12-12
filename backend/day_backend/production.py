"""Production composition: validated settings in, FastAPI app out.

Fails closed on missing or unsafe configuration. Providers are built here from settings with
fixed trust anchors; callers cannot inject verifiers, senders or fixture data. Importing this
module and creating the app make no network, database or provider calls. Migrations stay explicit.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass, field, replace
import ipaddress
import re
from types import MappingProxyType
from typing import Any
from urllib.parse import urlsplit

from fastapi import FastAPI

from day_backend.adapters.auth_providers import (
    GoogleOAuthConfig,
    JwksGoogleTokenVerifier,
    MetaWhatsAppCloudOtpProvider,
    TrustedProxyConfig,
    WhatsAppCloudConfig,
)
from day_backend.adapters.https_sender import post_json_https
from day_backend.adapters.postgres.auth_repository import PgAuthUnitOfWork
from day_backend.adapters.postgres.repository import PostgresMeetupUnitOfWork
from day_backend.application.auth_ports import FailClosedOtpProvider, OtpProvider
from day_backend.application.auth_services import (
    AuthPolicyConfig,
    AuthService,
    nonce_policy_overrides_from_env,
)
from day_backend.application.creation import MeetupCreationService
from day_backend.application.services import MeetupParticipationService
from day_backend.transport.app import create_slice_app
from day_backend.transport.fixtures import FixtureCatalog

_GOOGLE_CLIENT_ID = re.compile(r"^[0-9]+-[A-Za-z0-9_-]+\.apps\.googleusercontent\.com$")
_MIN_SECRET_CHARS = 32
# Placeholder limits used while phone verification is off. The OTP provider is fail-closed, but the
# OTP request path still prepares a challenge and counts budgets before it refuses (see issue #61).
_INERT_OTP_POLICY = {
    "otp_length": 6,
    "otp_ttl_seconds": 300,
    "otp_max_attempts": 5,
    "otp_max_dispatch_per_window": 5,
    "otp_max_attempt_per_window": 10,
    "otp_rate_window_seconds": 3600,
}
_OTP_POLICY_ENV = {
    "DAY_AUTH_OTP_LENGTH": "otp_length",
    "DAY_AUTH_OTP_TTL_SECONDS": "otp_ttl_seconds",
    "DAY_AUTH_OTP_MAX_ATTEMPTS": "otp_max_attempts",
    "DAY_AUTH_OTP_MAX_DISPATCH_PER_WINDOW": "otp_max_dispatch_per_window",
    "DAY_AUTH_OTP_MAX_ATTEMPT_PER_WINDOW": "otp_max_attempt_per_window",
    "DAY_AUTH_OTP_RATE_WINDOW_SECONDS": "otp_rate_window_seconds",
}


_VALIDATED = object()  # set only by load_settings, so settings built by hand are refused


class ConfigurationError(Exception):
    """Raised for missing or unsafe configuration. Messages name settings, never values."""


@dataclass(frozen=True)
class WhatsAppSettings:
    phone_number_id: str = field(repr=False)
    template_name: str = field(repr=False)
    access_token: str = field(repr=False)
    otp_hmac_key: bytes = field(repr=False)


@dataclass(frozen=True)
class ProductionSettings:
    database_url: str = field(repr=False)
    session_pepper: bytes = field(repr=False)
    google_client_ids: tuple[str, ...]
    policy: AuthPolicyConfig
    trusted_proxy_cidrs: tuple[str, ...]
    phone_verification_enabled: bool
    whatsapp: WhatsAppSettings | None = field(default=None, repr=False)
    _issued_by: object = field(default=None, repr=False, compare=False)


def _required(environ: Mapping[str, str], name: str) -> str:
    value = environ.get(name, "").strip()
    if not value:
        raise ConfigurationError(f"{name} is required.")
    return value


def _int(environ: Mapping[str, str], name: str) -> int:
    raw = _required(environ, name)
    if not raw.isascii() or not raw.isdigit():
        raise ConfigurationError(f"{name} must be a non-negative integer.")
    return int(raw)


def _secret(environ: Mapping[str, str], name: str) -> str:
    value = _required(environ, name)
    if len(value) < _MIN_SECRET_CHARS:
        raise ConfigurationError(f"{name} must be at least {_MIN_SECRET_CHARS} characters.")
    return value


def load_settings(environ: Mapping[str, str]) -> ProductionSettings:
    """Validate configuration. Raises ``ConfigurationError``; never reads the process environment."""
    if _required(environ, "DAY_ENV") != "production":
        raise ConfigurationError("DAY_ENV must be exactly 'production'.")

    url = _required(environ, "DAY_DATABASE_URL")
    try:
        parts = urlsplit(url)
        host_ok = bool(parts.hostname)
    except ValueError:
        parts, host_ok = None, False
    if parts is None or parts.scheme not in ("postgresql", "postgres") or not host_ok:
        raise ConfigurationError("DAY_DATABASE_URL must be a postgresql:// URL with a host.")

    pepper = _secret(environ, "DAY_SESSION_PEPPER").encode("utf-8")

    client_ids = tuple(p.strip() for p in _required(environ, "DAY_GOOGLE_CLIENT_IDS").split(","))
    if not client_ids or not all(_GOOGLE_CLIENT_ID.match(c) for c in client_ids):
        raise ConfigurationError("DAY_GOOGLE_CLIENT_IDS must list valid Google client IDs.")

    flag = environ.get("DAY_PHONE_VERIFICATION_ENABLED")
    if flag not in ("true", "false"):
        raise ConfigurationError("DAY_PHONE_VERIFICATION_ENABLED must be exactly 'true' or 'false'.")
    phone_on = flag == "true"

    if "DAY_WHATSAPP_API_BASE_URL" in environ:
        raise ConfigurationError("DAY_WHATSAPP_API_BASE_URL is not configurable.")

    cidrs = tuple(c.strip() for c in environ.get("DAY_TRUSTED_PROXY_CIDRS", "").split(",") if c.strip())
    try:
        networks = [ipaddress.ip_network(cidr, strict=False) for cidr in cidrs]
    except ValueError:
        raise ConfigurationError("DAY_TRUSTED_PROXY_CIDRS contains an invalid CIDR.") from None
    if any(net.prefixlen == 0 for net in networks):
        raise ConfigurationError("DAY_TRUSTED_PROXY_CIDRS must not trust every address.")

    policy_args: dict[str, Any] = {
        "session_ttl_days": _int(environ, "DAY_AUTH_SESSION_TTL_DAYS"),
        "nonce_ttl_seconds": _int(environ, "DAY_AUTH_NONCE_TTL_SECONDS"),
    }
    whatsapp: WhatsAppSettings | None = None
    if phone_on:
        policy_args.update({field_: _int(environ, env) for env, field_ in _OTP_POLICY_ENV.items()})
        whatsapp = WhatsAppSettings(
            phone_number_id=_required(environ, "DAY_WHATSAPP_PHONE_NUMBER_ID"),
            template_name=_required(environ, "DAY_WHATSAPP_TEMPLATE_NAME"),
            access_token=_required(environ, "DAY_WHATSAPP_ACCESS_TOKEN"),
            otp_hmac_key=_secret(environ, "DAY_OTP_HMAC_KEY").encode("utf-8"),
        )
    else:
        policy_args.update(_INERT_OTP_POLICY)
    try:
        policy = AuthPolicyConfig(**policy_args, phone_verification_required=phone_on)
        policy = replace(policy, **nonce_policy_overrides_from_env(environ))
    except ValueError as exc:
        raise ConfigurationError(f"Invalid authentication policy: {exc}") from None

    return ProductionSettings(
        database_url=url,
        session_pepper=pepper,
        google_client_ids=client_ids,
        policy=policy,
        trusted_proxy_cidrs=cidrs,
        phone_verification_enabled=phone_on,
        whatsapp=whatsapp,
        _issued_by=_VALIDATED,
    )


def build_google_verifier(settings: ProductionSettings) -> JwksGoogleTokenVerifier:
    """Google trust anchors (key URL, issuers) are the adapter's fixed defaults, not settings."""
    return JwksGoogleTokenVerifier(
        GoogleOAuthConfig(
            allowed_client_ids=settings.google_client_ids,
            network_fetch_enabled=True,
        )
    )


def build_otp_provider(settings: ProductionSettings) -> OtpProvider:
    if not settings.phone_verification_enabled or settings.whatsapp is None:
        return FailClosedOtpProvider()
    wa = settings.whatsapp
    return MetaWhatsAppCloudOtpProvider(
        WhatsAppCloudConfig(
            enabled=True,
            phone_number_id=wa.phone_number_id,
            template_name=wa.template_name,
            access_token=wa.access_token,
        ),
        http_sender=post_json_https,
    )


@dataclass(frozen=True)
class _ProductionCatalog:
    """Wraps a reviewed catalog; unknown accounts never fall back to fixture profiles."""

    delegate: Any
    actors_by_id: Mapping[str, Any] = field(
        default_factory=lambda: MappingProxyType({}), init=False
    )

    def resolve_meetup(self, movie_id: str, theatre_id: str) -> Any:
        return self.delegate.resolve_meetup(movie_id, theatre_id)

    def resolve_actor(self, actor_id: str) -> Any:
        raise LookupError("Actor profiles come from the account service.")


def create_production_app(
    settings: ProductionSettings, *, catalog: Any, connect: Callable[[], Any]
) -> FastAPI:
    """Compose the app. Opens no connections and calls no providers.

    ``connect`` opens one new PostgreSQL connection per call. It is supplied by the caller because
    the PostgreSQL driver is not yet a runtime dependency (see foundation boundary tests).
    """
    if not isinstance(settings, ProductionSettings) or settings._issued_by is not _VALIDATED:
        raise ConfigurationError("Settings must come from load_settings().")
    if (
        catalog is None
        or isinstance(catalog, FixtureCatalog)
        or not callable(getattr(catalog, "resolve_meetup", None))
    ):
        raise ConfigurationError("A reviewed, non-fixture catalog is required.")

    if not callable(connect):
        raise ConfigurationError("A database connection function is required.")
    otp_keys = (
        {1: settings.whatsapp.otp_hmac_key}
        if settings.phone_verification_enabled and settings.whatsapp is not None
        else None
    )
    auth_service = AuthService(
        PgAuthUnitOfWork(connect),
        secret_pepper=settings.session_pepper,
        policy=settings.policy,
        otp_provider=build_otp_provider(settings),
        google_verifier=build_google_verifier(settings),
        otp_hmac_keys=otp_keys,
        active_otp_key_version=1,
    )
    meetup_uow = PostgresMeetupUnitOfWork(connect)
    return create_slice_app(
        service=MeetupParticipationService(meetup_uow),
        creation_service=MeetupCreationService(meetup_uow),
        auth_service=auth_service,
        include_auth_routes=True,
        catalog=_ProductionCatalog(catalog),  # type: ignore[arg-type]
        trusted_proxy_config=TrustedProxyConfig(settings.trusted_proxy_cidrs),
    )
