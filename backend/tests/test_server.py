"""Issue #26: production entry point (environment -> app), catalog file, database binding."""

from __future__ import annotations

import subprocess
import sys

from fastapi.testclient import TestClient
import psycopg
import pytest

from day_backend.production import ConfigurationError
from day_backend.adapters.postgres.catalog import DbCatalog
from day_backend.server import create_app, create_app_from_environment
from tests.test_production import BASE_ENV

DSN = BASE_ENV["DAY_DATABASE_URL"]

class _Cursor:
    def __init__(self, rows: list[tuple[str, str]]) -> None:
        self._rows = rows

    def fetchall(self) -> list[tuple[str, str]]:
        return self._rows


class _Conn:
    def __init__(self, owner: "_Source") -> None:
        self._owner = owner

    def execute(self, sql: str, *_a: object) -> _Cursor:
        self._owner.sql.append(sql)
        table = self._owner.movies if "catalog_movies" in sql else self._owner.theatres
        return _Cursor(table)

    def close(self) -> None:
        self._owner.closed += 1


class _Source:
    """Fake database: counts connections, can fail, records SQL."""

    def __init__(self) -> None:
        self.movies = [("m-1", "Reviewed Film")]
        self.theatres = [("t-1", "Reviewed Hall")]
        self.connects = 0
        self.closed = 0
        self.fail = False
        self.sql: list[str] = []

    def connect(self) -> _Conn:
        self.connects += 1
        if self.fail:
            raise psycopg.OperationalError("down")
        return _Conn(self)


class _Clock:
    now = 0.0

    def __call__(self) -> float:
        return self.now


def _env(**changes: str | None) -> dict[str, str]:
    env = dict(BASE_ENV)
    for key, value in changes.items():
        if value is None:
            env.pop(key, None)
        else:
            env[key] = value
    return env


# --- database catalog --------------------------------------------------------------------


def test_catalog_resolves_listed_meetups_from_the_table() -> None:
    source = _Source()
    shown = DbCatalog(source.connect).resolve_meetup("m-1", "t-1")
    assert (shown.title, shown.venue) == ("Reviewed Film", "Reviewed Hall")
    assert source.closed == source.connects == 1


def test_unknown_meetup_is_marked_unavailable_not_invented() -> None:
    shown = DbCatalog(_Source().connect).resolve_meetup("x", "y")
    assert (shown.title, shown.venue) == ("Unavailable", "Unavailable")


def test_known_movie_at_unknown_theatre_shows_only_what_is_known() -> None:
    shown = DbCatalog(_Source().connect).resolve_meetup("m-1", "nowhere")
    assert (shown.title, shown.venue) == ("Reviewed Film", "Unavailable")


def test_catalog_reads_are_cached_then_refreshed() -> None:
    source, clock = _Source(), _Clock()
    catalog = DbCatalog(source.connect, ttl_seconds=30, clock=clock)
    catalog.resolve_meetup("m-1", "t-1")
    clock.now = 29
    catalog.resolve_meetup("m-1", "t-1")
    assert source.connects == 1
    clock.now = 31
    catalog.resolve_meetup("m-1", "t-1")
    assert source.connects == 2


def test_catalog_keeps_last_good_data_when_refresh_fails() -> None:
    source, clock = _Source(), _Clock()
    catalog = DbCatalog(source.connect, ttl_seconds=30, clock=clock)
    catalog.resolve_meetup("m-1", "t-1")
    source.fail, clock.now = True, 100
    assert catalog.resolve_meetup("m-1", "t-1").title == "Reviewed Film"


def test_catalog_without_data_and_without_database_says_unavailable() -> None:
    source = _Source()
    source.fail = True
    assert DbCatalog(source.connect).resolve_meetup("m-1", "t-1").title == "Unavailable"


def test_catalog_read_is_bounded() -> None:
    source = _Source()
    DbCatalog(source.connect).resolve_meetup("m-1", "t-1")
    assert len(source.sql) == 2
    assert all("LIMIT" in sql.upper() for sql in source.sql)


# --- environment -> app ------------------------------------------------------------------


def test_bad_settings_stop_startup() -> None:
    with pytest.raises(ConfigurationError):
        create_app_from_environment(_env(DAY_ENV="development"))


def test_creating_the_app_does_not_touch_the_database(
    monkeypatch: pytest.MonkeyPatch
) -> None:
    def boom(*_a: object, **_k: object) -> None:
        raise AssertionError("database opened during startup")

    monkeypatch.setattr(psycopg, "connect", boom)
    create_app_from_environment(_env())


def test_database_connection_uses_the_validated_url(
    monkeypatch: pytest.MonkeyPatch
) -> None:
    seen: list[str] = []

    def fake_connect(conninfo: str = "", **_k: object) -> None:
        seen.append(conninfo)
        raise psycopg.OperationalError("no database in this test")

    monkeypatch.setattr(psycopg, "connect", fake_connect)
    app = create_app_from_environment(_env())
    with TestClient(app, raise_server_exceptions=False) as client:
        client.post(
            "/auth/v1/onboarding/start",
            json={"display_name": "A", "declared_dob": "1995-01-01", "adult_declaration_accepted": True},
        )
    assert seen and set(seen) == {DSN}


def test_create_app_reads_the_process_environment(
    monkeypatch: pytest.MonkeyPatch
) -> None:
    for key, value in _env().items():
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
