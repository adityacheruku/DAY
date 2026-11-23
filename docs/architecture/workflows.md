# Domain workflows and invariants

> Phase 2A reconciliation: capacity, request-lifecycle, screening-edit, and private-coordination rules below remain Phase 1 proposals, not newly approved decisions. See the [decision register](../governance/decision-register.md). The historical active-user check is not sufficient to implement the revised Google/OTP, mandatory phone, and 18+ requirements; identity/profile implementation is blocked pending D-020–D-022.

## Plan state and membership

Persistence has two plan states: `active` and `cancelled`. Public status is derived at read time: cancelled takes precedence; otherwise `upcoming` when database time is before `starts_at`, and `past` at or after it. No completion worker or state transition is needed at start time.

`companion_capacity` counts guests only. `approved_count` is the number of approved join requests and is never stored as an independent counter. `available_spaces = capacity - approved_count`. There is exactly one host, who cannot submit a join request to their plan. Membership is host ownership or request state `approved`.

| Operation | Actor | Preconditions | Atomic result |
| --- | --- | --- | --- |
| Create | Active user | Active catalog IDs, future instant, capacity 1–10 | Active plan, host assigned from session, version 1 |
| Patch | Host | Upcoming; correct If-Plan-Version; capacity ≥ approved count | Change capacity and/or note; increment version |
| Cancel | Host | Upcoming active plan; correct If-Plan-Version | Mark cancelled, increment version; keep request/message history |
| Request | Non-host | Upcoming active plan; at least one free place; no existing request | Pending request; increment plan version |
| Approve | Host | Upcoming active plan; pending request; free place | Approved request; increment plan version |
| Decline | Host | Upcoming active plan; pending request | Declined request; increment plan version |
| Withdraw | Requester | Upcoming active plan; pending or approved request | Withdrawn request; increment plan version; revoke membership |
| Post message | Host or approved guest | Upcoming active plan | Append one message; plan version unchanged |

Request states are `pending`, `approved`, `declined`, and `withdrawn`. Only pending → approved/declined/withdrawn and approved → withdrawn are valid. A request cannot be reopened. Cancellation does not rewrite requests; clients display the cancelled plan alongside historical request state. Pending requests on past plans remain historical pending rows with no permitted action.

Decision/withdraw endpoints are deterministic: repeating a decision already applied returns the current matching state without changing timestamps or version. A contradictory terminal decision returns 409. Repeating a completed withdrawal returns the existing withdrawn resource, even after start/cancellation. These no-op responses do not relax time checks on new transitions. Cancellation is protected by If-Plan-Version: a retry with its original version returns 412; fetch the plan to confirm cancellation.

## Approval and capacity

1. Authenticate actor and begin unit of work.
2. Lock the plan row, then the target request. Read the database clock after locks.
3. Check ownership and request/plan association. Handle matching decision replay without mutation.
4. For a new transition, enforce active/upcoming state and pending status.
5. Count approved requests. For approval, reject with `PLAN_FULL` if count equals capacity.
6. Transition request, increment plan version and timestamps, record metadata-only audit event, commit.

Request creation, withdrawal, cancellation, capacity reduction, and message insertion acquire the same plan lock. Thus an approval cannot race a capacity reduction, and a withdrawn member cannot send a message based on stale membership. A write authorized immediately before withdrawal may commit first; withdrawal cannot retract already delivered content.

Capacity is checked when requesting and again when approving. Multiple pending requests may exceed remaining capacity. Filling a plan does not automatically decline pending requests; approval fails until a space opens. Full plans are discoverable unless `available_only=true` is supplied.

## Creation idempotency

Plan, request, and message creation require `Idempotency-Key` UUIDs. Scope keys by user, operation name, and key. Store normalized payload digest, target ID, response status/body, and expiry in the same transaction as the domain write. Retain for 24 hours. A different payload with the same key returns `IDEMPOTENCY_CONFLICT`; a matching replay returns the original result after current read authorization is rechecked. A revoked member cannot replay a private message response.

Before any plan lock, creation acquires a PostgreSQL transaction-scoped advisory lock derived from the full actor/operation/key tuple, then reads the unique idempotency record. Hash collisions only serialize unrelated tuples; full tuple comparison determines identity. On a new key, the domain write and final complete idempotency row are inserted in the same transaction. A rolled-back write leaves no record. Lock waits are bounded; timeouts return a retryable 503. After 24 hours there is no deduplication guarantee. Request row uniqueness still prevents duplicate requests, returning `REQUEST_EXISTS` for a fresh key. No automatic client retry beyond the retention window is allowed.

## Discussion and history

Messages are plain text, immutable, and ordered by a per-plan positive integer `sequence`. Insertion increments the plan's private `message_sequence` counter under its row lock and assigns that sequence to the message in the same transaction. This counter is unrelated to capacity and does not increment the public plan version. Polling uses a signed high-water sequence and an `after` cursor, so equal timestamps or clock corrections cannot skip messages.

Host and approved guests may read history after start/cancellation, but cannot post. Withdrawn, declined, and pending guests see public plan details and their own request only. API responses never include a private note for these users. The retained member-only guest-list proposal does not authorize broader disclosure. Publicly visible profile attributes are restricted to name and age; age semantics remain unresolved. Mobile numbers, Google subjects, verification details, sessions, and email addresses are not exposed.

## Time and catalog validity

Creation accepts a UTC/offset RFC 3339 instant and canonical movie/theatre IDs. Local date is derived from theatre timezone, never from the device or HTTP server timezone. The backend confirms future time but does not verify that a cinema offers that screening. No change to a theatre's zone is allowed once referenced by plans; correct a bad catalog record through a versioned replacement record. Catalog records become inactive rather than being hard-deleted. Existing plan details retain access to inactive catalog entries.
