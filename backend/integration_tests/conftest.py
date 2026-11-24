"""Disposable PostgreSQL fixtures for the opt-in integration tests."""

import os
import secrets
import subprocess
import time
from collections.abc import Iterator
from dataclasses import dataclass, field

import psycopg
import pytest


_DOCKER = ("docker", "--host", "unix:///var/run/docker.sock")
_IMAGE = "docker.io/library/postgres"
_DIGESTS = {
    "amd64": "sha256:8d174ddfb292f26b6ec8d97f55d944ccab547fa8bfe9e4fd3c24afdc819ee423",
    "arm64": "sha256:783f838eb1cd91c8371dca3569c21c4eed2df03e18fbc430240ab36a5e030e9e",
}
_SERVER_VERSION = 170012
_READINESS_TIMEOUT = 45
_CONTAINER_LABEL = "day.test.postgres"
_LOOPBACK = "127.0.0.1"


@dataclass(frozen=True)
class _PostgresServer:
    port: int
    user: str
    password: str = field(repr=False)

    def connect(self) -> psycopg.Connection:
        """Open a fresh, bounded connection to the published test port."""
        with pytest.MonkeyPatch.context() as environment:
            environment.delenv("PGSERVICE", raising=False)
            return psycopg.connect(
                host=_LOOPBACK,
                hostaddr=_LOOPBACK,
                port=self.port,
                dbname="day_test",
                user=self.user,
                password=self.password,
                connect_timeout=2,
                sslmode="disable",
                gssencmode="disable",
                channel_binding="disable",
                require_auth="scram-sha-256",
                target_session_attrs="any",
                options="-c statement_timeout=3000",
            )


def _docker(*arguments: str, stage: str, password: str | None = None) -> str:
    environment = os.environ.copy()
    environment.pop("DOCKER_CONTEXT", None)
    environment.pop("DOCKER_HOST", None)
    if password is not None:
        environment["POSTGRES_PASSWORD"] = password

    try:
        result = subprocess.run(
            [*_DOCKER, *arguments],
            env=environment,
            capture_output=True,
            text=True,
            timeout=15,
            check=False,
        )
    except OSError:
        pytest.fail(f"Cannot run the local Docker CLI to {stage}.", pytrace=False)
    except subprocess.TimeoutExpired:
        pytest.fail(f"Local Docker timed out while attempting to {stage}.", pytrace=False)

    if result.returncode:
        pytest.fail(f"Local Docker could not {stage}.", pytrace=False)
    return result.stdout.strip()


def _image_platform() -> tuple[str, str]:
    daemon = _docker(
        "info",
        "--format",
        "{{.OSType}} {{.Architecture}} {{.ServerVersion}}",
        stage="contact /var/run/docker.sock (start local Docker and check access)",
    )
    parts = daemon.split()
    if len(parts) != 3:
        pytest.fail("Local Docker did not report its platform and version.", pytrace=False)
    operating_system, architecture, version = parts
    major = version.partition(".")[0]
    # Older Docker releases could expose localhost-published ports on the LAN.
    if not major.isdecimal() or int(major) < 28:
        pytest.fail(
            "Use a local Docker Engine 28 or newer for loopback-only publishing.",
            pytrace=False,
        )

    architecture = {"x86_64": "amd64", "aarch64": "arm64"}.get(architecture, architecture)
    if operating_system != "linux" or architecture not in _DIGESTS:
        pytest.fail(
            "The PostgreSQL fixture requires a Linux amd64 or arm64 Docker daemon.",
            pytrace=False,
        )
    return f"linux/{architecture}", f"{_IMAGE}@{_DIGESTS[architecture]}"


def _published_port(container: str) -> int:
    output = _docker(
        "port", container, "5432/tcp", stage="read the fixture's published port"
    )
    host, separator, port = output.partition(":")
    if host != _LOOPBACK or not separator or not port.isdecimal() or not 1 <= int(port) <= 65535:
        pytest.fail(
            "Docker did not report a single IPv4 loopback port for PostgreSQL.",
            pytrace=False,
        )
    return int(port)


def _wait_for_postgres(server: _PostgresServer) -> None:
    deadline = time.monotonic() + _READINESS_TIMEOUT
    while time.monotonic() < deadline:
        try:
            with server.connect() as connection:
                if connection.info.server_version != _SERVER_VERSION:
                    pytest.fail("The fixture server must be PostgreSQL 17.12.", pytrace=False)
                connection.execute("SELECT 1")
        except psycopg.OperationalError:
            time.sleep(0.25)
        else:
            return
    pytest.fail(
        "PostgreSQL did not accept an authenticated loopback connection before the readiness deadline.",
        pytrace=False,
    )


def _remove_container(container: str) -> None:
    # Discover by our unique label, even when the create command failed after reaching Docker.
    owned = _docker(
        "container", "ls", "--all", "--quiet",
        "--filter", f"label={_CONTAINER_LABEL}={container}",
        "--filter", f"name=^/{container}$",
        stage=f"find test container {container} for cleanup",
    ).splitlines()
    if len(owned) > 1:
        pytest.fail("Docker reported multiple matching containers during cleanup.", pytrace=False)
    if owned:
        _docker(
            "container", "rm", "--force", "--volumes", *owned,
            stage=f"remove test container {container}",
        )


@pytest.fixture(scope="session")
def postgres_server() -> Iterator[_PostgresServer]:
    platform, image = _image_platform()
    run_id = secrets.token_hex(16)
    container = f"day-test-postgres-{run_id}"
    user = f"day_{run_id}"
    password = secrets.token_urlsafe(32)
    try:
        _docker(
            "create",
            "--pull=never",
            "--platform", platform,
            "--name", container,
            "--label", f"{_CONTAINER_LABEL}={container}",
            "--publish", f"{_LOOPBACK}::5432",
            "--tmpfs", "/var/lib/postgresql/data:rw,size=256m",
            "--env", "POSTGRES_DB=day_test",
            "--env", f"POSTGRES_USER={user}",
            "--env", "POSTGRES_PASSWORD",
            "--env", "POSTGRES_HOST_AUTH_METHOD=scram-sha-256",
            image,
            stage=f"create the PostgreSQL fixture (pre-pull {image} for {platform})",
            password=password,
        )
        _docker("start", container, stage="start the PostgreSQL fixture")
        server = _PostgresServer(_published_port(container), user, password)
        _wait_for_postgres(server)
        yield server
    finally:
        _remove_container(container)


@pytest.fixture
def pg_connection(postgres_server: _PostgresServer) -> Iterator[psycopg.Connection]:
    with postgres_server.connect() as connection:
        yield connection
