"""Offline composition checks using synthetic dependencies."""

from unittest.mock import Mock, patch

import pytest
from day_backend.adapters.auth_providers import (
    JwksGoogleTokenVerifier,
    MetaWhatsAppCloudOtpProvider,
    TrustedProxyConfig,
)
from dev_slice_server import DevGoogleTokenVerifier, FakeOtpProvider
from day_backend.application.auth_services import AuthPolicyConfig, PublicActorProfile
from day_backend.production import create_production_app
from day_backend.transport.fixtures import FixtureCatalog
from day_backend.transport.app import _resolve_actor_public


class ExplicitCatalog:
    actors_by_id = {}

    def resolve_actor(self, actor_id):
        raise LookupError(actor_id)

    def resolve_meetup(self, movie_id, theatre_id):
        raise LookupError((movie_id, theatre_id))


def dependencies():
    return {
        "connect": Mock(side_effect=AssertionError("unexpected database connection")),
        "secret_pepper": b"synthetic-pepper-for-test",
        "policy": AuthPolicyConfig(
            otp_length=6,
            otp_ttl_seconds=600,
            otp_max_attempts=3,
            otp_max_dispatch_per_window=3,
            otp_max_attempt_per_window=10,
            otp_rate_window_seconds=3600,
            session_ttl_days=1,
            nonce_ttl_seconds=300,
        ),
        "otp_provider": MetaWhatsAppCloudOtpProvider(),
        "google_verifier": JwksGoogleTokenVerifier(),
        "otp_hmac_keys": {1: b"synthetic-otp-key-for-test"},
        "active_otp_key_version": 1,
        "catalog": ExplicitCatalog(),
        "trusted_proxy_config": TrustedProxyConfig(),
    }


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("connect", None),
        ("secret_pepper", b"short"),
        ("policy", None),
        ("otp_provider", None),
        ("otp_provider", FakeOtpProvider()),
        ("google_verifier", None),
        ("google_verifier", DevGoogleTokenVerifier()),
        ("otp_hmac_keys", {}),
        ("active_otp_key_version", 2),
        ("active_otp_key_version", True),
        ("otp_hmac_keys", {True: b"synthetic-otp-key-for-test"}),
        ("otp_hmac_keys", {0: b"synthetic-otp-key-for-test"}),
        ("otp_hmac_keys", {1: bytearray(b"synthetic-otp-key-for-test")}),
        ("catalog", None),
        ("catalog", FixtureCatalog()),
        ("trusted_proxy_config", None),
        ("trusted_proxy_config", TrustedProxyConfig(("invalid-cidr",))),
    ],
)
def test_required_configuration_fails_before_database_access(field, value):
    config = dependencies()
    config[field] = value
    connect = config["connect"]
    with pytest.raises(ValueError):
        create_production_app(**config)
    if callable(connect):
        connect.assert_not_called()


def test_factory_wires_routes_without_io_or_development_routes():
    config = dependencies()
    app = create_production_app(**config)
    paths = set(app.openapi()["paths"])

    assert "/healthz" in paths
    assert any(path.startswith("/auth/v1/") for path in paths)
    assert "/slice/v1/meetups" in paths
    assert all(not path.startswith("/dev-only/") for path in paths)
    config["connect"].assert_not_called()



def test_factory_passes_explicit_dependencies_to_slice():
    config = dependencies()
    with patch("day_backend.production.create_slice_app") as factory:
        create_production_app(**config)

    args = factory.call_args.kwargs
    assert args["catalog"].delegate is config["catalog"]
    assert args["trusted_proxy_config"] is config["trusted_proxy_config"]
    assert args["include_auth_routes"] is True
    assert "dev_fixture_router" not in args
    assert args["auth_service"]._otp is config["otp_provider"]
    assert args["auth_service"]._google is config["google_verifier"]
    config["connect"].assert_not_called()


def test_missing_or_restricted_account_never_uses_catalog_actor():
    config = dependencies()
    config["catalog"].actors_by_id["hidden-account"] = "fabricated"
    with patch("day_backend.production.create_slice_app") as factory:
        create_production_app(**config)
    wrapped = factory.call_args.kwargs["catalog"]
    auth = Mock()
    auth.resolve_public_profile.return_value = None
    profile = _resolve_actor_public("hidden-account", wrapped, auth)
    assert profile.display_name == "Unavailable"
    assert profile.age is None
    with pytest.raises(TypeError):
        wrapped.actors_by_id["hidden-account"] = "fabricated"


def test_restricted_account_uses_account_service_unavailable_projection():
    config = dependencies()
    config["catalog"].actors_by_id["restricted"] = "fabricated"
    with patch("day_backend.production.create_slice_app") as factory:
        create_production_app(**config)
    wrapped = factory.call_args.kwargs["catalog"]
    auth = Mock()
    auth.resolve_public_profile.return_value = PublicActorProfile(
        display_name="Unavailable", age=None, unavailable=True
    )
    profile = _resolve_actor_public("restricted", wrapped, auth)
    assert profile.display_name == "Unavailable"
    assert profile.age is None
