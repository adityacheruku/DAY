# B09 disposable PostgreSQL harness evidence

AP-009 accepted B08 and authorized B09 only. GitHub reported PR #2 mergeable at the approved head 993aa71db8a104d0be5bb493b80fcd18e71f66d5. The conditional merge returned 2f9cfec60e6e25436c21e80a7f7d66c3ae593162. The Manager fetched remote main, verified ancestry and compared the backend tree against the reviewed head. Acceptance and B09 authorization were published at b398da23a7138a46fb2dc43d76086c45c5d14312.

## Roles and isolation

The [task contract](../tasks/b09-postgres.md) assigns exact file boundaries and separate worktrees. Moderate capability was requested with inherited execution. Worker model routing and cost were not measured. Workers did not push their branches.

| Role | Execution identity | Scoped worker commits |
| --- | --- | --- |
| Data | /root/b06_android | b90869b (fixture only) |
| Backend | /root/b06_backend | 917cbe6 (pyproject and lock only) |
| Infrastructure | /root/b06_infra | ab76d8d and 1ad1713 (setup guide only) |
| Quality | /root/quality_smoke_worker | 58e7f73, fadd1ae and f5b4f36 (test file only) |
| Independent Reviewer | /root/independent_foundation_review | Read-only review, distinct from Manager and implementers |

The Manager assembled candidate f030f9f138de49376e9a225790fd79e46214121d for the final run and review.

## Executed checks

- The default Docker socket probe was denied by the shell sandbox. A scoped network and socket-read invocation reached the managed local daemon at version 29.9.2.
- The Manager retrieved the raw official PostgreSQL image index and checked its SHA-256 against the approved index digest. Both Linux child digests matched the B06 record. Docker pulled and inspected the amd64 child at `sha256:8d174ddfb292f26b6ec8d97f55d944ccab547fa8bfe9e4fd3c24afdc819ee423`. The arm64 child was verified in the index and was not run.
- Backend ran `uv lock --check` and `uv sync --locked --group postgres` with CPython 3.12.16 and uv 0.13.9. The PostgreSQL test environment loaded Psycopg binary 3.3.9. The existing package versions and runtime dependencies were preserved. Default locked sync installed 22 packages and excluded Psycopg. Manager ran the default pytest suite with warnings treated as errors and got ten passing tests.
- The Manager compared the frozen OpenAPI SHA-256 with `f39e36a7d4ae7014207e56905a2463703035bd6284d3720e2324778487f3333b` and checked Android and application source for an empty diff.

- Data ran an authenticated query on PostgreSQL 17.12 with the pinned amd64 image, tested fresh connection close, and observed no owned containers after normal teardown and an injected startup readiness failure. The smoke check set conflicting PostgreSQL and Docker environment variables and still used the intended local endpoints.

- Quality ran `uv lock --check`, `uv sync --locked --group postgres` and `uv pip check` in a new temporary environment. All 24 installed packages were compatible.
- Quality ran `uv run --locked --group postgres pytest -q -W error integration_tests` twice. Each run passed all five tests, in 8.13 seconds and 5.28 seconds respectively. The tests cover PostgreSQL 17.12 and a live query, explicit commit and rollback, temporary-table isolation between sessions, and connection refusal. Quality observed a different live container ID per run, Docker reported its removal afterward, and no harness-labeled containers remained.
- A focused unavailable-server test with PGHOSTADDR set to 127.0.0.2 and PGSERVICE set to a nonexistent synthetic name passed. The test confirmed the refused address and port match the reserved 127.0.0.1 endpoint. No external host was involved.
- A temporary pytest hook intentionally failed a test after fixture setup. Pytest returned the expected exit 1. Quality observed the live container and then verified its removal. The probe added no repository files.

- Quality withheld scoped Docker socket access and requested the live fixture. Pytest raised the expected setup error in 0.10 seconds with instructions to check local Docker socket access. The test was not skipped and no test container remained.

## Independent review

The independent reviewer accepted candidate f030f9f138de49376e9a225790fd79e46214121d and the execution evidence with no unresolved findings. B09-R1 (Medium) found that the unavailable-server probe could inherit PGHOSTADDR and PGSERVICE. Quality pinned the loopback host address, cleared PGSERVICE and asserted the exact refused address and port. The reviewer verified the corrected code and hostile-environment test.

The reviewer checked source boundaries, test isolation and transactions, precise container and anonymous volume cleanup, credential handling, pinned image metadata, lock scope and the newly locked PyPI artifact checksums. An independent read-only Docker query confirmed zero harness-labeled leftover containers. Tests exercise temporary-table and session isolation. Runtime coverage is Linux amd64 on Docker Engine 29.9.2. Recovery after SIGKILL or daemon failure remains a documented manual procedure.

See the [setup guide](../../../backend/README.md). This is a disposable Linux test harness for Docker Engine 28+ and a local Unix socket. No production database or external database address is used.

AP-010 records human acceptance. [PR #3](https://github.com/adityacheruku/DAY/pull/3) merged at 2f9e62cec67f87614d304d058115f7cf9947da86 with the approved head. The fetched remote main contained that head and an identical tree.
