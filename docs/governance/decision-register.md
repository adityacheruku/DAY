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
| D-006 | Approved | MVP 0.1 posts, expression of interest, organizer approval/decline, simple minimal UI; no tickets/payments/advanced matching | AP-001; Manager; preserve exclusions. Notes/discussion remain a Phase 1 proposal D-013. |
| D-007 | Proposed | One guest per interest request | Phase 1 scope/workflows; Manager prepares B01 recommendation; human decision before domain implementation. |
| D-008 | Proposed | Companion capacity excludes host | Phase 1 scope/workflows; retain recommendation; B01. |
| D-009 | Proposed | Capacity range 1–10 | Phase 1 schema/contract; not an approved numeric limit; B01. |
| D-010 | Proposed | One lifetime request per guest/plan, no resubmission | Phase 1 unique key/lifecycle; B01 must explicitly decide before schema/feature work. |
| D-011 | Proposed | Movie, theatre, and start instant immutable after creation | Phase 1 ADR 0005; preserve proposal; B01. |
| D-012 | Proposed | Read-only transitions/discussion from start instant; cancelled history retained | Phase 1 ADR 0005/workflows; B01. |
| D-013 | Proposed | Guest list, meetup notes, and discussion private to host/current approved guests; polling coordination | Phase 1 ADR 0007; B01 confirms MVP inclusion and access boundaries. D-003 does not make guest membership publicly discoverable. |
| D-014 | Proposed | Hosts enter showtime; no screening-availability guarantee | Phase 1 workflows; B01 product decision; clearly communicate limits if adopted. |
| D-015 | Deferred | Movie/theatre/showtime source, accuracy, licensing, catalog operations, launch region | Manager/Backend; decide before catalog/product implementation; no external catalog integration now. |
| D-016 | Deferred | Android production package ID, signing metadata, physical Gradle module layout and dependencies beyond the B06 set | Android/Infrastructure; decide when needed in separately authorized work. B06 selections and provisional SDK floor are recorded at D-030. |
| D-017 | Deferred | Cloud provider/region, recovery/sizing targets, rate-limit capability, paid resources | Infrastructure; provider-neutral Phase 1 design only; AP-002 prohibits provisioning; paid/deploy gates apply. |
| D-018 | Deferred | Moderation/report/block/appeal and incident operations | Manager/Identity; before public release; propose bounded MVP treatment without fraud scoring or significant restrictions by inference. |
| D-019 | Deferred | Retention durations, account export/deletion, disabled-host handling, legal holds, restore deletion ledger | Data/Identity; Phase 1 durations remain proposals; approve before release/data collection. |
| D-020 | Blocked | Non-biometric adulthood-assurance method and acceptable evidence | Identity prepares B02 alternatives; human decides before dependent eligibility implementation/public use. Google/OTP/declaration is insufficient; no extra verification/collection authorized. |
| D-021 | Blocked | Public age provenance, accuracy/update semantics, minimal private representation | B02; Identity/Data; depends on D-020 decision and applicable data/exposure gates. No DOB or new wire fields chosen in Phase 2A. |
| D-022 | Blocked | Revised Google/OTP/phone-required onboarding, session/access states, linking, recovery, phone change/recycled numbers | B03→B04→B05; Identity/Backend/Data; old Google exchange cannot grant product access by itself. No automatic account merge or identity-proof assumption. |
| D-023 | Deferred | OTP provider, countries, expiration, single-use/retry/resend rules, enumeration/cost controls, secret/retention design | Identity/Infrastructure via B03; actual provider/spending requires its gate. No new wire contract in Phase 2A. |
| D-024 | Approved | Preserve capacity correctness and prevent conflicting transitions; server authorization is authoritative | AP-001 role/quality requirements; Data/Backend. Exact numeric/lifecycle choices above remain Proposed; existing transaction design is preserved, not blanket-approved. |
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

## Specific supersessions and conflict resolution

| ID | Status | Older clause / affected references | Replacement and treatment |
| --- | --- | --- | --- |
| S-001 | Superseded | Adults-only is merely an assumption/open policy in Phase 1 scope, security, review gate | D-002 is approved 18+; only assurance method remains unresolved at D-020. Preserve historical review evidence. |
| S-002 | Superseded | Google-only login/recovery and immediate Google exchange as sufficient product access in Android/backend/auth flow | D-004 requires Google+OTP and verified mobile for Google users too. Mark auth contract/flow non-implementation-ready pending D-022; no new endpoints now. |
| S-003 | Superseded | ADR 0007's blanket no-phone-collection clause and identity design without mobile verification | D-004 authorizes private phone handling needed for verification. Other personal-data exclusions survive. Schema redesign deferred. |
| S-004 | Superseded | Name-only public profile proposal and incomplete UserSummary/Profile/user-table projections | D-003 requires public name+age; D-021 blocks exact representation. Existing YAML is frozen historical design, not an acceptable revised MVP contract. |

Register entries are decision-complete about current authority, not assertions that unresolved product designs are complete. The [reviewed B01 packet](../product/decisions/b01-meetup-rules.md) presents proposed choices relating to D-007–D-014 and D-024. Those proposal statuses remain unchanged pending human approval. B02–B05 and implementation require separate authority.
