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


def test_slice_contract_declares_create_meetup_and_catalog_paths() -> None:
    paths = yaml.load(SLICE_CONTRACT.read_text(encoding="utf-8"), Loader=UniqueKeyLoader)["paths"]
    create = paths["/slice/v1/organizer/meetups"]["post"]
    assert {"200", "201", "401", "403", "409", "422", "503"} <= set(create["responses"])
    assert {"200", "401", "403", "503"} <= set(paths["/slice/v1/catalog"]["get"]["responses"])
