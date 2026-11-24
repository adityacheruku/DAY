# B12 final foundation integration review

AP-012. High review capability requested with inherited execution. Verify integrated main following the approved PR #5 merge. Manager owns this contract, report, phase and backlog. Workers are read-only for all tracked files and use isolated worktrees, temp environments and ignored build outputs.

| Role | Worktree | Check boundary |
| --- | --- | --- |
| Android | /workspace/day-b12-android | Exact B06 wrapper and SDK, assemble, lint, APK metadata. Report device and release gaps. |
| Backend | /workspace/day-b12-backend | Exact Python and uv, default locked setup, HTTP tests and real loopback health/rejection/shutdown. |
| Data | /workspace/day-b12-data | Opt-in PostgreSQL suite, approved image/version, transactions, isolation and cleanup. |
| Quality | /workspace/day-b12-quality | Opt-in foundation and negative cases, repeatability and test-suite separation. |
| Infrastructure | /workspace/day-b12-infra | Static workflow security, immutable pins, activation and cost boundaries. |
| Independent Reviewer | /workspace/day-b12 | Read-only examination of source and evidence, findings and correction closure. |

Inputs include AGENTS, the phase and decision records, backlog, B06 toolchain and B07–B11 evidence. Each worker reports actual commands, outputs and scope limits. Manager confirms exact remote refs, integrated ancestry and frozen API hash and publishes the completed independent review in an unmerged documentation PR. No app, workflow, contract or source changes, domain implementation, paid work, hosted dispatch or future-stage authorization.

## Handoff

The four local suites passed 35 distinct cases on the integrated source revision. Read-only independent review verified the final evidence and noted an attribution correction for the interrupted Quality report, now closed. See the [B12 evidence and acceptance matrix](../reviews/b12-foundation.md). Stop for human acceptance.
