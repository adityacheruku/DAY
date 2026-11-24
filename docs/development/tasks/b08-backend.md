# B08 Python build and test scaffold

AP-008 authorizes B08 only after accepted B07. Medium risk. Moderate capability requested and inherited agent execution. Starting source baseline: B07 merge cddf3910d266bcc84fad3df64f2dc955540c8be6 plus acceptance documentation. Read AGENTS, current phase, decision register, backlog, B06 toolchain baseline and B07 evidence.

| Worker | Worktree | Write ownership and expected output |
| --- | --- | --- |
| Backend | /workspace/day-b08-app | Only backend/day_backend/main.py. Minimal FastAPI ASGI entry point day_backend.main:app, no I/O at import. GET /healthz returns JSON {"status":"ok"}. FastAPI disables docs, ReDoc and runtime OpenAPI routes for scaffold. |
| Infrastructure | /workspace/day-b08-infra | Only backend/pyproject.toml, uv.lock, .python-version, .gitignore and README.md. Exact CPython 3.12.16 and uv 0.13.9, FastAPI 0.165.0 and bare Uvicorn 0.54.0. Test group pytest 9.2.0 and HTTPX2 2.16.2. Keep the reviewed Starlette 1.10.0 resolution and record any transitive drift. Single uv lock. Safe loopback-only development command, no secrets or environment files. |
| Quality | /workspace/day-b08-quality | Only backend/tests/test_scaffold.py. Meaningful lifecycle/startup and HTTP checks for operational health, unsupported method and disabled docs/product routes. Run integrated candidate in an isolated environment and report exact evidence. |
| Independent Reviewer | /workspace/day-b08 | Read-only review of integration, dependency choices, architecture and privacy, test evidence and scope. |
| Manager | /workspace/day-b08 | Assemble candidate, verify test results and frozen contract, coordinate corrections, own records and reviewed PR. |

Workers may commit owned files only and may not push. Run uv lock --check, locked sync and pytest under the pinned runtime. Exercise Uvicorn startup, health HTTP and graceful shutdown locally on loopback. Record actual runtime and test results, checks, warnings and blockers. Retain only reviewed changes. Product APIs, identity, Postgres, CI, deployment, frozen contract changes and B09–B12 are out of scope. The B08 PR is the stopping point.

## Handoff

The three workers delivered separate scoped commits. The candidate passed locked installation, ten tests with warnings treated as errors, and a real loopback lifecycle check. The independent reviewer accepted the candidate and evidence without findings. See the [verification record](../reviews/b08-backend.md).
