# B08 backend scaffold evidence

AP-008 authorizes B08 only. The user accepted B07 and approved merging PR #1 at aec73ccc63ebcf4b0458ad5ac9319a7266cbd639 contingent on its unchanged head and mergeability. GitHub reported an exact head match and mergeable status. The merge used that expected head and returned cddf3910d266bcc84fad3df64f2dc955540c8be6. The Manager fetched main, verified ancestry and compared the Android tree against the reviewed head byte for byte. Acceptance and B08-only authorization were then published to main at 63cb472b3fa199ab49df9372eae25b15d9f241a3.

| Role | Execution identity | Scope |
| --- | --- | --- |
| Backend | /root/b06_backend | One application file in work/b08-app, commit 87dc2bf804c168edf147334cbf3d70ae864aefe5. |
| Infrastructure | /root/b06_infra | Five lock, configuration and setup files in work/b08-infra, commit 3477ce53c323589fb07ea3bb8871f969d3755775. |
| Quality | /root/quality_smoke_worker | One test file in work/b08-quality, commit cf70baaff40fa5fa97640546d48db437da7918a7. Executed the integrated candidate without tracked edits. |
| Independent Reviewer | /root/independent_foundation_review | Read-only review of the integrated source, tests, lock and evidence, separate from implementers and Manager. |

Moderate capability was requested with inherited agent execution. Exact worker model IDs, model switching and costs were not independently verified. At most two workers ran concurrently. The isolated worktrees kept source and indexes separate. Worker commits were checked against their allowlists and integrated on the B08 branch for review.

## Executed checks

- Infrastructure generated the lock and ran `uv lock --check` and `uv sync --locked` with uv 0.13.9 and CPython 3.12.16 using isolated cache and virtual environment paths. It verified FastAPI 0.165.0, Uvicorn 0.54.0, Starlette 1.10.0, pytest 9.2.0 and HTTPX2 2.16.2. The 25-entry lock uses PyPI and hashed artifacts from files.pythonhosted.org.
- Manager ran `uv lock --check --python <exact-interpreter>`, `uv sync --locked --no-dev --python <exact-interpreter>`, then `uv run --locked --no-dev --python <exact-interpreter> python -W error -c <import-and-route-check>`. The import passed on Python 3.12.16 and listed only /healthz. `uv pip check --python <production-venv>/bin/python` confirmed all 14 installed packages were compatible.
- Static checks covered local Markdown links, whitespace, worker path ownership, approved dependency versions, official artifact sources and SHA-256 metadata, and the frozen OpenAPI checksum `f39e36a7d4ae7014207e56905a2463703035bd6284d3720e2324778487f3333b`. Android and the frozen contract matched the fetched main baseline.

- Quality ran `uv lock --check`, `uv sync --locked`, `uv run --locked --python <exact-interpreter> pytest -q -W error -o cache_dir=<temporary-path>`, and `uv pip check --python <test-venv>/bin/python`. All ten TestClient tests passed in 0.55 seconds without warnings. The test environment had 22 compatible installed packages. The first lock check encountered a read-only default uv cache, then passed with `UV_CACHE_DIR` set to a writable temporary directory.

- Quality and Manager separately launched the pinned Uvicorn process on an ephemeral loopback port. The Manager used `python -m uvicorn day_backend.main:app --host 127.0.0.1 --port 56087 --lifespan on` in the runtime-only environment. The real HTTP request returned 200 with exact JSON `{"status":"ok"}`. After SIGTERM, logs confirmed completed application shutdown and the process terminated with code -15. Quality also verified its listener closed.

The first temporary interpreter setup completed with two bootstrap warnings, a deprecated uv TLS environment flag and a PATH symlink that could not be created under the read-only home directory. The installed interpreter was invoked by its full path. Locked verification used the supported system certificate setting. Validation is for Linux x86_64 and loopback execution. Database, production deployment and cross-platform runtime verification are outside B08.

## Independent review

The independent reviewer accepted candidate 6a94a51f3740eee10043973c9d758e8cc729fedc and the execution evidence with no actionable findings. The reviewer independently checked worker scope, the health-only ASGI surface, disabled documentation endpoints, dependency groups and the locked Starlette version, and verified directly published URLs and SHA-256 values for FastAPI, Uvicorn, Starlette, pytest and HTTPX2. The reviewer verified frozen OpenAPI and Android integrity. The PR is ready for human review.

See the [task contract](../tasks/b08-backend.md) and [setup commands](../../../backend/README.md).

AP-009 records human acceptance. [PR #2](https://github.com/adityacheruku/DAY/pull/2) merged at 2f9cfec60e6e25436c21e80a7f7d66c3ae593162 with the reviewed head. The fetched remote main contained that head and an identical backend tree.
