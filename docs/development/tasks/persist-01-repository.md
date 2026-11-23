# DAY-PERSIST-01 — Preserve and persist the accepted documentation baseline

- Objective: establish verified local Git history and private GitHub persistence without losing or overwriting existing Day content.
- Assigned agent: Manager `/root`, Infrastructure integration responsibility; inherited exact model identifier undisclosed. Capability Moderate; priority P1; risk Medium.
- Dependencies: user's Phase 2A human acceptance AP-004 and bounded repository/smoke authorization AP-005, both 2026-11-23. These supersede the earlier no-Git task restriction only for the named work.
- Inputs: all 49 accepted Phase 2A files, AGENTS, phase status/register/backlog, historical validation/review evidence and current Git/GitHub observations.
- Allowed files/actions: local Git initialization/history; private `adityacheruku/Day` creation/read/push if permitted; Manager-owned AGENTS/README/governance/backlog; new persistence/smoke task and evidence Markdown; isolated documentation worktree after Git exists.
- Restricted: overwriting existing remote history/files, force push, changing visibility to public, token persistence/output, frozen OpenAPI changes, app/build/CI/migrations/provider/infra changes, resolving blocked product decisions, Phase 2B execution.
- Expected output: exact 49-file initial commit with content verification, private remote verification or explicit permission blocker, acceptance/current authority recorded and reproducible local/remote evidence.
- Acceptance: original paths/bytes preserved in baseline commit; frozen checksum unchanged; current branch/commit/tree/worktree state verified; remote visibility and exact refs checked before claiming a push; no false completion for unavailable remote.
- Tests: file SHA-256 manifest/archive; Git tree/blob comparisons, fsck, status/log; GitHub login and repository metadata; non-interactive network-enabled read/write checks only against intended private remote.
- Approval requirements: AP-005 authorizes this activity, not feature implementation or paid resources. Request user action for repository creation/authentication if current integration cannot perform it.
- Review path: independent reviewer covers smoke output and persistence/authority evidence; Manager owns integration and any shared-state corrections.
- Completion condition: local baseline and documentation smoke verified; remote task is done only after private visibility and pushed baseline/refs are independently read back, otherwise remains blocked with exact user action.

## Completion report

Complete. All 49 accepted files were backed up/hashed and committed exactly at `6f8dc8793b2a063c70ffe449308f5be7cc8726cc`; annotated tag `phase-2a-accepted` preserves that baseline. GitHub creation was denied to the integration; the user supplied DAY and updated app access. Fresh connector/CLI/Git checks confirmed a private empty repository with permission before non-force publication. Main/tag pushes and remote ref readback succeeded. A fresh remote bare clone verified all 49 baseline blobs against pre-mutation hashes; Git fsck passed. No existing Day file or remote history was overwritten.

Distinct reviewer `/root/independent_foundation_review` verified baseline bytes, setup scope and smoke integration eligibility, without edits or network checks. Manager performed the actual network/content verification. Frozen contract unchanged; no Phase 2B, application, provider or infrastructure work. See [actual evidence](../reviews/persistence-and-smoke.md). State: done; final evidence/state records are committed separately after the verified baseline and smoke checkpoints.
