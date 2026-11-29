# Day backend scaffold

Use CPython 3.12.16 and uv 0.13.9, then run these commands from `backend/`. Install the pinned interpreter with `uv python install 3.12.16` if your platform has a compatible distribution. If you manage Python separately, ensure the exact interpreter is discoverable before syncing.

```sh
uv lock --check
uv sync --locked
uv run --locked python -m pytest
```

Start the development server on loopback:

```sh
uv run --locked uvicorn day_backend.main:app --host 127.0.0.1 --port 8000
```

In another terminal, run `curl -fsS http://127.0.0.1:8000/healthz`. The expected response is `{"status":"ok"}`. Stop the server with Ctrl-C. The health route needs no configuration or external services.

The [toolchain baseline](../docs/development/toolchain-baseline.md) records the selected versions and compatibility evidence. The Starlette constraint preserves the reviewed 1.10.0 transitive resolution for the HTTPX2 test client. Keep lock updates reviewed and use `--locked` for routine setup.

## Opt-in PostgreSQL integration tests

The ordinary HTTP suite above runs without Docker or the PostgreSQL dependency group. The integration suite requires Docker Engine 28 or newer for localhost port isolation and uses a local Linux server through the fixed Unix socket `/var/run/docker.sock`. Use a Docker CLI account that already has access to that socket.

Check the Docker server architecture and pre-pull its pinned PostgreSQL 17.12 image. Use the server architecture even if the shell reports a different architecture.

```sh
docker --host unix:///var/run/docker.sock info --format '{{.OSType}}/{{.Architecture}} {{.ServerVersion}}'

# Linux amd64 (x86_64)
docker --host unix:///var/run/docker.sock pull --platform linux/amd64 \
  docker.io/library/postgres:17.12-bookworm@sha256:8d174ddfb292f26b6ec8d97f55d944ccab547fa8bfe9e4fd3c24afdc819ee423

# Linux arm64 (aarch64)
docker --host unix:///var/run/docker.sock pull --platform linux/arm64 \
  docker.io/library/postgres:17.12-bookworm@sha256:783f838eb1cd91c8371dca3569c21c4eed2df03e18fbc430240ab36a5e030e9e
```

From `backend/`, install the opt-in dependencies and run the suite explicitly.

```sh
uv sync --locked --group postgres
uv run --locked --group postgres python -m pytest -W error integration_tests
```

### B01 meetup persistence tests and local demo

The accepted B01 PostgreSQL integration tests live under `backend/integration_tests/b01/` and run with the same opt-in `postgres` group and disposable Linux Docker PostgreSQL 17.12 harness (`uv run --locked --group postgres python -m pytest -W error integration_tests/b01`). Application-service and migration-runner unit checks run in the default suite (`uv run --locked python -m pytest -W error tests/test_meetup_application_service.py`) without requiring Docker or `psycopg`.

To run the repeatable local demonstration against an explicitly selected disposable PostgreSQL 17.12 database (never automatic on app startup):

```sh
uv run --locked --group postgres python demo_b01.py --dsn "<disposable-postgres-dsn>"
# or pass the DSN via an environment variable name:
uv run --locked --group postgres python demo_b01.py --env-dsn DAY_DEMO_DSN
```

Migrations in `backend/migrations/` are applied explicitly by `day_backend.adapters.postgres.migrations.apply_migrations`; importing `day_backend` or starting Uvicorn does not migrate or connect to PostgreSQL. See [the B01 persistence specification](../docs/data/b01-meetup-persistence.md), [the architecture diagrams](../docs/architecture/diagrams.md), and the [Backend](../docs/agents/backend.md) and [Data](../docs/agents/data.md) role boundaries.

### Connected-slice transport and development server

The connected vertical slice exposes FastAPI routes (`day_backend.transport.app:create_slice_app`) over `MeetupParticipationService` and a fail-closed `AccessBoundary`, documented separately from the frozen historical OpenAPI at [the connected-slice contract](../docs/api/b01-connected-slice-openapi.yaml). Missing production authentication fails closed (`503 authentication_unavailable` / `401 authentication_required`); `day_backend.main:app` (`/healthz` only) remains unchanged.

For local development or emulator testing only, `dev_slice_server.py` wires HMAC-signed dev Bearer tokens and dev-only fixture controls against either an explicitly selected disposable PostgreSQL DSN or an explicit `DEV_ONLY_IN_MEMORY` store (never a substitute for PostgreSQL proof):

```sh
uv run --locked --group postgres python dev_slice_server.py --dsn "<disposable-postgres-dsn>"
# Or UI/transport local dev without Docker PostgreSQL:
uv run --locked python dev_slice_server.py --in-memory
```

Each pytest session creates a uniquely named and labeled container with `--pull=never`, a Docker-assigned port bound to `127.0.0.1`, and database storage in tmpfs, then starts it separately. The fixture generates disposable credentials and uses synthetic test data. Run it without a DSN. Docker calls and readiness waits are bounded. Teardown matches the exact container name and session label, then force-removes that container and its anonymous volumes.

If startup fails, check socket access, the server version, the architecture and the matching pre-pull. If a test process is forcibly terminated or cleanup fails, list test containers with `docker --host unix:///var/run/docker.sock ps -a --filter label=day.test.postgres`. Set `test_container_name` to the exact name from the interrupted run and verify that the matching container's `day.test.postgres` label equals that name. Remove that container alone with `docker --host unix:///var/run/docker.sock rm -f -v "$test_container_name"`.

## Opt-in foundation checks

From `backend/`, use the pinned Python and uv to check the frozen API design and scaffold boundaries.

```sh
uv lock --check
uv run --locked --group quality python -m pytest -W error foundation_tests
```

The quality group adds PyYAML for local structural checks. The default HTTP suite runs without this group or the PostgreSQL group. Contract checks and negative examples exercise document structure. They do not verify proposed API behavior, and they do not fetch external references. The frozen OpenAPI file remains the source of truth for these tests.

## Android APK checks on the host

Use the [Android setup guide](../android/README.md) to configure the approved JDK and SDK. Export `ANDROID_HOME`, confirm Build Tools 35.0.0 are installed, and run `./gradlew :app:assembleDebug :app:lintDebug` from `android/`. The checks inspect the resulting `android/app/build/outputs/apk/debug/app-debug.apk` with the SDK's `aapt`.

From `backend/`, run:

```sh
uv run --locked python -B -m pytest -W error ../android/tests
```

These checks inspect the built package, launcher, SDK levels and permissions without an emulator. Device startup and accessibility behavior require separate runtime checks. Both suites above are local commands. The CI activation gate is documented in the [B10 verification record](../docs/development/reviews/b10-ci.md).
