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
