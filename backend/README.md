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

### Nonce limits and cleanup (issue #25)

`POST /auth/v1/auth/nonce` is budgeted so repeated calls from one IP (or one account) cannot fill `auth_nonces`. This does not bound total table size against an attacker using many IPs or a large IPv6 range; only the per-bucket budget and bounded cleanup limit growth. `recovery_start` (no login) is counted per hashed client IP; requests with a blank or missing IP share one `unknown` bucket, while a non-IP transport name (`peer:<name>`, set by the server's connection, not the client) gets its own bucket. `link_google` / `new_device_backup` are counted per hashed account id. Over budget returns `429 rate_limited`, and the rejected call still counts. Spoofed `X-Forwarded-For` is ignored unless the peer is in the trusted-proxy list, so set that list before putting a proxy in front. Each successful call also deletes a bounded batch of expired nonces and old nonce counters; with no scheduler, old rows stay until new requests arrive.

| Env var (dev server; restart to apply) | Default | Range |
|---|---|---|
| `DAY_NONCE_MAX_PER_IP_WINDOW` | 10 | 1-1000 |
| `DAY_NONCE_MAX_PER_ACCOUNT_WINDOW` | 20 | 1-1000 |
| `DAY_NONCE_RATE_WINDOW_SECONDS` | 3600 | 60-86400 |
| `DAY_NONCE_PURGE_BATCH` | 200 | 1-1000 |
| `DAY_NONCE_PURGE_GRACE_SECONDS` | 3600 | 0-86400 |
| `DAY_NONCE_GOOGLE_SIGNIN_MAX_PER_IP_WINDOW` | 10 | 1-1000 |

Impact: users sharing one mobile-network IP share the IP budget, so a busy shared IP can be blocked for up to one window. Watch 429s on this route and raise `DAY_NONCE_MAX_PER_IP_WINDOW` if real users are hit. Real production startup must call `nonce_policy_overrides_from_env` the same way (none exists yet). IPv6 clients are budgeted by their /64 and IPv4-mapped IPv6 by the IPv4 address. The `DAY_NONCE_*` loader is wired only into `dev_slice_server.py`; a production entry point must apply it itself. If the trusted-proxy list is wrong or empty behind a proxy, all users share one bucket, so 10 recovery nonces per hour would block everyone: verify the proxy config before launch. A client can use up to twice the limit across a window boundary. There is no global cap on purpose: one attacker could fill it and block recovery for everyone.

### Google-first pilot sign-in (issue #61, D-046)

Only while `DAY_PHONE_VERIFICATION_ENABLED=false` (`AuthPolicyConfig.phone_verification_required=False`): `POST /auth/v1/signin/google/nonce` and `POST /auth/v1/signin/google` create or sign in a Google-only account with no profile, and `POST /auth/v1/profile/complete` sets name, private date of birth and the 18+ declaration once. Until then the access state is `profile_incomplete`: browsing meetups works, joining is blocked. The Google nonce has its own per-IP budget (`DAY_NONCE_GOOGLE_SIGNIN_MAX_PER_IP_WINDOW`). OTP request routes refuse immediately while phone verification is off. With the setting on, the Google sign-in routes return `403 google_signin_disabled` and behavior is unchanged. **Do not turn phone verification on while Google-only accounts exist until issue #66 (add a phone to a Google-only account) is merged.**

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
