# B09 disposable PostgreSQL test harness

AP-009 authorizes B09 after the reviewed B08 merge. Medium risk, Moderate requested and inherited agent execution. Read AGENTS, phase status, decision register, backlog, the B06 baseline, its infrastructure research and the B08 evidence.

| Role | Isolated worktree | Write ownership |
| --- | --- | --- |
| Data | /workspace/day-b09-data | Only backend/integration_tests/conftest.py. Local Docker fixture, verified PostgreSQL 17.12 platform digests, disposable credentials and bounded startup/cleanup. |
| Backend | /workspace/day-b09-backend | Only backend/pyproject.toml and backend/uv.lock. Opt-in postgres dependency group with Psycopg binary 3.3.9. Preserve the B08 pins and dependency scope. |
| Infrastructure | /workspace/day-b09-infra | Only backend/README.md. Local Docker startup/shutdown, environment limits, repeatability and cleanup. |
| Quality | /workspace/day-b09-quality | Only backend/integration_tests/test_postgres.py. Connection/version, commit, rollback, isolation and unavailable PostgreSQL tests. Run integrated checks and verify cleanup and repeats. |
| Independent Reviewer | /workspace/day-b09 | Read-only review of integration and execution evidence. |
| Manager | /workspace/day-b09 | Candidate integration, review corrections, governance, evidence, and PR publication. |

Use a new unique Docker container per pytest session, the approved child manifest for Linux amd64 or arm64, loopback random port, random per-run password, tmpfs data, bounded Docker calls and connection waits. Check PostgreSQL server version, use a fresh connection per test and explicit transactions with synthetic temporary tables. Fixture teardown removes only its container on success and failure. Use local Docker socket only. Tests are explicit via the integration_tests path.

Worker commits are confined to assigned files and are not pushed. No production DSN or data, domain tables, API or app behavior, migrations, frozen contract edits, cloud provisioning, CI or B10–B12. Save actual command results and limitations. B09 is delivered as an open PR after independent acceptance and awaits human merge approval.

## Handoff

The scoped fixture, dependency lock, guide and tests passed on Linux amd64. Quality verified repeatability, connection refusal and teardown on failure. See the [verification and review record](../reviews/b09-postgres.md). The PR is the stopping point pending human merge approval.
