# Day — Verification-Driven Multi-Agent Engineering (VME)

## Resume and authority

Read this file and [TASK_SPEC.md](TASK_SPEC.md) first; then current phase/decision register and relevant specifications only as needed. Historical evidence is consulted for concrete verification questions, not loaded routinely. Check Git state, actual access, pending ownership and recovery state before edits.

AP-018 adopts VME and authorizes the S2 cancellation pilot under the reviewed PR #9 proposal. S1 is accepted; PR #9 and documentation PR #10 are already merged. S3/S4 and the PR #10 batch remain unauthorized. Current user instructions supersede earlier workflow/report cadence within their scope. Preserve existing governance/history and decisions.

## Mandatory execution

Follow the [review and handoff standard](docs/agents/review-handoff-standard.md) when preparing batches, evidence and correction handoffs; it defines outcome/method/result reporting and verification claim limits.

- Think before coding: clarify the exact behavior, assumptions, failure cases and smallest surgical diff.
- Define executable success criteria in TASK_SPEC; write failing tests first where practical and record observed red/green evidence.
- Execute autonomous edit-test-fix loops; rerun focused checks after changes and integration/full checks after combining behavior.
- Activate only necessary agents using existing role definitions. Use fresh focused inputs for each slice. No model/cost/independence claims without evidence.
- Enforce isolated worktrees and exclusive file ownership. Parallel writers are allowed only for independent non-overlapping work; otherwise serialize ownership. The S2 pilot uses one writer for code and tests.
- Require distinct independent read-only review of actual code and executed evidence; high-risk domain work includes architecture/invariant review. Return corrections to the owner and verify closure.
- Authorization is batched, not tied to PR count. Within approved bounds perform routine corrections without intermediate human approvals. Escalate unresolved requirements, sensitive decisions, scope changes or unresolvable blockers only.

## Active contract and records

TASK_SPEC is the concise active execution contract: approved scope, assumptions, checks, owners, blockers and recovery state. Use one completion/measurement section there; concise worker messages replace repeated worker reports. Existing role/approval/governance documents remain references, not extra routine reporting obligations.

Update permanent phase/decision/approval/backlog records at milestone checkpoints, except critical decisions requiring immediate recording. Do not update repetitive documentation during routine implementation. Record actual tests, limitations and independent findings once. Distinguish files, commits, remote publication, runtime evidence and human acceptance.

For this pilot, one reviewed PR contains separate workflow and implementation commits. The user authorized resolving conflicts and merging PR #11 on 2026-11-26 (AP-019); this grants no S3/S4 authority. Do not infer implementation or merge authority from tests/reviewer recommendations.

## Product and architecture safeguards

- Day uses Kotlin/Compose Android and Python FastAPI/PostgreSQL, Clean Architecture. Pure domain modules remain independent of frameworks, transport and storage.
- Preserve approved B01 capacity/ownership/terminality/UTC rules and future plan-before-request lock order. Pure sequential tests cannot establish concurrent safety, durable uniqueness or atomic persistence.
- Minimum age 18+ is approved; assurance/public-age/identity contracts remain unresolved. Google/OTP/self-report do not prove adulthood. No DOB/documents or new verification collection inferred.
- Public profile attributes are name and age only. Keep phone/Google/session/verification details private. No photos, biometrics, gender inference or added personal data without approval.
- Google and OTP requirements remain as recorded; do not invent linking, recovery or eligibility policy. MVP excludes tickets/payments/advanced matching.
- Frozen docs/api/openapi.yaml must remain byte-identical; historical identity/profile contracts are not implementation-ready.
- Pilot excludes persistence, migrations, endpoints, authentication, UI, dependencies and S1 behavior changes. S3/S4 remain excluded.
- New sensitive product/privacy/public-contract decisions, destructive migrations, spending and production deployment require applicable human gates. Continue unaffected authorized work.
- Keep DAY_CI_ENABLED disabled/unset; no hosted dispatch without verified included quota or spending approval. No production deployment inferred.
- Preserve history, verify private repository before publication, never force-push, never log/store credentials in URLs/files. No destructive operations without authority.
