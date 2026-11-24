# B01-S2 — Framework-free versioned cancellation evaluation

**Proposed; implementation awaits separate authorization.** AP-016 authorizes preparation/review only after acceptance and merge of B01-S1. Policy source: [accepted B01 packet](../../product/decisions/b01-meetup-rules.md), B01-5/B01-6 and transition/concurrency notes. Preparation assignment: [contract](b01-s2-preparation.md). P1; high invariant risk.

## Smallest useful scope

Add one pure cancellation evaluator and its unit tests. Cancellation is narrower than resizing (capacity validation, occupied-seat limits and same-value behavior) or request creation (lifetime uniqueness, idempotency and unresolved eligibility integration). Do not change the accepted S1 module or tests. This is a domain evaluation over trusted state, not a complete write command.

| Role if authorized | Responsibility / tier | Exclusive files |
| --- | --- | --- |
| Manager | Confirm interface, persist assignments, integrate and record governance | Shared task/review/governance Markdown |
| Backend | Implement pure evaluator / Moderate | `backend/day_backend/domain/plan_cancellation.py` |
| Quality | Acceptance unit tests / Moderate | `backend/tests/test_plan_cancellation.py` |
| Data | Snapshot/version/transaction and architecture review / High | Read-only |
| Independent Reviewer | Integrated diff and executed evidence / High | Read-only |

Backend and Quality use separate branches/worktrees after Manager confirms the interface, at most two concurrent implementation workers. Data reviews the interface and candidate before integration. A distinct reviewer checks actual code, evidence and scope after integration. Return corrections to the exclusive owner; repeat affected checks and verify closure. Only Manager edits shared records. No worker grants approval.

## Proposed internal interface and behavior

Use Python standard library only, frozen dataclasses and typed enums. Define `CancellationSnapshot(plan_id: str, organizer_id: str, starts_at: datetime, cancelled: bool, version: int)` and `evaluate_cancellation(plan, actor_id: str, expected_version: int, evaluated_at: datetime) -> CancellationOutcome`. Define local `CancellationKind` with APPLIED/REJECTED and `CancellationReason` with INACCESSIBLE/STALE/CLOSED, values lowercase. Outcome contains `kind`, `cancelled: bool | None = None`, `version_delta: int = 0`, `reason: CancellationReason | None = None`.

The accepted rule requires a current version but does not select a numeric representation or HTTP error precedence. **Propose** positive integers for current/expected versions, reject bool/float/string/zero/negative values, and use authorization → stale → closure precedence internally. These are proposed internal implementation choices, not approved wire contracts or policy changes.

1. Validate trusted snapshot and argument types. IDs are opaque strings; cancelled must be bool; both times must be timezone-aware with zero UTC offset. Invalid trusted inputs raise `ValueError`, with no private snapshot values in messages. Future adapters must not expose trusted-input validation failures as resource-disclosure responses.
2. Check organizer ownership before version/closure decisions. A wrong actor always receives the same REJECTED/INACCESSIBLE outcome for valid inputs, with no version, status, start or occupancy disclosed.
3. A different expected version returns REJECTED/STALE. Matching versions then require an active, non-cancelled plan with `evaluated_at < starts_at`. Cancelled, equal-to-start and later inputs return REJECTED/CLOSED.
4. A matching-version authorized open-plan evaluation returns APPLIED with `cancelled=True`, `version_delta=1`, no reason. It describes effects for a future coordinator; it does not write or mutate anything. Rejected outcomes have `cancelled=None`, `version_delta=0` and the typed reason, no other private fields.
5. No UNCHANGED cancellation outcome in this proposal. The accepted packet explicitly grants matching request-decision/withdrawal replays, not cancellation replay. Propose an old expected version after cancellation as STALE; a current-version already-cancelled snapshot as CLOSED. No cancellation reversal, implicit replay success or rescheduling. This behavior requires acceptance of this proposal before implementation.

No capacity/count/request collection is needed by the cancellation evaluator. It does not release seats, withdraw requests, promote pending guests or rewrite request history. The version effect must never be applied separately from cancellation in a future write coordinator.

## Acceptance cases if implementation is authorized

| Area | Required checks |
| --- | --- |
| Valid application | Organizer, matching positive version, active plan at one microsecond before start yields exactly cancellation and +1 version effect. Test multiple positive versions. |
| Validation | Reject invalid snapshot/actor/expected version inputs; IDs of wrong types, non-bool cancelled flag; bool, float, string, null, zero and negative current/expected versions; naive/non-UTC/non-datetime start and evaluation instants. |
| Cutoff and version | Equality/after-start and cancellation reject at matching version. Different expected versions, lower or higher, reject stale on active, cancelled and past snapshots; stale has no effect. |
| Access | Unrelated guest returns identical inaccessible payload across current/stale versions, active/cancelled and before/equal/after start, before domain reasons. No private fields. |
| Retry/terminality | Apply the returned effects to a new snapshot: old-version retry is stale, new-version retry is closed. No result uncancels or transfers requests. |
| Purity | Frozen snapshots/outcomes, unchanged inputs, deterministic historical supplied instants, no system clock. Rejections carry zero effects. |
| Composition with S1 | Build an otherwise identical S1 PlanSnapshot with cancelled=True after application, preserving capacity/approved_count. Every previously legal fresh request action rejects closed; each authorized matching S1 request-state replay remains unchanged. Original requests remain immutable, approved-count arithmetic unchanged; no seat release/promotion. |

Sequential tests establish only pure evaluation and composition, not database isolation or races. Cancellation versus approvals/withdrawal, version changes during lock waits, clock cutoff after waiting, rollback and atomic metadata writes remain future PostgreSQL integration cases.

## Exclusions and future boundary

No persistence, write coordinator, tables, migrations, API routes, HTTP mapping, UI, identity/authentication/eligibility, projections, dependencies, CI activation, frozen OpenAPI edits or unrelated changes. Do not implement resize, creation, rescheduling, cancellation undo or timezone conversion. Theatre-local/IANA mapping remains separate. No timestamps/retention policy chosen here.

A separately authorized future coordinator must acquire the plan row lock (then target request lock only when relevant), reload owner/state/version, compare the current expected version inside the locked operation, read database wall clock after required locks, and apply cancellation, version and metadata atomically. Failed operations change none. Counts and historical request rows remain intact; closed-plan availability/access projections require their own reviewed contract. No in-process lock or caller snapshot can prove concurrent safety. Identity/contract blockers D-020–D-023 remain unchanged.

## Verification if authorized

From `backend/`, using approved uv 0.13.9 and CPython 3.12.16:

```sh
uv lock --check
uv sync --locked
uv run --locked python -m pytest -W error tests/test_plan_cancellation.py
uv run --locked python -m pytest -W error
```

Repeat targeted tests after integration. Check executable diff against the exact two new paths, unchanged S1 files, HTTP wiring, dependency/lock files, workflows, database and Android files, and frozen OpenAPI SHA-256 `f39e36a7d4ae7014207e56905a2463703035bd6284d3720e2324778487f3333b`. Record actual checks and limitations. No implementation or new runtime tests are authorized by preparation of this proposal.

## Preparation evidence

Backend /root/b01_backend, Data /root/b01_data and Quality /root/b01_quality supplied independent read-only recommendations from detached worktrees at merged S1 baseline b296199. All recommended cancellation alone. Backend favored reusing S1 PlanSnapshot and deferring version verification; Data/Quality recommended explicit current-version verification. Manager selected the dedicated minimal versioned snapshot so the pure evaluator checks both approved ownership and version preconditions without changing S1 or claiming a complete coordinator. Positive integer representation and precise rejection/retry behavior are proposed choices. Model controls exposed; execution inherited with exact runtime identifiers undisclosed. No worker edits or executable checks. Independent proposal review is recorded in the [review record](../reviews/b01-s2-proposal.md).
