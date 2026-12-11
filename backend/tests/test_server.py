"""Issue #26: production entry point (environment -> app), catalog file, database binding."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys

from fastapi.testclient import TestClient
import psycopg
import pytest

from day_backend.production import ConfigurationError
from day_backend.server import create_app, create_app_from_environment, load_catalog_file
from tests.test_production import BASE_ENV

DSN = BASE_ENV["DAY_DATABASE_URL"]

GOOD_CATALOG = {
    "meetups": [
        {"movie_id": "m-1", "theatre_id": "t-1", "title": "Reviewed Film", "venue": "Reviewed Hall"},
    ]
}


def _write(tmp_path: Path, data: object) -> str:
    path = tmp_path / "catalog.json"
    path.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")
    return str(path)


def _env(tmp_path: Path, **changes: str | None) -> dict[str, str]:
    env = {**BASE_ENV, "DAY_CATALOG_FILE": _write(tmp_path, GOOD_CATALOG)}
    for key, value in changes.items():
        if value is None:
            env.pop(key, None)
        else:
            env[key] = value
    return env


# --- catalog file ------------------------------------------------------------------------


def test_catalog_file_resolves_listed_meetups(tmp_path: Path) -> None:
    catalog = load_catalog_file(_write(tmp_path, GOOD_CATALOG))
    shown = catalog.resolve_meetup("m-1", "t-1")
    assert (shown.title, shown.venue) == ("Reviewed Film", "Reviewed Hall")


def test_unknown_meetup_is_marked_unavailable_not_invented(tmp_path: Path) -> None:
    shown = load_catalog_file(_write(tmp_path, GOOD_CATALOG)).resolve_meetup("x", "y")
    assert (shown.title, shown.venue) == ("Unavailable", "Unavailable")


@pytest.mark.parametrize(
    "data",
    [
        "not json",
        "[]",
        {},
        {"meetups": "x"},
        {"meetups": [{"movie_id": "m", "theatre_id": "t", "title": "T"}]},
        {"meetups": [{"movie_id": "", "theatre_id": "t", "title": "T", "venue": "V"}]},
        {"meetups": [{"movie_id": "m", "theatre_id": "t", "title": "T", "venue": "V", "extra": 1}]},
        {"meetups": [{"movie_id": "m", "theatre_id": "t", "title": "x" * 201, "venue": "V"}]},
        {"meetups": [
            {"movie_id": "m", "theatre_id": "t", "title": "A", "venue": "V"},
            {"movie_id": "m", "theatre_id": "t", "title": "B", "venue": "V"},
        ]},
    ],
)
def test_bad_catalog_file_is_rejected(tmp_path: Path, data: object) -> None:
    with pytest.raises(ConfigurationError):
        load_catalog_file(_write(tmp_path, data))


def test_missing_catalog_file_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(ConfigurationError):
        load_catalog_file(str(tmp_path / "nope.json"))


# --- environment -> app ------------------------------------------------------------------


def test_catalog_setting_is_required(tmp_path: Path) -> None:
    with pytest.raises(ConfigurationError) as exc:
        create_app_from_environment(_env(tmp_path, DAY_CATALOG_FILE=None))
    assert "DAY_CATALOG_FILE" in str(exc.value)


def test_bad_settings_stop_startup(tmp_path: Path) -> None:
    with pytest.raises(ConfigurationError):
        create_app_from_environment(_env(tmp_path, DAY_ENV="development"))


def test_creating_the_app_does_not_touch_the_database(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(*_a: object, **_k: object) -> None:
        raise AssertionError("database opened during startup")

    monkeypatch.setattr(psycopg, "connect", boom)
    create_app_from_environment(_env(tmp_path))


def test_database_connection_uses_the_validated_url(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[str] = []

    def fake_connect(conninfo: str = "", **_k: object) -> None:
        seen.append(conninfo)
        raise psycopg.OperationalError("no database in this test")

    monkeypatch.setattr(psycopg, "connect", fake_connect)
    app = create_app_from_environment(_env(tmp_path))
    with TestClient(app, raise_server_exceptions=False) as client:
        client.post(
            "/auth/v1/onboarding/start",
            json={"display_name": "A", "declared_dob": "1995-01-01", "adult_declaration_accepted": True},
        )
    assert seen and set(seen) == {DSN}


def test_create_app_reads_the_process_environment(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for key, value in _env(tmp_path).items():
        monkeypatch.setenv(key, value)
    with TestClient(create_app()) as client:
        assert client.get("/healthz").status_code == 200


def test_importing_server_does_not_read_config_or_build_an_app() -> None:
    code = (
        "import sys; sys.path.insert(0, '.'); import day_backend.server as s;"
        "assert not hasattr(s, 'app')"
    )
    result = subprocess.run([sys.executable, "-I", "-c", code], capture_output=True, text=True, check=False)
    assert result.returncode == 0, result.stderr
