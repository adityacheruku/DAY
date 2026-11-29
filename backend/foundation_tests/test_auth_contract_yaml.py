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
