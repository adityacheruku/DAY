"""Issue #26: safe production composition (settings, provider trust, no dev/fixture leakage)."""

from __future__ import annotations

import socket
import subprocess
import sys
import urllib.request
from dataclasses import dataclass

from fastapi.testclient import TestClient
import pytest

from day_backend.application.auth_ports import FailClosedOtpProvider, OtpUnavailableError
from day_backend.application.creation import MeetupCreationService
from day_backend import production
from day_backend.adapters.auth_providers import MetaWhatsAppCloudOtpProvider
from day_backend.production import (
    ConfigurationError,
    build_google_verifier,
    build_otp_provider,
    create_production_app,
    load_settings,
)
from day_backend.transport.fixtures import DEFAULT_FIXTURE_CATALOG

PEPPER = "p" * 40
GOOGLE_ID = "1234567890-abc.apps.googleusercontent.com"

BASE_ENV = {
    "DAY_ENV": "production",
    "DAY_DATABASE_URL": "postgresql://day_app@db.internal:5432/day",
    "DAY_SESSION_PEPPER": PEPPER,
    "DAY_GOOGLE_CLIENT_IDS": GOOGLE_ID,
    "DAY_AUTH_SESSION_TTL_DAYS": "30",
    "DAY_AUTH_NONCE_TTL_SECONDS": "300",
    "DAY_PHONE_VERIFICATION_ENABLED": "false",
}

PHONE_ON_ENV = {
    **BASE_ENV,
    "DAY_PHONE_VERIFICATION_ENABLED": "true",
    "DAY_WHATSAPP_PHONE_NUMBER_ID": "109999999999",
    "DAY_WHATSAPP_TEMPLATE_NAME": "day_login_code",
    "DAY_WHATSAPP_ACCESS_TOKEN": "wa-secret-token-value-123456",
    "DAY_OTP_HMAC_KEY": "k" * 40,
    "DAY_AUTH_OTP_LENGTH": "6",
    "DAY_AUTH_OTP_TTL_SECONDS": "300",
    "DAY_AUTH_OTP_MAX_ATTEMPTS": "5",
    "DAY_AUTH_OTP_MAX_DISPATCH_PER_WINDOW": "5",
    "DAY_AUTH_OTP_MAX_ATTEMPT_PER_WINDOW": "10",
    "DAY_AUTH_OTP_RATE_WINDOW_SECONDS": "3600",
}


@dataclass(frozen=True)
class _Display:
    title: str
    venue: str


def _no_connect() -> object:
    raise AssertionError("database connection opened")


class _ReviewedCatalog:
    """Stand-in for a reviewed catalog: unknown refs are an error, never fabricated."""

    def resolve_meetup(self, movie_id: str, theatre_id: str) -> _Display:
        raise KeyError((movie_id, theatre_id))


def _env(**changes: str | None) -> dict[str, str]:
    env = dict(BASE_ENV)
    for key, value in changes.items():
        if value is None:
            env.pop(key, None)
        else:
            env[key] = value
    return env


# --- settings: missing / unsafe configuration is rejected -------------------------------


@pytest.mark.parametrize("name", sorted(BASE_ENV))
def test_missing_required_setting_is_rejected(name: str) -> None:
    with pytest.raises(ConfigurationError) as exc:
        load_settings(_env(**{name: None}))
    assert name in str(exc.value)


def test_valid_settings_load() -> None:
    settings = load_settings(BASE_ENV)
    assert settings.phone_verification_enabled is False
    assert settings.whatsapp is None
    assert settings.policy.phone_verification_required is False


@pytest.mark.parametrize("value", ["development", "dev", "test", "Production", ""])
def test_environment_must_be_exactly_production(value: str) -> None:
    with pytest.raises(ConfigurationError):
        load_settings(_env(DAY_ENV=value))


@pytest.mark.parametrize(
    "url",
    ["", "sqlite:///day.db", "http://db.internal/day", "postgresql://", "postgresql:///day"],
)
def test_database_url_must_be_postgres_with_host(url: str) -> None:
    with pytest.raises(ConfigurationError):
        load_settings(_env(DAY_DATABASE_URL=url))


@pytest.mark.parametrize("pepper", ["short", "p" * 31, "   "])
def test_session_pepper_must_be_long_enough(pepper: str) -> None:
    with pytest.raises(ConfigurationError):
        load_settings(_env(DAY_SESSION_PEPPER=pepper))


@pytest.mark.parametrize("ids", ["", " , ", "not-a-google-id", f"{GOOGLE_ID},evil.example.com"])
def test_google_client_ids_must_be_valid(ids: str) -> None:
    with pytest.raises(ConfigurationError):
        load_settings(_env(DAY_GOOGLE_CLIENT_IDS=ids))


@pytest.mark.parametrize("value", ["", "True", "1", "yes", "on", "TRUE"])
def test_phone_flag_must_be_exact_true_or_false(value: str) -> None:
    with pytest.raises(ConfigurationError):
        load_settings(_env(DAY_PHONE_VERIFICATION_ENABLED=value))


def test_invalid_trusted_proxy_cidr_is_rejected() -> None:
    with pytest.raises(ConfigurationError):
        load_settings(_env(DAY_TRUSTED_PROXY_CIDRS="10.0.0.0/8,not-a-cidr"))


@pytest.mark.parametrize("cidr", ["0.0.0.0/0", "::/0", "10.0.0.0/8,0.0.0.0/0"])
def test_unrestricted_trusted_proxy_network_is_rejected(cidr: str) -> None:
    with pytest.raises(ConfigurationError):
        load_settings(_env(DAY_TRUSTED_PROXY_CIDRS=cidr))


def test_directly_built_settings_are_refused_by_the_factory() -> None:
    from day_backend.production import ProductionSettings

    good = load_settings(BASE_ENV)
    forged = ProductionSettings(
        database_url="postgresql://x@h/d",
        session_pepper=b"short",
        google_client_ids=(),
        policy=good.policy,
        trusted_proxy_cidrs=("0.0.0.0/0",),
        phone_verification_enabled=False,
    )
    with pytest.raises(ConfigurationError):
        create_production_app(forged, catalog=_ReviewedCatalog(), connect=_no_connect)


def test_whatsapp_config_repr_hides_access_token() -> None:
    from day_backend.adapters.auth_providers import WhatsAppCloudConfig

    assert "tok-secret-123" not in repr(WhatsAppCloudConfig(access_token="tok-secret-123"))


def test_google_key_fetch_refuses_redirects(monkeypatch: pytest.MonkeyPatch) -> None:
    import urllib.error

    from day_backend.adapters import auth_providers
    from day_backend.application.auth_ports import GoogleVerificationUnavailableError

    handler = auth_providers._RefuseRedirect()
    assert handler.redirect_request(object(), object(), 302, "Found", {}, "https://evil.example.com") is None

    def fake_open(*_a: object, **_k: object) -> None:
        raise urllib.error.HTTPError("https://www.googleapis.com/oauth2/v3/certs", 302, "x", {}, None)  # type: ignore[arg-type]

    monkeypatch.setattr(auth_providers._JWKS_OPENER, "open", fake_open)
    verifier = build_google_verifier(load_settings(BASE_ENV))
    with pytest.raises(GoogleVerificationUnavailableError):
        verifier._fetch_jwks()


def test_bad_nonce_override_is_rejected() -> None:
    with pytest.raises(ConfigurationError):
        load_settings(_env(DAY_NONCE_MAX_PER_IP_WINDOW="abc"))


def test_out_of_range_policy_value_is_rejected() -> None:
    with pytest.raises(ConfigurationError):
        load_settings(_env(DAY_AUTH_SESSION_TTL_DAYS="0"))


def test_settings_repr_does_not_leak_secrets() -> None:
    text = repr(load_settings(PHONE_ON_ENV))
    for secret in (PEPPER, "wa-secret-token-value-123456", "k" * 40, "db.internal"):
        assert secret not in text


# --- WhatsApp is ready but off: settings only required when switched on -----------------


def test_phone_off_does_not_require_or_load_whatsapp_settings() -> None:
    env = _env(DAY_WHATSAPP_ACCESS_TOKEN="ignored-while-off")
    assert load_settings(env).whatsapp is None


@pytest.mark.parametrize(
    "name",
    [
        "DAY_WHATSAPP_PHONE_NUMBER_ID",
        "DAY_WHATSAPP_TEMPLATE_NAME",
        "DAY_WHATSAPP_ACCESS_TOKEN",
        "DAY_OTP_HMAC_KEY",
        "DAY_AUTH_OTP_LENGTH",
        "DAY_AUTH_OTP_TTL_SECONDS",
    ],
)
def test_phone_on_requires_whatsapp_and_otp_settings(name: str) -> None:
    env = dict(PHONE_ON_ENV)
    env.pop(name)
    with pytest.raises(ConfigurationError) as exc:
        load_settings(env)
    assert name in str(exc.value)


def test_phone_on_with_all_settings_loads() -> None:
    settings = load_settings(PHONE_ON_ENV)
    assert settings.phone_verification_enabled is True
    assert settings.whatsapp is not None
    assert settings.policy.phone_verification_required is True


def test_whatsapp_api_base_url_is_not_configurable() -> None:
    env = {**PHONE_ON_ENV, "DAY_WHATSAPP_API_BASE_URL": "http://evil.example.com"}
    with pytest.raises(ConfigurationError):
        load_settings(env)


# --- provider trust boundaries ----------------------------------------------------------


def test_google_verifier_uses_fixed_google_trust_anchors() -> None:
    verifier = build_google_verifier(load_settings(BASE_ENV))
    config = verifier._config
    assert config.jwks_uri == "https://www.googleapis.com/oauth2/v3/certs"
    assert set(config.issuers) == {"https://accounts.google.com", "accounts.google.com"}
    assert config.allowed_client_ids == (GOOGLE_ID,)
    assert config.network_fetch_enabled is True


def test_google_verifier_rejects_development_tokens() -> None:
    from day_backend.application.auth_ports import GoogleVerificationError

    verifier = build_google_verifier(load_settings(BASE_ENV))
    with pytest.raises(GoogleVerificationError):
        verifier.verify("dev-google:someone:nonce-value", expected_nonce="nonce-value")


def test_phone_off_uses_fail_closed_otp_provider() -> None:
    provider = build_otp_provider(load_settings(BASE_ENV))
    assert isinstance(provider, FailClosedOtpProvider)
    with pytest.raises(OtpUnavailableError):
        provider.send_otp(
            phone_e164="+919999999999",
            otp_code="123456",
            channel="whatsapp",
            challenge_id="c",
            send_seq=1,
        )


def test_phone_on_builds_real_whatsapp_provider_with_transport() -> None:
    provider = build_otp_provider(load_settings(PHONE_ON_ENV))
    assert isinstance(provider, MetaWhatsAppCloudOtpProvider)
    assert provider._http_sender is not None
    assert provider._config.api_base_url.startswith("https://graph.facebook.com/")


# --- factory: required inputs, no dev/fixture leakage, no side effects ------------------


def test_factory_requires_a_catalog() -> None:
    with pytest.raises(ConfigurationError):
        create_production_app(load_settings(BASE_ENV), catalog=None, connect=_no_connect)  # type: ignore[arg-type]


def test_factory_requires_a_connection_function() -> None:
    with pytest.raises(ConfigurationError):
        create_production_app(load_settings(BASE_ENV), catalog=_ReviewedCatalog(), connect=None)  # type: ignore[arg-type]


def test_factory_rejects_the_fixture_catalog() -> None:
    with pytest.raises(ConfigurationError):
        create_production_app(load_settings(BASE_ENV), catalog=DEFAULT_FIXTURE_CATALOG, connect=_no_connect)  # type: ignore[arg-type]


def test_factory_has_no_external_side_effects(monkeypatch: pytest.MonkeyPatch) -> None:
    def _boom(*_a: object, **_k: object) -> None:
        raise AssertionError("external side effect during factory construction")

    monkeypatch.setattr(socket.socket, "connect", _boom)
    monkeypatch.setattr(socket, "getaddrinfo", _boom)
    monkeypatch.setattr(urllib.request, "urlopen", _boom)
    try:
        import psycopg

        monkeypatch.setattr(psycopg, "connect", _boom)
        monkeypatch.setattr(psycopg.Connection, "connect", _boom)
    except ImportError:
        pass

    create_production_app(load_settings(BASE_ENV), catalog=_ReviewedCatalog(), connect=_no_connect)
    create_production_app(load_settings(PHONE_ON_ENV), catalog=_ReviewedCatalog(), connect=_no_connect)


def test_app_has_no_dev_fixture_or_review_routes() -> None:
    app = create_production_app(load_settings(BASE_ENV), catalog=_ReviewedCatalog(), connect=_no_connect)
    paths = set(app.openapi()["paths"])
    assert "/healthz" in paths
    assert any(p.startswith("/slice/v1/") for p in paths)
    assert any(p.startswith("/auth/v1/") for p in paths)
    for path in paths:
        assert "dev" not in path.lower().replace("device", "")
        assert "fixture" not in path.lower()
        assert not path.startswith("/review/")
    assert app.docs_url is None and app.redoc_url is None and app.openapi_url is None


def test_app_rejects_development_identities() -> None:
    app = create_production_app(load_settings(BASE_ENV), catalog=_ReviewedCatalog(), connect=_no_connect)
    with TestClient(app) as client:
        assert client.get("/healthz").status_code == 200
        assert client.get("/slice/v1/me/access").status_code == 401
        for token in ("dev-org-abc123", "dev-guest-abc123", "garbage"):
            res = client.get("/slice/v1/me/access", headers={"Authorization": f"Bearer {token}"})
            assert res.status_code == 401


def test_importing_production_does_not_load_dev_server() -> None:
    code = (
        "import sys; sys.path.insert(0, '.'); import day_backend.production;"
        "assert 'dev_slice_server' not in sys.modules;"
        "assert 'psycopg' not in sys.modules"
    )
    result = subprocess.run(
        [sys.executable, "-I", "-c", code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_factory_wires_the_create_meetup_service(monkeypatch: pytest.MonkeyPatch) -> None:
    wired: dict[str, object] = {}
    real = production.create_slice_app

    def _capture(**kwargs: object):
        wired.update(kwargs)
        return real(**kwargs)

    monkeypatch.setattr(production, "create_slice_app", _capture)
    create_production_app(load_settings(BASE_ENV), catalog=_ReviewedCatalog(), connect=_no_connect)
    assert isinstance(wired.get("creation_service"), MeetupCreationService)
