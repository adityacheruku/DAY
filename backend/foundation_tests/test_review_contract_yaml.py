"""Structural and PyYAML validation for the restricted DOB review OpenAPI spec."""

from pathlib import Path

import yaml

from day_backend.transport.review_app import create_review_app
from foundation_tests.test_contract import (
    UniqueKeyLoader,
    _validate_references,
)

REVIEW_CONTRACT = (
    Path(__file__).resolve().parents[2] / "docs/api/review-openapi.yaml"
)


def test_review_openapi_is_valid_yaml_and_matches_app() -> None:
    raw = REVIEW_CONTRACT.read_text(encoding="utf-8")
    parsed = yaml.load(raw, Loader=UniqueKeyLoader)
    assert isinstance(parsed, dict)
    _validate_references(parsed)
    assert parsed == create_review_app().openapi()
