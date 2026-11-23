# DAY-SMOKE-01 — Minimal session-entry checklist

- Objective: exercise one bounded documentation Manager–worker–reviewer cycle by adding a concise navigation checklist, without changing policy.
- Assigned agent: Quality documentation worker; actual execution identity at dispatch. Requested capability Lightweight; supported inherited execution fallback permitted and must be disclosed; exact model/cost only if exposed.
- Priority/risk: P2 / Low. Independent review is explicitly required by AP-005 despite the normal low-risk Manager-review minimum.
- Dependencies: AP-004/AP-005, committed current authority and this contract, isolated branch/worktree rooted in the setup commit.
- Inputs: AGENTS; agent handbook/delegation/session protocol; phase status/register/backlog/gates; accepted baseline verification.
- Allowed files: only new `docs/development/session-entry-checklist.md` and this task's Completion report section, in the worker worktree. Manager retains exclusive ownership of main/shared state.
- Allowed Git actions: inspect own worktree/branch/status/diff, stage exactly these two paths, make one documentation commit and report SHA. No main checkout, merge, push, remote/config changes or other file writes.
- Restricted: all other source/spec/governance/report files, frozen OpenAPI, hidden metadata edits, product decisions, app/configuration/CI/migrations/providers/infrastructure, Phase 2B.
- Expected output: checklist of at most 35 lines linking AGENTS, phase status, register, backlog, approval gates and delegation protocol; six ordered entry steps and a short exit/handoff reminder. Summarize existing policy; do not invent rules or decisions.
- Acceptance criteria: exactly those two changed paths; valid relative links; six ordered steps cover authority/status, decisions, backlog/dependencies, Git changes/isolation, blockers/approvals, and authorized task assignment; no secrets/product state invented; parent/setup and own branch identified.
- Tests: own Git status/branch; link readback; line and step count; `git diff --check`; staged path allowlist; frozen OpenAPI checksum unchanged.
- Approval requirements: AP-005 only; no extra scope. If worker execution prohibits writes, report unavailable rather than fabricate exercise success.
- Review path: distinct reviewer reads actual worker commit before Manager integrates; correction ownership remains worker.
- Completion condition: one actual scoped worker commit, structured evidence, distinct review, Manager verification/integration and state update. A commit alone does not approve Phase 2B.

## Completion report

Pending worker dispatch. Worker records identity, requested versus actual model exposure, starting commit/branch/worktree, files changed, exact checks/results/limitations, and handoff. Own final commit SHA belongs in the returned report/Manager evidence to avoid self-referential commit content.
