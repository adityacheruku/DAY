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

The ordinary HTTP suite above runs without Docker or the PostgreSQL dependency group. The integration suite uses Docker on a local Linux server through the fixed Unix socket `/var/run/docker.sock`. Use a Docker CLI account that already has access to that socket.

Check the Docker server architecture and pre-pull its pinned PostgreSQL 17.12 image. Use the server architecture even if the shell reports a different architecture.

```sh
docker --host unix:///var/run/docker.sock info --format '{{.OSType}}/{{.Architecture}}'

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
uv run --locked --group postgres pytest integration_tests
```

Each pytest session starts a uniquely named container with `--pull=never`, a Docker-assigned port bound to `127.0.0.1`, and database storage in tmpfs. The fixture generates disposable credentials and uses synthetic test data. Run it without a DSN. Docker calls and readiness waits are bounded. Teardown stops and removes the session's container when pytest can finish cleanup.

If startup fails, check socket access, the server architecture and the matching pre-pull. If a test process is forcibly terminated or its cleanup fails, use `docker --host unix:///var/run/docker.sock ps -a` to identify and verify the exact container name from that run, then remove that container alone with `docker --host unix:///var/run/docker.sock rm -f "$test_container_name"` after setting `test_container_name` to that name.
