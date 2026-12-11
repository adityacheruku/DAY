"""Structural and PyYAML validation for the auth/onboarding OpenAPI contract."""

from pathlib import Path

import yaml

from day_backend.transport.auth_app import create_auth_app
from foundation_tests.test_contract import (
    UniqueKeyLoader,
    _validate_references,
)

AUTH_CONTRACT = (
    Path(__file__).resolve().parents[2] / "docs/api/auth-onboarding-openapi.yaml"
)


def test_auth_onboarding_openapi_is_valid_yaml_and_matches_app() -> None:
    raw = AUTH_CONTRACT.read_text(encoding="utf-8")
    parsed = yaml.load(raw, Loader=UniqueKeyLoader)
    assert isinstance(parsed, dict)
    _validate_references(parsed)
    assert parsed == create_auth_app().openapi()


def test_google_first_endpoints_are_in_the_contract() -> None:
    """Issue #61 / D-046: pilot Google sign-in and deferred profile endpoints are documented."""
    parsed = yaml.load(AUTH_CONTRACT.read_text(encoding="utf-8"), Loader=UniqueKeyLoader)
    for path in ("/auth/v1/signin/google/nonce", "/auth/v1/signin/google", "/auth/v1/profile/complete"):
        assert list(parsed["paths"][path]) == ["post"]
    schemas = parsed["components"]["schemas"]
    for name in ("GoogleSigninRequest", "GoogleSigninResponse", "ProfileCompleteRequest", "ProfileCompleteResponse"):
        assert schemas[name]["additionalProperties"] is False
    assert schemas["GoogleSigninResponse"]["properties"]["next_step"]["enum"] == ["profile", "meetups"]
    # A Google-first account has no profile until completion, so these are nullable.
    status = schemas["AccountStatusResponse"]["properties"]["display_name"]
    assert {"type": "null"} in status["anyOf"]
