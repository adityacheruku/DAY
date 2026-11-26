# Decision register

Current product authority is the user's Phase 2A requirements and approvals dated 2026-11-23. This register records decision status; [phase status](phase-status.md) records execution authorization; [backlog](../development/task-backlog.md) records task progress. A decision being Approved does not authorize a later phase, deployment, spending, or an unlisted implementation.

## Status meanings

- **Approved:** explicitly decided by the user; cite approval evidence and scope.
- **Proposed:** a recommendation awaiting decision; existing technical detail does not make it approved.
- **Deferred:** deliberately left to a later identified task; cannot silently become a default.
- **Blocked:** a needed design/implementation decision cannot proceed until its named prerequisite is resolved.
- **Superseded:** a specific older clause replaced by a cited decision; preserve its historical context.

No worker grants human approvals. Manager records evidence and changes status only within actual authority. Approval records are in [approval gates](approval-gates.md); their scope and limitations control.

## Current decisions

| ID | Status | Subject and recommendation | Authority / owner / next action |
| --- | --- | --- | --- |
| D-001 | Approved | Day; native Kotlin/Compose Android, Clean Architecture/MVVM; Python FastAPI; PostgreSQL | AP-001; Manager; preserve stack. Material 3 direction is specified for the Android role; B06 version selections are recorded at D-030. |
| D-002 | Approved | Minimum age 18+; a declared age is not proof of adulthood | AP-001; Identity; enforce only through a separately reviewed method D-020. Policy itself needs no repeat approval. |
| D-003 | Approved | Name and age are the only publicly visible user profile attributes; no profile photo | AP-001; Identity/Android; source/update semantics blocked at D-021. IDs and meetup data are not displayed profile traits. Phone/verification/Google/session data stay private. |
| D-004 | Approved | Google sign-in and mobile OTP login; every account, including Google users, must verify a mobile number | AP-001; Identity; replaces exclusivity/no-phone assumptions. Details are D-022/D-023. OTP proves temporary number control, not adulthood or legal identity. |
| D-005 | Approved | No face recognition/verification, biometric onboarding, profile pictures, or gender inference; no additional personal information without the applicable gate | AP-001; all roles; no DOB, documents, or external age service inferred. |
| D-006 | Approved | MVP 0.1 posts, expression of interest, organizer approval/decline, simple minimal UI; no tickets/payments/advanced matching | AP-001; Manager; preserve exclusions. D-013 scopes first-slice visibility and defers notes/discussion. |
| D-007 | Approved | One seat per non-organizer request; only approval occupies a seat | AP-014, B01-1. |
| D-008 | Approved | Capacity excludes the organizer | AP-014, B01-1. |
| D-009 | Approved | Guest capacity is an integer from 1 through 10 | AP-014, B01-1. |
| D-010 | Approved | One lifetime request per guest and plan; declined and withdrawn requests cannot reopen or be resubmitted | AP-014, B01-2/B01-4. Require explicit withdrawal confirmation that resubmission for the same plan is impossible. Retention remains D-019. |
| D-011 | Approved | Organizer, movie, theatre and start are fixed after creation | AP-014, B01-5. Reschedule by cancel and recreate without transferring requests. |
| D-012 | Approved | Close fresh participation changes on cancellation or at start; retain authorized history | AP-014, B01-4/B01-5. Own pending or approved requests can be withdrawn while open. Current-state authorized retries are no-ops. |
| D-013 | Approved | Organizer sees plan requests; requesters see their own; permitted summary viewers see capacity and availability | AP-014, B01-7. Peer rosters, notes and discussion are deferred. Reconcile historical projections and coordination paths before transport work. |
| D-014 | Approved | Organizer enters theatre-local screening time mapped to UTC; screening and tickets are unguaranteed | AP-014, B01-5. |
| D-015 | Deferred | Movie/theatre/showtime source, accuracy, licensing, catalog operations, launch region | Manager/Backend; decide before catalog/product implementation; no external catalog integration now. |
| D-016 | Deferred | Android production package ID, signing metadata, physical Gradle module layout and dependencies beyond the B06 set | Android/Infrastructure; decide when needed in separately authorized work. B06 selections and provisional SDK floor are recorded at D-030. |
| D-017 | Deferred | Cloud provider/region, recovery/sizing targets, rate-limit capability, paid resources | Infrastructure; provider-neutral Phase 1 design only; AP-002 prohibits provisioning; paid/deploy gates apply. |
| D-018 | Deferred | Moderation/report/block/appeal and incident operations | Manager/Identity; before public release; propose bounded MVP treatment without fraud scoring or significant restrictions by inference. |
| D-019 | Deferred | Retention durations, account export/deletion, disabled-host handling, legal holds, restore deletion ledger | Data/Identity; Phase 1 durations remain proposals; approve before release/data collection. |
| D-020 | Blocked | Non-biometric adulthood-assurance method and acceptable evidence | Identity prepares B02 alternatives; human decides before dependent eligibility implementation/public use. Google/OTP/declaration is insufficient; no extra verification/collection authorized. |
| D-021 | Blocked | Public age provenance, accuracy/update semantics, minimal private representation | B02; Identity/Data; depends on D-020 decision and applicable data/exposure gates. No DOB or new wire fields chosen in Phase 2A. |
| D-022 | Blocked | Revised Google/OTP/phone-required onboarding, session/access states, linking, recovery, phone change/recycled numbers | B03→B04→B05; Identity/Backend/Data; old Google exchange cannot grant product access by itself. No automatic account merge or identity-proof assumption. |
| D-023 | Deferred | OTP provider, countries, expiration, single-use/retry/resend rules, enumeration/cost controls, secret/retention design | Identity/Infrastructure via B03; actual provider/spending requires its gate. No new wire contract in Phase 2A. |
| D-024 | Approved | Capacity integrity, serialized mutations per plan and authoritative server-side actor checks | AP-001/AP-014, B01-3/B01-6. Approve or decline pending explicitly. Reject new interest and approvals while full; keep existing pending and allow declines. Capacity edits require the current version before closure and cannot reduce capacity below occupancy. The packet records the approved lock strategy for separately authorized persistence design. |
| D-025 | Proposed | Other unsuperseded Phase 1 ADR details, REST/error/session TTL/retry/timezone/locking choices | ADR 0001–0007 remain Proposed. Preserve as baseline recommendations; specialist review before dependent implementation. |
| D-026 | Approved | Phase 2A logical roles, task contracts, risk reviews, session memory, and approval gates | AP-001/AP-002; Manager; operational evidence must distinguish intended system from tested scope. |
| D-027 | Approved | Annotate/defer outdated contracts; Phase 2B proposed as build/test foundation only | AP-003; Manager; frozen OpenAPI. AP-006 separately authorizes B06 alone. |
| D-028 | Approved | Completed Phase 2A engineering foundation is human-accepted | AP-004; Manager; accepts eight-role governance/protocol/review/routing/register/session state. Historical independent evidence remains distinct from human acceptance; product proposals stay unresolved. |
| D-029 | Approved | Repository persistence and one documentation-only orchestration verification | AP-005; Manager; private target supplied as `adityacheruku/DAY`, complete accepted baseline protected, isolated worker and independent reviewer evidence required. Private visibility/read-write access were verified after the user updated access; baseline/tag and reviewed smoke commit were pushed/read back. See [actual evidence](../development/reviews/persistence-and-smoke.md). This verifies only the bounded documentation exercise, not model switching or feature orchestration. |
| D-030 | Approved | B06 version baseline for Android, Python tooling and the future disposable PostgreSQL harness | AP-006 authorized selection and documentation. See [toolchain baseline](../development/toolchain-baseline.md) for exact versions, compatibility evidence and subsequent execution checks. The [independent review](../development/reviews/b06-toolchain.md) verified the final 3.12.16 correction. AP-007 accepts B06 and authorizes use of the Android baseline for B07. |
| D-031 | Approved | B07 only: one Android app module, static Day title, and provisional namespace and debug application ID com.day.scaffold | AP-007 delegates scaffold layout and provisional naming. Production application ID and signing remain deferred at D-016. |
| D-032 | Approved | Human acceptance and integration of B07 | AP-008. Verified the [PR #1](https://github.com/adityacheruku/DAY/pull/1) reviewed head, mergeability, and identical Android tree on fetched main. B08 alone is authorized. |
| D-033 | Approved | Human acceptance and integration of B08 | AP-009. Verified the [PR #2](https://github.com/adityacheruku/DAY/pull/2) reviewed head, mergeability and identical backend tree on fetched main. B09 alone is authorized. |
| D-034 | Approved | Human acceptance and integration of B09 | AP-010. Verified [PR #3](https://github.com/adityacheruku/DAY/pull/3) head, mergeability, ancestry and identical tree on fetched main. B10 alone is authorized. |
| D-035 | Approved | Human acceptance and integration of B10, with hosted CI activation gated | AP-011. Verified [PR #4](https://github.com/adityacheruku/DAY/pull/4) exact head, mergeability, ancestry and identical remote tree. Keep DAY_CI_ENABLED disabled or unset. B11 alone is authorized. |
| D-036 | Approved | Human acceptance and integration of B11 | AP-012. Verified [PR #5](https://github.com/adityacheruku/DAY/pull/5) exact head, mergeability, ancestry and identical fetched tree. B12 review alone is authorized. |
| D-037 | Approved | Human acceptance and integration of B12 | AP-013. Verified [PR #6](https://github.com/adityacheruku/DAY/pull/6) head, base, clean merge state, ancestry and identical fetched tree. B01 proposal work alone is authorized. |
| D-038 | Approved | B01-1 through B01-7 for MVP 0.1, including explicit withdrawal confirmation | AP-014, [PR #7 approval comment](https://github.com/adityacheruku/DAY/pull/7#issuecomment-7135542565). Scope is recorded in the [accepted packet](../product/decisions/b01-meetup-rules.md). |
| D-039 | Approved | B01-S1 implementation and reviewed unmerged PR | AP-015; exactly the two executable paths in the [implementation contract](../development/tasks/b01-s1-implementation.md), required tests and governance records. Human acceptance and merge subsequently completed under AP-016; no additional product decisions. |
| D-040 | Approved | Human acceptance and integration of B01-S1 | AP-016; PR #8 exact-head conditions verified, merged at b296199c9cf7a235f77f261547991f7923278022 with identical fetched tree. Next proposal preparation only; implementation remains gated. |
| D-041 | Approved | Milestone-based orchestration and documentation PR #9 integration | AP-017; 3–5 reviewed bounded tasks, exclusive worktrees, focused + integration checks, risk-based independent review, one concise plan/log/report and one human acceptance PR per milestone. PR #9 merged at 4d8e843. Batch preparation does not authorize implementation. |
| D-042 | Proposed | B01 Domain Core consolidated execution boundary and internal choices | [Active contract](../development/milestones/b01-domain-core.md), S2/S3/S4/I1. Versioned cancellation follows reviewed S2; resize no-op/precedence and creation scoped lifetime lookup/precedence/version effects are proposed internal choices. Human batch approval pending; no HTTP/identity/persistence policy adopted. |
| D-043 | Approved | VME workflow and S2 pilot | AP-018; TASK_SPEC is active execution contract, executable success criteria/test-first loops, one writer and independent verification, checkpoint governance updates. S2 only; S3/S4 remain gated; AP-019 subsequently authorized PR #11 merge. PR #10 is merged documentation; its batch implementation remains gated. AP-019 authorizes conflict resolution and PR #11 merge. |

## Specific supersessions and conflict resolution

| ID | Status | Older clause / affected references | Replacement and treatment |
| --- | --- | --- | --- |
| S-001 | Superseded | Adults-only is merely an assumption/open policy in Phase 1 scope, security, review gate | D-002 is approved 18+; only assurance method remains unresolved at D-020. Preserve historical review evidence. |
| S-002 | Superseded | Google-only login/recovery and immediate Google exchange as sufficient product access in Android/backend/auth flow | D-004 requires Google+OTP and verified mobile for Google users too. Mark auth contract/flow non-implementation-ready pending D-022; no new endpoints now. |
| S-003 | Superseded | ADR 0007's blanket no-phone-collection clause and identity design without mobile verification | D-004 authorizes private phone handling needed for verification. Other personal-data exclusions survive. Schema redesign deferred. |
| S-004 | Superseded | Name-only public profile proposal and incomplete UserSummary/Profile/user-table projections | D-003 requires public name+age; D-021 blocks exact representation. Existing YAML is frozen historical design, not an acceptable revised MVP contract. |

AP-014 approves the seven B01 rules and authorizes proposal preparation. AP-015 separately authorizes B01-S1 only. Frozen OpenAPI revision, identity, persistence and follow-on work require separate authorization. D-020–D-023 and unrelated deferred decisions retain their individual statuses.
