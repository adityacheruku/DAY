# B10 CI verification and review

AP-010 accepted B09 and authorized B10. GitHub reported PR #3 mergeable at the reviewed head f4749f47cf6158c9cd27331a1c4ef79717072b53. The conditional merge returned 2f9e62cec67f87614d304d058115f7cf9947da86. The Manager fetched main, verified ancestry and confirmed an identical tree. The acceptance record was published on main at 7c0b60ade8eb95b61574b8eae0e21ee7cd8f01f4.

## Dispatch and cost

The three workflows use manual dispatch, the trusted main ref, and an explicit repository variable DAY_CI_ENABLED=true. Opening or merging the PR schedules no jobs. Billable use remains unverified. GitHub returned HTTP 403 on the integration's repository Actions policy and account billing usage queries. Actions run listing returned zero runs before publication. No GitHub Actions jobs were dispatched, no quota was consumed by B10, and no activation setting was changed.

Before activation, a repository administrator must verify that standard GitHub-hosted jobs fit the available included quota with no overage, or obtain explicit approval for any charges. Once authorized and merged, enable the repository variable and dispatch only the needed workflow from main. Clear the variable to disable job execution. Use the existing standard hosted VM. PostgreSQL also requires Linux amd64, local Docker Engine 28+ and a clean harness label namespace. An unsuitable runner reports a skip. A test or cleanup failure after the probe succeeds fails the job.

## Orchestration and verification

| Role | Actual activity |
| --- | --- |
| Infrastructure /root/b06_infra | Staged the two Android and Python workflows in work/b10-infra and reported official release and JDK asset pins. The worker handle was unavailable after resume. The Manager imported the exact two-path staged patch at 1908561, preserving the worker worktree. |
| Android /root/b06_android | Ran the pinned wrapper on the exact B06 Temurin JDK and Android SDK in work/b10-android. The Manager read back the worker's logs and compared the integrated workflow to the versions and local commands. |
| Backend /root/b10_backend | Independently checked the Python workflow and ran the locked default HTTP suite in an isolated runtime. |
| Quality /root/b10_quality | Committed the PostgreSQL workflow at c7f441e680c51b0be5b8f0d542921b544c845912, then verified it locally. |
| Independent Reviewer /root/b10_reviewer | Read-only review of integrated candidate 5d390a0a43ee577353be73f5abff635ebb809514 and execution evidence. |

Moderate capability was requested and execution was inherited. Worker costs and model switching were not measured. Each role used a separate worktree with disjoint write ownership. Manager did not dispatch a GitHub job.

| Check | Where | Actual result |
| --- | --- | --- |
| Workflow syntax and scripts | Local | All three files passed actionlint 1.7.9 and extracted Bash scripts passed `bash -n`. Local static checks verified manual triggers, main and enable gates, contents-read permission, no cache and no persisted credentials. |
| Android wrapper and SDK | Local | Exact Gradle 8.13 and Temurin 17.0.21.1+2. Wrapper JAR and distribution hashes matched upstream, with SDK API 36 revision 2 and Build Tools 35.0.0. |
| Android dependency, build and lint | Local | `:app:dependencies --configuration debugRuntimeClasspath` passed. `:app:assembleDebug :app:lintDebug` succeeded, 48 tasks executed. Offline lint reported zero errors and two existing warnings, data extraction rules and missing launcher icon. Initial daemon socket access required a scoped network invocation. Analytics and native symbol stripping warnings did not fail the build. |
| Python | Local | CPython 3.12.16 and uv 0.13.9, `uv lock --check`, `uv sync --locked`, and `uv pip check` passed. Default `python -m pytest -q -W error tests` passed 10 tests. All 22 packages were compatible. Psycopg was absent. |
| PostgreSQL and cleanup | Local | Executed probe script with a simulated hosted marker against Docker 29.9.2/Linux amd64 and inspected the exact pinned image. Locked opt-in install passed, 24 packages. `python -m pytest -W error integration_tests` passed five tests in 6.67 seconds. Extracted cleanup step found zero harness containers. Synthetic self-hosted and inaccessible-socket cases emitted explicit skips and no ready output. A synthetic leftover caused cleanup to exit 1. |
| Hosted runner jobs | GitHub Actions | Zero runs or dispatches. Runner image initialization, SDK installation and hosted Docker behavior remain unverified. |

Checks did not change application source, dependency locks, Android configuration, or the frozen OpenAPI bytes. The action pins match upstream checkout v7.0.1 and setup-uv v10.4.0 release tags.

## Independent review

The independent reviewer accepted the integrated candidate and evidence with no actionable findings. The reviewer independently validated syntax, official action release tags and inputs, job gates and permissions, cache and credential boundaries, the local Docker probe and cleanup signals, and the source and contract diff. Review was read-only and separate from implementation.

See the [task contract](../tasks/b10-ci.md). B10 awaits human approval before merge. B11 and B12 remain unstarted.

AP-011 records human acceptance. [PR #4](https://github.com/adityacheruku/DAY/pull/4) merged at 95dd0ef87cc7e1b1845778c4b84f7cb6e19b1840. The fetched remote main contained the approved head and identical tree. Android, backend and frozen OpenAPI matched the pre-B10 baseline. This merge schedules no jobs and does not authorize CI activation.
