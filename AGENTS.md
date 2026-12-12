# Day — Verification-Driven Multi-Agent Engineering (VME)

## Resume and authority

Read this file and [TASK_SPEC.md](TASK_SPEC.md) first; then current phase/decision register and relevant specifications only as needed. Historical evidence is consulted for concrete verification questions, not loaded routinely. Check Git state, actual access, pending ownership and recovery state before edits.

The user authorized the 2026-12-11 India pilot rollout preparation plan with no paid services. PR #22 and B01 work are merged. Production deployment and provider activation remain separately gated. Current user instructions supersede earlier workflow/report cadence within their scope. Preserve existing governance/history and decisions.

## Mandatory execution

Follow the [review and handoff standard](docs/agents/review-handoff-standard.md) when preparing batches, evidence and correction handoffs; it defines outcome/method/result reporting and verification claim limits.

- Think before coding: clarify the exact behavior, assumptions, failure cases and smallest surgical diff.
- Define executable success criteria in TASK_SPEC; write failing tests first where practical and record observed red/green evidence.
- Execute autonomous edit-test-fix loops; rerun focused checks after changes and integration/full checks after combining behavior.
- Activate only necessary agents using existing role definitions. Use fresh focused inputs for each slice. No model/cost/independence claims without evidence.
- Enforce isolated worktrees and exclusive file ownership. Parallel writers are allowed only for independent non-overlapping work; otherwise serialize ownership. The S2 pilot uses one writer for code and tests.
- Require distinct independent read-only review of actual code and executed evidence; high-risk domain work includes architecture/invariant review. Return corrections to the owner and verify closure.
- Authorization is batched, not tied to PR count. Within approved bounds perform routine corrections without intermediate human approvals. Escalate unresolved requirements, sensitive decisions, scope changes or unresolvable blockers only.

## Local checks before pushing

Hosted CI is off, so checks run locally, chosen by impact. If a change fits two rows, use the stricter one.

| What changed | Before pushing | Who runs it |
|---|---|---|
| Docs, comments, wording | Nothing | - |
| Backend code | Backend tests | Agent |
| Database, migrations, sign-in, personal data, API contract | Backend and PostgreSQL tests | Agent |
| Android UI text or styling | Nothing; build before merging | User |
| Android logic, sign-in or build files | Build, lint and unit tests | User |
| Android screen flow | The above and a look on the emulator | User |
| Dependencies, or before a pilot release | Everything | Both |

- Backend tests, from `backend/`: `uv run --locked --group quality python -m pytest -W error tests foundation_tests`
- PostgreSQL tests, from `backend/`, against a disposable database: `uv run --locked --group postgres python -m pytest -W error integration_tests`
- Android, from `android/`: `.\gradlew.bat :app:assembleDebug :app:lintDebug :app:testDebugUnitTest`
- Agents do not run Android build or emulator commands; they give the user the commands.
- Each PR states what ran and what did not. A skipped hosted check is not a pass. A high-impact Android PR is not merged before the user's build result is in it.

## Self-check before review

Misses found in past reviews. Check the ones the change touches, including old code that a new flow now reaches.

- **Late replies:** before a late result changes the screen or session, check it belongs to the current session and the change still makes sense.
- **Ended session:** a 401 from any call, follow-up reads included, clears the session and returns to sign-in.
- **Inputs:** the chosen keyboard can type every character the field requires.
- **Tests:** a fake server checks the headers the real one needs. Name the wiring no test covers.
- **Library behaviour:** before claiming the app does not read or send something, check what the library does, or say it was not checked.

## Worktree cleanup

Remove a worktree once its work is finished: PR merged or closed, and no uncommitted or untracked files. Otherwise keep it.

## Active contract and records

TASK_SPEC is the concise active execution contract: approved scope, assumptions, checks, owners, blockers and recovery state. Use one completion/measurement section there; concise worker messages replace repeated worker reports. Existing role/approval/governance documents remain references, not extra routine reporting obligations.

Update permanent phase/decision/approval/backlog records at milestone checkpoints, except critical decisions requiring immediate recording. Do not update repetitive documentation during routine implementation. Record actual tests, limitations and independent findings once. Distinguish files, commits, remote publication, runtime evidence and human acceptance.

The prior S2 pilot used one reviewed PR and AP-019 authorized merging PR #11. Subsequent B01 work is merged. Do not infer implementation or merge authority from tests/reviewer recommendations.

## Product and architecture safeguards

- Day uses Kotlin/Compose Android and Python FastAPI/PostgreSQL, Clean Architecture. Pure domain modules remain independent of frameworks, transport and storage.
- Preserve approved B01 capacity/ownership/terminality/UTC rules and future plan-before-request lock order. Pure sequential tests cannot establish concurrent safety, durable uniqueness or atomic persistence.
- Minimum age 18+ is approved. Initial access uses verified mobile and self-declaration; private DOB for age calculation is approved under D-021. Google/OTP/self-report do not prove adulthood.
- Public profile attributes are name and age only. Keep phone/Google/session/verification details private. No photos, biometrics, gender inference or added personal data without approval.
- Google and OTP requirements remain as recorded; do not invent linking, recovery or eligibility policy. MVP excludes tickets/payments/advanced matching.
- Frozen docs/api/openapi.yaml must remain byte-identical; historical identity/profile contracts are not implementation-ready.
- Use the approved 2026-12-11 pilot plan and preserve the B01 invariants and existing security controls.
- New sensitive product/privacy/public-contract decisions, destructive migrations, spending and production deployment require applicable human gates. Continue unaffected authorized work.
- Keep DAY_CI_ENABLED disabled/unset; no hosted dispatch without verified included quota or spending approval. No production deployment inferred.
- Preserve history, verify private repository before publication, never force-push, never log/store credentials in URLs/files. No destructive operations without authority.
