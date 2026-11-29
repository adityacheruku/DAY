"""Structural and PyYAML validation for the separate B01 connected-slice OpenAPI spec."""

from pathlib import Path

import yaml

from day_backend.transport.app import create_slice_app
from foundation_tests.test_contract import (
    UniqueKeyLoader,
    _validate_references,
)

SLICE_CONTRACT = (
    Path(__file__).resolve().parents[2] / "docs/api/b01-connected-slice-openapi.yaml"
)


def test_connected_slice_openapi_is_valid_yaml_and_matches_app() -> None:
    raw = SLICE_CONTRACT.read_text(encoding="utf-8")
    parsed = yaml.load(raw, Loader=UniqueKeyLoader)
    assert isinstance(parsed, dict)
    _validate_references(parsed)
    assert parsed == create_slice_app().openapi()
