# B01-S1 — Framework-free request transitions and capacity

**Proposed. Awaiting explicit implementation authorization.** AP-014 authorizes this proposal and its review. The policy source is the [accepted B01 packet](../../product/decisions/b01-meetup-rules.md). P1 priority. High risk for domain invariants because approval and withdrawal affect occupancy.

| Role | Assignment if authorized | Exclusive file ownership |
| --- | --- | --- |
| Manager | Confirm scope, allocate isolated worktrees, integrate reviewed work, record results | Shared governance and task/review records |
| Backend | Implement the pure internal transitions and capacity calculation. Moderate capability | `backend/day_backend/domain/request_transitions.py` |
| Data | Specify and verify snapshot consistency assumptions, seat deltas and the future transaction boundary. High capability | Read-only review of the implementation |
| Quality | Add and run focused unit tests against the agreed interface. Moderate capability | `backend/tests/test_request_transitions.py` |
| Independent Reviewer | Review the integrated implementation, invariant coverage and scope. High capability | Read-only review independent of implementation |

The Manager confirms the shared interface first. Backend and Quality may then work in isolated worktrees with disjoint write scopes. Data reviews the rules and test expectations before integration. The independent reviewer checks the candidate diff and executed evidence. Close actionable findings and repeat affected checks before handoff. The existing scaffold, dependency files, workflows, frozen OpenAPI, and database files are outside the allowlist.

## Proposed behavior

- Use a pure Python standard-library module. Take an immutable plan snapshot (plan ID, organizer ID, UTC start, cancelled flag, capacity, approved count), a request snapshot (plan ID, requester ID, current status), an actor ID, an action, and a caller-supplied UTC evaluation instant. IDs are opaque synthetic values in tests. The caller supplies one coherent snapshot, including the target when it is approved.
- Validate integer capacity from 1 through 10 and integer occupancy from zero through capacity. Reject booleans as counts and inconsistent trusted snapshots, including an approved target with zero approved count or a target requester who is the organizer. Require timezone-aware UTC instants. Compute available seats as capacity minus approved count. Pending requests occupy no seats. Only return computed availability to callers with permission to see the plan summary in a future integration.
- Verify request-to-plan association and actor before status-dependent decisions. Only the organizer can approve or decline, and only the request owner can withdraw. Wrong actor and wrong plan produce the same inaccessible outcome without disclosing status or occupancy.
- A matching authorized approval, decline or withdrawal replay is unchanged, including after closure. For fresh actions, reject if cancelled or evaluation time is at or after start. While open, pending may become approved only if a seat is free, declined even while full, or withdrawn by its requester. Approved may be withdrawn by its requester. Declined and withdrawn are terminal. An old approval cannot restore a withdrawn request.
- Return a typed applied, unchanged or rejected outcome. Applied results include the new status and seat delta (+1 on approval, −1 on approved withdrawal, 0 otherwise). Unchanged and rejected outcomes have no seat effect. Use distinct internal reasons for inaccessible, closed, invalid transition and full. Leave HTTP error precedence and mapping to a reviewed transport design. A seat release changes only the target request and its seat effect, with no automatic promotion.

This slice covers existing-request behavior from B01-1, B01-3 and B01-4, terminality from B01-2, and the cutoff and capacity arithmetic from B01-5 and B01-6. Defer request creation, lifetime uniqueness enforcement, cancellation and resize commands, writers and optimistic versioning, scheduling and timezone conversion, and all B01-7 read projections. Keep FastAPI unwired from the module. No new dependencies, UI, identity, eligibility, authentication, persistence, migrations, or OpenAPI changes.

Before future integration, separately authorize the write coordinator and verify the [approved B01 transaction rules](../../product/decisions/b01-meetup-rules.md#transition-and-concurrency-notes). The coordinator must enforce lifetime uniqueness, check association and actor within the locked operation, obtain a fresh post-lock occupancy count and database wall clock, and apply the status, occupancy consequences and metadata atomically. Sequential unit tests cannot establish concurrent safety.

## Acceptance and verification

| Area | Proposed unit checks |
| --- | --- |
| Capacity | Valid limits 1 and 10, invalid 0 and 11, invalid types and counts, empty and full availability, an approved target with zero occupancy, an organizer as target requester, and naive or non-UTC instants. At one seat, applying one approval's effect to a new snapshot blocks a second approval, leaving it pending. |
| Legal changes | Pending approval adds one seat, pending decline/withdrawal change no seats, and approved withdrawal releases exactly one. Decline remains possible while full. Declined and withdrawn cannot reopen. |
| Closure and retries | A fresh action succeeds immediately before start when otherwise valid. Equality, later time and cancellation reject fresh actions. Matching authorized replay of each of the three actions has no effect even when closed. Retrying an old approval after withdrawal cannot restore approval. |
| Access and purity | Wrong actor or wrong plan returns an inaccessible result before replay or domain rejection and reveals no private fields. Cover an organizer trying to withdraw for a guest, a requester trying to decide, and a different guest trying to withdraw. Inputs remain unchanged, and outcomes do not depend on the system clock. |

From `backend/`, run `uv lock --check`, `uv sync --locked`, `uv run --locked python -m pytest -W error tests/test_request_transitions.py`, and `uv run --locked python -m pytest -W error` using the approved toolchain. Repeat the targeted suite after integration. Check the diff against the two executable paths, verify the frozen OpenAPI SHA-256 and unchanged HTTP wiring, and record actual tests, results and limitations. No test implementation or execution is part of this proposal.

**Required later UI acceptance case.** When a requester initiates withdrawal of their pending or approved request, explain before submission that they cannot request to join the same plan again. Require affirmative confirmation. Cancel or dismiss sends no withdrawal and leaves request status and occupancy unchanged. Confirm submits the withdrawal. On success show the withdrawn state without a rejoin control. Successful approved withdrawal frees one seat. The pure function does not carry a UI confirmation flag.

## Proposal preparation and review

AP-014 bounded this preparatory assignment to documentation. Backend (`/root/b10_backend`), Data (`/root/b12_data`) and Quality (`/root/b01_quality`) supplied read-only recommendations in separate detached worktrees at merge commit `09fa3ea`. Each checked the baseline worktree and frozen contract checksum. Quality supplied the transition, actor, cutoff and replay cases and checked the documented local test commands. The Manager owns this document and the shared governance changes. Backend recommended scoped snapshots and approved-count input. Data proposed a full request collection to derive the count. Use the scoped snapshot here to keep creation, collection management and uniqueness out of the slice, and retain Data's coherent-snapshot and post-lock requirements for future integration. Proposal completion requires independent review, correction closure, Markdown link and path checks, and verification of the frozen contract. The working agents used inherited execution with undisclosed model identifiers.

Independent Reviewer `/root/b12_independent` checked the actual approval comment, reviewed-head ancestry, eight Markdown-only paths and 79 relative links, unchanged Android/backend/workflows, and frozen OpenAPI checksum. The reviewer assessed actor and plan checks, cutoff and replay cases, withdrawal confirmation, and the future transaction proof boundary. No actionable findings. The reviewer made no edits and used inherited execution with an undisclosed model. Manager link, whitespace, path and checksum checks passed. No runtime tests or hosted workflows ran. Implementation remains pending human authorization.
