# Task backlog

Manager is the sole editor. Decision authority is in the [register](../governance/decision-register.md); execution authority is in [phase status](../governance/phase-status.md). A dependency is satisfied only by accepted evidence and applicable approval, not merely a worker report.

States: `draft → ready → in_progress → in_review → integrated → done`; findings can move `in_review → changes_requested → in_progress`; any non-done task can be `blocked` with a reason/resumption condition. `done` requires checks, required reviews, correction closure, integration, and persisted state. Review recommendation does not authorize a phase.

## Integration checkpoint — AP-023

B02/B03 research proposals, debug-only prototype PR #16 and learning-standard PR #17 are integrated; see [the final checkpoint](../../TASK_SPEC.md#final-bounded-integration-checkpoint--27-november-2026-ap-023). No further implementation is authorized. Earlier task rows remain historical; policy decisions and disclosed accessibility/palette limits remain open.

## B01 Domain Core and proposal status

AP-017 adopts milestone workflow and authorizes consolidated preparation only. [One plan and reviewed task contracts](milestones/b01-domain-core.md); [one completion report](reviews/b01-domain-core.md). S2 is separately authorized under AP-018/AP-019; S3/S4/I1 await human batch approval. Historical rows below record earlier accepted work, not separate future approval/report requirements.

| Milestone | State | Next action |
| --- | --- | --- |
| B01 Domain Core (S1/S2/S3/S4/I1) | done (accepted and merged) | Merged at `91450e631b5dc8f7f3c89f20294bdc84e58dc5e2`; acceptance checkpoint `08a756100fca97fe5ac38ee0404460b3c04cdd0b` carried into [TASK_SPEC](../../TASK_SPEC.md). |
| B02 Eligibility and Public-Age Proposal | integrated proposal; policy decisions blocked | [b02-eligibility-public-age-proposal.md](../product/decisions/b02-eligibility-public-age-proposal.md) updated for `AP-021` (India region only) and `B02-N1`–`B02-N6`; recommends deferring method selection pending bounded research; `D-020`/`D-021` remain Blocked. |
| B03 Auth, Phone Verification & Recovery Proposal | integrated proposal; policy decisions blocked | [b03-auth-phone-linking-proposal.md](../product/decisions/b03-auth-phone-linking-proposal.md) revised for `B03-R1`–`B03-R8` and `B03-C1`–`B03-C5` under `AP-022`; models eligibility as unresolved dependency; leaves heuristic reassignment unresolved; `D-022` Blocked, `D-023` Deferred. |

## Phase 2A — authorized documentation only

| Task | Responsibility / owner | State | Dependencies / completion evidence |
| --- | --- | --- | --- |
| DAY-2A-01 | Handbook/templates/routing; worker draft, Manager integration | done | AP-001/AP-002; [contract](tasks/2a-01-agent-handbook.md); independent review accepted for human handoff |
| DAY-2A-02 | Historical notices; Identity worker | done | AP-001/AP-002; [contract](tasks/2a-02-reconciliation-notices.md); no YAML changes; specialist/architecture review accepted |
| DAY-2A-03 | Governance/register/backlog/current authority; Manager | done | AP-001–003; [contract](tasks/2a-03-governance.md); shared state integrated and independently reviewed |
| DAY-2A-04 | Focused static validation and manifest; Manager | done | Integrated 01–03; [validation record](reviews/2a-validation.md); final metadata/check refresh completed |
| DAY-2A-05 | Independent documentation review; Reviewer + specialist | done | 01–04; [review contract](tasks/2a-05-independent-review.md); [actual reviews](reviews/2a-independent-review.md), no actionable findings |

## Post-Phase 2A verification — authorized by AP-005 only

| Task | Responsibility / owner | State | Dependencies / completion evidence |
| --- | --- | --- | --- |
| DAY-PERSIST-01 | Exact baseline, private remote and Git persistence; Manager/Infrastructure | done | Private remote verified after user updated access; baseline/tag pushed and fresh-clone byte-verified; [contract](tasks/persist-01-repository.md), [evidence](reviews/persistence-and-smoke.md) |
| DAY-SMOKE-01 | One minimal session-entry checklist; Quality documentation worker | done | Actual one-commit/two-path isolated change, independent acceptance, fast-forward integration and push; [contract](tasks/smoke-01-checklist.md) |
| DAY-SMOKE-REVIEW-01 | Separate review of actual worker change/evidence; Independent Reviewer | done | Distinct read-only review verified actual diff/allowlist/isolation/baseline, no actionable findings; [review contract](tasks/smoke-01-review.md) |

## B06–B12 accepted. B01 rules accepted

B06–B12 are accepted. AP-014 accepts B01; AP-016 accepts and merges B01-S1; AP-017 merges proposal PR #9 and consolidates further preparation into the active milestone. Remaining implementation is gated by G-11. The descriptions are planning contracts, not permission to write files. All exclude feature screens, product endpoints, domain migrations, live providers, paid resources, or production deployments. Expand a selected row using the [task template](../agents/task-template.md) before assignment; permitted file sets must then be exact, not inferred from role.

| ID | One responsibility / owner / tier / risk | Dependencies | Proposed files / output and acceptance | Relevant future checks / review |
| --- | --- | --- | --- | --- |
| B01 | Domain decision proposal; Backend, Data, Quality and independent reviewer; High / High | AP-013/AP-014, accepted and merged | [B01 decision packet](../product/decisions/b01-meetup-rules.md) and [scope](tasks/b01-meetup-rules.md) | B01-1 through B01-7 approved. Explicit withdrawal confirmation is required for future UX. |
| B01-S1 | Framework-free request transitions and capacity; Backend, Data, Quality, Independent Reviewer | AP-015/AP-016; done, accepted and merged | [Approved proposal](tasks/b01-request-transitions-proposal.md), [implementation contract](tasks/b01-s1-implementation.md) | Isolated workers integrated; targeted 119/full default backend 129 passed; Data and independent review accepted, B01-R1 closed. [Evidence](reviews/b01-s1.md); PR #8 accepted and merged at b296199. |
| B01-S2 | VME single-writer cancellation pilot and independent verification | AP-018; in_review, acceptance pending | [Next bounded proposal](tasks/b01-plan-cancellation-proposal.md) | Two executable paths authorized under [TASK_SPEC](../../TASK_SPEC.md); implementation/test evidence and recovery recorded there. S3/S4 not authorized. |
| B02 | Eligibility/public-age proposal; Identity; High / High | AP-020; in_review, awaiting Codex review & human decisions | [b02-eligibility-public-age-proposal.md](../product/decisions/b02-eligibility-public-age-proposal.md); compares non-biometric methods, minimal data, provenance/update, lifecycle, UI/a11y, acceptance matrix, and human decision table. `D-020`/`D-021` stay Blocked until decided. | Threat/privacy review; distinguish policy, claimed age, evidence, OTP; G-02/G-04/G-06/G-07 as applicable |
| B03 | Phone/Google/linking threat design; Identity; High / High | AP-022; in_review, awaiting Codex re-review & human decisions | [b03-auth-phone-linking-proposal.md](../product/decisions/b03-auth-phone-linking-proposal.md); phone-required Google/OTP, linking/recovery/step-up freshness, unresolved heuristic reassignment, Stage-1/Stage-2 disclosure rules, India TCCCPR DLT, OTP budgets, evaluated optional Play Integrity, and secrets. `D-022`/`D-023` stay Blocked/Deferred. | Codex re-review, no age-proof shortcut, applicable gates before provider/data/restriction choices |
| B04 | Revised OpenAPI proposal; Backend; High / High | Reviewed B02/B03 decisions, contract-change authorization | docs/api only; reviewed identity/profile shapes and authorization/error cases, no endpoints implemented | Full contract/reference/schema checks where available; Identity+Reviewer; resolve frozen/incomplete status through explicit approval |
| B05 | Revised database design proposal; Data; High / High | B04 plus relevant B01–B03 decisions | docs/data only; constraints/transactions/identity privacy mapping, no migrations | Contract-to-data traceability and concurrency review; required approvals before new collection/invariants |
| B06 | Toolchain baseline; Android, Backend and Infrastructure; Moderate / Medium | AP-006, done | [Toolchain specification](toolchain-baseline.md) and [task contract](tasks/b06-toolchain.md) | [Independent review and verification](reviews/b06-toolchain.md) |
| B07 | Minimal Android build scaffold; Android and Infrastructure; Moderate / Medium | AP-007/AP-008, accepted and merged | [B07 task contract](tasks/b07-android.md) | [Build results and independent review](reviews/b07-android.md) |
| B08 | Minimal Python build/test scaffold; Backend, Infrastructure and Quality; Moderate / Medium | AP-008/AP-009, accepted and merged | [B08 contract](tasks/b08-backend.md) and [scaffold setup](../../backend/README.md) | [Locked setup, startup, HTTP tests and independent review](reviews/b08-backend.md) |
| B09 | Disposable PostgreSQL harness; Data, Backend, Infrastructure and Quality; Moderate / Medium | AP-009/AP-010, accepted and merged | [Harness contract](tasks/b09-postgres.md) and [setup](../../backend/README.md) | [Connection, transactions, isolation, repeats, cleanup and review](reviews/b09-postgres.md) |
| B10 | CI foundation; Infrastructure, Android, Backend and Quality; Moderate / Medium | AP-010/AP-011, accepted and merged | [CI task contract](tasks/b10-ci.md) | [Local checks, hosted activation gate and independent review](reviews/b10-ci.md) |
| B11 | Foundation and contract checks; Quality, Android, Backend and Infrastructure; Moderate / Medium | AP-011/AP-012, accepted and merged | [Foundation contract](tasks/b11-quality.md) and [opt-in test commands](../../backend/README.md) | [Repeatable local tests and independent review](reviews/b11-quality.md) |
| B12 | Integrated foundation review; Independent Reviewer; High / High | AP-012/AP-013, accepted and merged | [B12 task contract](tasks/b12-foundation.md) | [Acceptance matrix, executed results and open risks](reviews/b12-foundation.md) |

B06–B10 and unaffected B11 checks must not gain artificial dependencies on adult-assurance or domain decisions. B01–B05 can finish proposals while decisions remain blocked, but dependent product implementation cannot start. For B03/B02 concurrent work, use distinct proposal files and explicit ownership; otherwise serialize the shared Identity worker. B07/B08 may run concurrently with disjoint scopes.
