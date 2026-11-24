# Human approval gates

Approval concerns a concrete action and scope, not an agent's confidence. Manager completes authorized preparation and review before requesting a gated action. Human approvals persist across sessions when their evidence is recorded here; workers cannot create or expand them. Routine reversible work within an authorized phase does not need repeated permission.

## Recorded authority

| ID | Date | Decision / source | Scope and limitations |
| --- | --- | --- | --- |
| AP-001 | 2026-11-23 | User's “Day — Phase 2A: Persistent Multi-Agent Engineering Foundation” requirements | Confirms D-001–D-006, D-024, D-026 and requests documentation foundation. Does not approve every Phase 1 proposal or Phase 2B implementation. |
| AP-002 | 2026-11-23 | User: “Approved to proceed … Phase 2A … documentation-only”; subsequent explicit implementation requests | Authorizes Phase 2A creation/validation/independent review only. Verify Git before commit/persistence claims; strict boundaries/identities/evidence; block conflicting specs. No features, paid resources, live providers, Phase 2B, or executable contract changes. |
| AP-003 | 2026-11-23 | User's planning selections: “Annotate and defer” and “Build/test foundation” | Approves treatment of stale identity/profile specs and proposed Phase 2B target. Does not authorize Phase 2B to start. |
| AP-004 | 2026-11-23 | User: “I accept Phase 2A as complete” and accepts the eight-role governance foundation | Human acceptance of completed documentation, protocols, routing policy, register and session state. Does not resolve blocked product decisions or authorize Phase 2B. |
| AP-005 | 2026-11-23 | User: “Next authorized activity: repository persistence and orchestration verification only” | Permits Git/GitHub checks, private remote establishment, complete baseline commits, one small documentation Manager–worker–reviewer smoke test, evidence and state updates. Supersedes earlier no-Git task restriction within this scope. No overwrite/force push, public exposure, features, frozen-contract changes, deployment or blocked-product decisions. Target supplied by user: https://github.com/adityacheruku/DAY.git; privacy/access must be verified before publication. |
| AP-006 | 2026-11-23 | User accepted private GitHub persistence and the orchestration smoke test, then authorized “Phase 2B task B06 only” | Allows toolchain research, documentation, independent review, and normal commit/push to the established private remote. B01–B05 and B07–B12 require separate authority. Frozen contract, application implementation, provisioning and blocked product/identity decisions are excluded. |
| AP-007 | 2026-11-23 | User accepted B06 and authorized B07 only from 93995706501b4f6145d71f269631338899703eb9 | Allows the minimal static Android scaffold, pinned build tooling, local verification, independent review and a PR to main. B08–B12, product work, production signing and frozen OpenAPI changes remain outside scope. |
| AP-008 | 2026-11-24 | User accepted B07, approved merging PR #1 if its reviewed head and mergeability were unchanged, and authorized B08 only | Allows the pinned Python backend scaffold, startup and HTTP tests, dependency locking, independent review and a B08 PR. B09–B12, product work, provisioning and frozen OpenAPI changes are outside scope. |
| AP-009 | 2026-11-24 | User accepted B08 and authorized the conditional merge of PR #2 at 993aa71db8a104d0be5bb493b80fcd18e71f66d5, then B09 only | Allows a disposable local PostgreSQL test harness, reviewed test dependencies, synthetic checks and an independently reviewed PR. B09 merge, product schema, B10–B12, paid resources and frozen contract edits require separate authority. |
| AP-010 | 2026-11-24 | User accepted B09 and approved merging PR #3 at f4749f47cf6158c9cd27331a1c4ef79717072b53 if its head and mergeability remained unchanged, then authorized B10 only | Allows CI preparation, included-quota verification, local checks, independent review and an unmerged B10 PR. Paid activation, B11–B12, deployment and frozen contract changes require separate authority. |
| AP-011 | 2026-11-24 | User accepted B10, approved the conditional PR #4 merge at 3f73a96dc94c0c34588150e90cc15b0a01d726b3, and authorized B11 only | Allows foundation and contract checks, test tooling and a reviewed B11 PR. Keep DAY_CI_ENABLED disabled or unset. Hosted dispatch requires verified included quota or explicit spending approval. B11 merge, B12, product work and frozen contract edits require separate authorization. |
| AP-012 | 2026-11-24 | User accepted B11, approved the conditional PR #5 merge at 762272efcff76f24a357eef48105299ec5fa26eb, and authorized B12 only | Allows standalone local integration verification, independent review, evidence and a reviewed documentation PR. Hosted CI activation, spending and future implementation remain outside scope. |
| AP-013 | 2026-11-24 | User accepted B12 and authorized the conditional merge of documentation-only PR #6, then B01 only | Allows the meetup rules decision packet, independent design review and persistent records. Product policy adoption, implementation, frozen contract edits, migrations and identity decisions require separate authority. |
| AP-014 | 2026-11-24 | User approved B01-1 through B01-7 for MVP 0.1 and the conditional documentation-only PR #7 merge at a6b3ff252e76f0979997b03f9d0ceea3c50300a2 | [PR #7 approval comment](https://github.com/adityacheruku/DAY/pull/7#issuecomment-7135542565) requires explicit pre-withdrawal confirmation that resubmission for the same plan is impossible, with behavioral/UI acceptance coverage. Current instructions authorize governance updates and a separate framework-free implementation proposal only. |

| AP-015 | 2026-11-24 | User explicitly approved Day B01-S1 implementation against proposal commit a8d256c in this chat | Only `backend/day_backend/domain/request_transitions.py` and `backend/tests/test_request_transitions.py` may be implemented. Established isolated worktrees, exclusive ownership, all specified invariants, targeted/full backend tests, specialist and independent review, governance updates and reviewed PR authorized. Stop for human acceptance before merge; no persistence, endpoints, UI, authentication, migrations, dependencies or unrelated changes. |

These entries summarize actual conversation instructions; no user identity/signature or product personal data is stored. Quote/describe future approvals precisely, with task/decision IDs, conditions, superseded approval if any, and date. A checked checklist, reviewer recommendation, silence, elapsed time, or completed proposal is not approval.

## Gates

| Gate | Stop before | Allowed preparation / required record |
| --- | --- | --- |
| G-01 Age policy | Changing the approved minimum age of 18 | Identity impact proposal, specialist review; explicit human policy decision |
| G-02 Personal data | Collecting gender or other additional personal information beyond approved name/age and private phone/auth necessities | Minimized purpose/data/retention proposal; explicit collection approval. DOB/documents are not implied by public age. |
| G-03 Matching | Gender-based discovery/matching | Scope/privacy proposal and explicit approval; outside current MVP |
| G-04 Identity assurance | Verification beyond approved Google/mobile OTP methods | Non-biometric alternatives and risk review, then explicit approval. D-020 remains blocked; phone/Google/declaration does not prove adulthood. |
| G-05 Restrictions | Automated fraud scoring or significant account restrictions | Abuse/appeals/false-positive impact proposal and explicit approval. Do not infer a scoring system from rate limits. |
| G-06 Exposure | Changing approved public/private data exposure | Field/access matrix and privacy review, then explicit approval. Existing name+age approval does not expose phone, verification details, or guest membership. |
| G-07 Paid resources | Introducing recurring paid infrastructure/services | Concrete provider, resource, cost/limits and rollback proposal; explicit spending approval. No OTP/cloud subscription inferred. |
| G-08 Domain invariants | Changing critical capacity, ownership, or request/lifecycle invariants | Domain/concurrency impact and review; explicit approval. Initial adoption of unresolved Phase 1 proposals also needs their decision. |
| G-09 Destructive data | Destructive migrations/data operations | Concrete migration, backup/restore and impact evidence, then explicit approval; none in Phase 2A |
| G-10 Production | Production deployment | Reviewed artifact/change, validation and rollback plan, then explicit deployment approval |
| G-11 Scope/phase | Expanding MVP scope or starting Phase 2B/later work | Bounded task list and reviewable handoff; explicit scope/phase authorization |
| G-12 Contract freeze | Modifying OpenAPI YAML or other executable contracts during Phase 2A | Separate explicit authorization. Current AP-002 permits surrounding Markdown notices only. |

## Procedure

Manager records pending action, affected decision/task IDs, exact missing approval, review evidence, and what remains blocked in the backlog/phase status. Continue independent authorized work. Ask once at the point of need, explaining the applicable gate. Record the response and scope before dependent work resumes. Do not upgrade Proposed/Deferred/Blocked entries because a worker finished a proposal.

If a tool auto-review rejects an action, use a compliant alternative where possible; otherwise disclose the rejected action and reason separately. Never invent a rejection or approval. No auto-review rejection occurred in this Phase 2A execution.
