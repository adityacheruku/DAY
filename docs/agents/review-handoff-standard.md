# Review and handoff standard

## Purpose and authority

Apply this standard when preparing a development batch, correcting findings, or handing work between Antigravity, Codex Cloud and the coordinating chat. It records lessons from B02, B03 and PR #16. It does not select product policies, authorize additional collection or spending, approve a PR, or grant merge authority.

Antigravity owns approved implementation/proposal work and corrections. Codex Cloud independently inspects actual revisions and executes available checks. The coordinating chat audits scope, evidence and decisions. The human accepts work and authorizes merges and new policy choices. Preserve the specific active task's authorization and exclusions.

## Before work

1. Read AGENTS.md and TASK_SPEC.md, then only the relevant accepted rules and specifications.
2. Record the outcome, exact base SHA, scope, allowed files, exclusions, ownership and executable acceptance criteria once in TASK_SPEC. Verify actual remote/local state and preserve other work.
3. Use an isolated worktree. Start from the authorized baseline. Disclose an actual stacked dependency and any deviation; an authoring choice is not retrospective authorization.
4. Identify binding approved copy, visual tokens and reference version. If approved references disagree, name the conflict and retain the authorized baseline rather than silently selecting a replacement.
5. Separate accepted decisions, proposals, unknowns and blocked dependencies. A completed research proposal may honestly recommend deferring a method; it must not manufacture feasibility, certainty or approvals.

## Execution and correction

- Complete an approved batch with routine scoped corrections before one independent review. Serialize dependent work and enforce exclusive ownership. Do not create extra approval loops for routine fixes.
- Write meaningful failing tests first where practical and report only observed red/green execution. Keep simple changes surgical; do not invent tests merely to mirror implementation.
- Test dangerous alternate paths, not just the happy path. For an uncertain submission, a later pending status does not establish the first operation cannot complete. Preserve the unresolved-operation guard until conclusive evidence.
- Include negative checks for verification helpers: an expected My activity selection must fail when Discover is selected. Tie assertions to the intended node/state, not any matching or selected element.
- A check may report pass only after a relevant assertion succeeds. Sending Tab, seeing the app package, activating a service, or finding a declaration is not evidence of behavior never asserted.
- Correct findings across source, summaries, decision tables, examples and reports. Do not leave obsolete approval-facing summaries beside corrected details.
- Return the whole correction batch with stable finding IDs and evidence. Reopen closed findings only for a concrete regression, new change or new evidence. Do not turn bounded closure into architectural redesign.

## Evidence classifications

Every material verification claim must use the narrowest supported classification:

| Classification | Meaning |
| --- | --- |
| Implementer-executed | The implementer ran the named check on the recorded revision; the independent reviewer has not necessarily reproduced it. |
| Independently executed | A distinct reviewer ran the stated check on the stated revision. Identify the environment and result. |
| Artifact inspected | A screenshot, report or source was read. State what it supports; this is not execution of the depicted interaction. |
| Source-declared only | Code declares a property such as a live region or heading; runtime behavior was not demonstrated. |
| Blocked | A named check was attempted but an identified environment/prerequisite prevented execution. |
| Unverified | The behavior has not been established. Do not substitute a weaker check and keep the stronger claim. |
| NO-SOURCE | The task found no tests. Zero tests executed; this is not a passing test suite. |

Use the pinned toolchain. Verification of an old source revision does not cover later source changes. Keep build, lint, host/scaffold tests, reducer checks, emulator interaction and accessibility checks distinct. Do not activate paid or hosted services to close an environment gap without applicable authority.

## Portable evidence and provenance

- Put essential repeatable harnesses in the repository or provide an accessible durable artifact. A private Windows scratch path is not available to Codex Cloud. Document commands and required inputs; avoid hardcoded personal paths.
- Record full base, source/harness and final head SHAs; verify they resolve and have the claimed ancestry. Record a harness hash and the source revision at execution.
- For runtime evidence record APK hash, install method, emulator/device, API, density, viewport and font scale. A local APK hash with skip-install does not establish what is installed. Prefer a fresh install on a disposable emulator, or label the association unverified.
- Keep source/harness and evidence-only commits separate when useful. Evidence must reference the source that produced it, not imply it executed against a later revision. Exclude or clearly label pre-fix captures.
- Different APK hashes across rebuild environments are not alone a defect; byte-reproducible builds must first be established.
- Restore modified font/accessibility settings to their recorded original values, including on failure. Do not operate on a user's device/data as if it were a disposable fixture.
- Document exact file paths/links in the handoff. Do not use expiring export links as the only durable evidence location.

## UI and accessibility checks

- Use one accepted master/component system with consistent fictional fixtures. No regeneration/template leftovers, changed copy, incorrect dates, extra seats or implied unapproved features.
- Keep clean product previews separate from accessible reviewer controls, counters and policy notes. Debug controls must not become public profile fields or dominate customer-facing copy.
- Static screenshot inspection can establish visible geometry for the captured configuration. It cannot establish scrolling reachability, actual touch-target size without measurement, TalkBack traversal, focus return or spoken announcements.
- Distinguish UI Automator hierarchy order/exclusion, keyboard focus and accessibility focus. TalkBack bound/active is not a TalkBack behavior pass. Code declaring a live region is not a verified spoken announcement.
- Check the actual final dialog at 200% font scale. Do not submit a pre-fix image as proof of a fix. Record untested devices/configurations and runtime limits.
- Clearly identify simulation boundaries: no real network, server, durable state or background work where none exists. Navigation within retained memory is not process-loss persistence. Do not add persistence merely to make a prototype disclosure true.

## Research and policy proposals

- Cite exact current primary pages/provisions and pinned specifications where relevant. An HTTP 200, homepage or consultation submission does not substantiate a specific requirement.
- Separate legal applicability/commencement, technical specification, experimental feature, vendor claim, verified deployment and commercial unknowns.
- Distinguish phone/account possession, contract-holder attributes, applicant identity and adulthood. Do not collapse these into the same claim.
- Inventory transient processing, linkable digests, support notes and proposed restrictions. Avoid calling free text or hashed identifiers automatically non-personal.
- Keep policy, method, collection, retention, restriction and spending choices proposed until the human actually decides them. Do not infer global-coverage or zero-ever-spend requirements from undecided scope or gates.

## Required completion handoff

Provide one concise report containing:
- Intended outcome and approved scope.
- Exact base, branch, source/harness revision, final head and PR URL; actual stacking/dependencies.
- Changed paths and preserved boundaries.
- Methods: commands, pinned environment, exit/results, actual test counts and evidence paths.
- Stable finding IDs, corrections and closure evidence.
- Independent execution versus implementer evidence; blocked/unverified behavior and unresolved specification conflicts.
- Actual status: draft, reviewed, accepted, merged or deployed. These are separate events.
- Next bounded action and its existing or missing authority.

The reviewer checks actual code and assertions, not only the implementer's report. Keep PRs draft while actionable findings remain. Human acceptance is not implied by successful tests or a review recommendation. Before an authorized merge, recheck the exact reviewed head/base, mergeability and blockers; reconcile any changed source before carrying acceptance forward.

## PR 16 outcome recorded on 27 November 2026

- Reviewed base: 91450e631b5dc8f7f3c89f20294bdc84e58dc5e2.
- Final reviewed head: 2124dae0e810b46f96088fe882532b0ae23bbd95.
- Source/harness: 10e5abf61a908a067fe7957100e3c995b9b41b7d; harness SHA-256 e0dacac2f7b834aa31c5c4fb841c0b26d10b7dbcfb50b28fdcf5ec920be905ce.
- Cloud reported R1-R5/C1-C4 closed with no remaining actionable findings in the bounded review. The debug-only prototype is ready for human acceptance, not release readiness. PR #16 remained draft/open/unmerged at this checkpoint.
- Cloud independently passed revised-source debug/release builds, lint with zero errors/five warnings, three APK scaffold tests, compiled-reducer checks and harness self-tests on the pinned toolchain. The Android unit-test task was NO-SOURCE.
- Cloud had no usable emulator. Committed runtime evidence remained implementer-produced. TalkBack traversal, accessibility-focus return, speech/announcements and palette reconciliation remained explicitly unresolved.
- No real authentication, network, persistence or deployment was introduced. This record does not grant acceptance or merge authority.
- Evidence: [PR #16](https://github.com/adityacheruku/DAY/pull/16), [committed evidence](https://github.com/adityacheruku/DAY/tree/2124dae0e810b46f96088fe882532b0ae23bbd95/android/review-evidence/d02-journey), [portable harness](https://github.com/adityacheruku/DAY/blob/2124dae0e810b46f96088fe882532b0ae23bbd95/android/tests/run_d02_journey.py).

## Maintenance

Update this standard only for a durable process lesson, critical correction or changed human instruction. Keep ordinary execution evidence in the active task and its evidence location. Link lessons instead of creating repeated reports. Independent review is still required for this standard's adoption; wording cannot guarantee that an error will never recur.
