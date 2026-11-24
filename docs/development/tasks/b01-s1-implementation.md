# B01-S1 implementation contract — AP-015

User explicitly approved implementation on 2026-11-24 against proposal commit a8d256c, reviewed PR, governance updates and acceptance before merge. This supersedes proposal-only execution limits for this slice. Priority P1; high domain-invariant risk. No merge authorization.

Manager /root exclusively owns governance, this contract and review record. Baseline a8d256cf6a4efcb8e7f4b4e53bb4dae8d23ed289. Inputs: b01-request-transitions-proposal.md, accepted B01 packet, AGENTS and role handbook. No persistence, transport, UI, auth, migrations, dependencies, frozen contract or unrelated changes.

## Shared interface confirmed by Manager

Python stdlib frozen dataclasses and enums. RequestStatus: PENDING, APPROVED, DECLINED, WITHDRAWN; Action: APPROVE, DECLINE, WITHDRAW; OutcomeKind: APPLIED, UNCHANGED, REJECTED; RejectionReason: INACCESSIBLE, CLOSED, INVALID_TRANSITION, FULL. Enum values lowercase. PlanSnapshot(plan_id: str, organizer_id: str, starts_at: datetime, cancelled: bool, capacity: int, approved_count: int); RequestSnapshot(plan_id: str, requester_id: str, status: RequestStatus). transition_request(plan, request, actor_id, action, evaluated_at) -> TransitionOutcome(kind, new_status=None, seat_delta=0, reason=None). Unchanged/rejected expose no status or occupancy. available_seats(plan) -> int. Invalid trusted snapshots/types/times raise ValueError. UTC means aware with zero UTC offset. Association/actor checks precede status-dependent decisions. Validate snapshots even for unauthorized inputs; these errors describe invalid trusted inputs, never private response payloads. No system clock.

## Exclusive assignments

| Role / identity | Tier / responsibility | Worktree / allowed write |
| --- | --- | --- |
| Backend /root/b01_backend | Moderate; implement interface and all proposal invariants | /workspace/day-b01-backend; backend/day_backend/domain/request_transitions.py only |
| Quality /root/b01_quality | Moderate; acceptance unit tests against shared interface | /workspace/day-b01-quality; backend/tests/test_request_transitions.py only |
| Data /root/b01_data | High; snapshot, seat arithmetic and future transaction/architecture review | /workspace/day-b01-data; read-only |
| Independent Reviewer /root/b01_independent | High; integrated diff, scope and executed evidence review | /workspace/day-b01-review; read-only |

Supported agent overrides are exposed; use inherited execution (actual runtime model undisclosed), no model override/cost claim. Backend and Quality may commit only their assigned file; reports returned to Manager via messages, persisted here/review record by Manager. No shared file edits by workers. At most two implementation workers concurrently. Ownership transfers explicitly to Manager on completion; corrections return to owner.

## Acceptance and completion

Implement and verify every acceptance row in approved proposal. Data review precedes integration; independent reviewer checks integrated candidate and evidence, closes all actionable findings. Manager cherry-picks scoped commits, repeats focused tests, runs uv lock --check, uv sync --locked, uv run --locked python -m pytest -W error tests/test_request_transitions.py and uv run --locked python -m pytest -W error from backend with approved tooling. Verify executable allowlist, frozen checksum and unchanged HTTP wiring. Persist actual evidence, limitations, approval/backlog/status, create reviewed private PR, stop for acceptance before merging. Sequential tests do not prove concurrency, uniqueness, transactional atomicity or future transport/UI behavior.

## Worker completion and integration

Backend commit 47ab6eb and Quality commit bb15d129d8bfec81cc52a8368191e7134c837c3a each changed only the exclusive assigned file; clean handoffs transferred ownership to Manager. Data reviewed both before integration with no findings. Manager cherry-picked them as 5325b5e and dee56a8; targeted 119 and full default backend 129 tests passed. See [persisted verification](../reviews/b01-s1.md). Distinct independent review accepted candidate 62da5fc after verified closure of governance formatting finding B01-R1. Acceptance and merge remain pending; see the review record for independently repeated checks.

## Human acceptance and merge — AP-016

User accepted B01-S1 on 2026-11-24. Manager verified PR #8 exact head 5807f306b1804a20620417ffe14028619f0a3423, unchanged main a8d256cf6a4efcb8e7f4b4e53bb4dae8d23ed289 and clean merge state, then merged at b296199c9cf7a235f77f261547991f7923278022. Fetched remote main contains the reviewed head and identical tree; frozen OpenAPI checksum unchanged. B01-S1 is done and accepted. Earlier pending-acceptance text records the pre-acceptance handoff. Next proposal only is authorized.
