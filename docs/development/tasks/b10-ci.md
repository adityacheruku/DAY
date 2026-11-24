# B10 CI and build verification foundation

AP-010 authorizes B10 only after the reviewed B09 merge. Medium risk, Moderate capability requested with inherited agent execution. Read AGENTS, phase status, decision register, backlog, B06 toolchain and B07–B09 verification records.

| Role | Worktree | Ownership and checks |
| --- | --- | --- |
| Infrastructure | /workspace/day-b10-infra | Only .github/workflows/android.yml and python.yml. Minimal Android and Python validation with approved versions and verified immutable action SHAs. |
| Android | /workspace/day-b10-android | Read-only tracked files. Check infrastructure's Android workflow and run approved JDK/SDK, wrapper, dependency resolution, assembly and lint locally. |
| Backend | /workspace/day-b10-backend | Read-only tracked files. Verify pinned Python/uv, runtime dependency boundary, locked default sync and HTTP tests. |
| Quality | /workspace/day-b10-quality | Only .github/workflows/postgres.yml. Isolated hosted Docker probe, opt-in PostgreSQL job, cleanup and summary evidence. Validate integrated workflows and expected failure behavior. |
| Independent Reviewer | /workspace/day-b10 | Read-only independent review of integrated candidate and results. |
| Manager | /workspace/day-b10 | Integration, evidence, governance, private remote and reviewed PR. |

GitHub billing and Actions administration reads are unavailable to the integration. All three workflows are manual dispatch only and require the repository variable DAY_CI_ENABLED=true and the trusted main ref. Use a standard GitHub-hosted Ubuntu 24.04 runner. Neither PR creation nor merge schedules these checks. Do not enable or dispatch during B10 without no-additional-cost evidence. Use workflow contents read permission only, no persisted checkout credentials, secrets, deployment, external services or shared caches. PostgreSQL requires a separate disposable hosted VM with local Docker Engine 28+, Linux amd64 and exact B09 child digest. Skip when the probe finds an unsuitable runner and report why. Fail real setup/test problems once the probe succeeds.

Only assigned files may be committed by workers. Workers do not push. Manager records actual local and GitHub-hosted outcomes separately, checks frozen OpenAPI and unchanged app sources, integrates reviewed changes and opens the B10 PR without merging. No B11/B12, migrations, new product code or recurring paid resources.

## Handoff

Three gated workflows passed local static and subsystem checks. Independent review accepted the candidate without findings. See the [local and hosted result record](../reviews/b10-ci.md). The PR awaits human merge approval, and hosted dispatch awaits verified quota or explicit spending authorization.
