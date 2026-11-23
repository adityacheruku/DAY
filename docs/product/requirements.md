# Functional and quality requirements

> Phase 2A implementation block: the frozen OpenAPI and existing database design do not yet express the approved phone and age requirements. Do not implement identity/profile behavior against those conflicting specifications (D-020–D-022). No extra personal-data collection or verification method is authorized here.

These are acceptance criteria for a future implementation, not executed tests. Confirmed product requirements are distinguished from remaining Phase 1 technical/domain proposals in the [decision register](../governance/decision-register.md).

| ID | Requirement | Acceptance scenario |
| --- | --- | --- |
| ID-01 | Google sign-in | Google login is approved; token validation and stable-subject behavior remain proposed technical mechanisms. A Google credential alone must not bypass mandatory phone verification or the unresolved eligibility policy. |
| ID-02 | Private sessions | A rotated refresh credential cannot create another session; observed reuse revokes its session family. This is a retained Phase 1 technical proposal. |
| ID-03 | Mandatory mobile verification | Both mobile OTP login and Google login require verified mobile access for every account. Provider, linking, recovery, and wire/data design remain blocked for review (D-004, D-022). |
| ID-04 | Minimum age 18+ | The 18+ policy is approved; the assurance method is blocked (D-020). Self-reported age, Google login, or phone OTP cannot be treated as proof of adulthood. |
| PF-01 | Minimal public profile | Publicly visible profile attributes are name and age only; no photograph. Phone, Google subject, verification details, and sessions remain private. Age source/update semantics are unresolved (D-021). |
| PL-01 | Create a plan | An authenticated host supplies valid catalog IDs, an offset-bearing future start instant, capacity 1–10, and an optional private meetup note. |
| PL-02 | Discover plans | Only upcoming, active plans appear; filters and cursor pagination are stable for a given traversal boundary. Counts may change as people join. |
| PL-03 | Date semantics | Filtering by local date evaluates each plan in its theatre's IANA timezone, including daylight saving transitions. |
| PL-04 | Edit safely | Only the host can edit capacity or meetup note. A stale If-Plan-Version fails; capacity cannot fall below the approved count. |
| PL-05 | Cancel | Host cancellation makes the plan read-only, prevents all future joins and messages, and preserves readable history for authorized members. |
| JR-01 | Request to join | A non-host can submit one request while a plan is upcoming and has space. A duplicate does not create another row. |
| JR-02 | Decide a request | Only the host can approve or decline a pending request. An approval locks the plan and cannot overfill it. |
| JR-03 | Withdraw | A guest may withdraw their pending or approved request before start. An approved withdrawal frees exactly one place and revokes private access atomically. |
| JR-04 | Concurrent approvals | Given one free place and two concurrent approvals, exactly one succeeds and the other returns a capacity conflict. |
| CO-01 | Coordinate | Only the host and currently approved companions can read the meetup note, guest list, and discussion; other users receive no private fields. |
| CO-02 | Discussion | An authorized member can post plain text before start; request replay does not duplicate a message. After start/cancellation, the discussion is read-only. |
| AU-01 | Object authorization | Guessing a plan, request, or message ID never grants membership or permits host actions. |
| TM-01 | Time boundary | Request, decision, withdrawal, cancellation, edits, and messages fail at or after the stored start instant using the database clock. |

## Quality targets

Initial sizing assumptions: 10,000 registered users, 1,000 daily active users, 200 simultaneous users, 100,000 retained plans, and a 50 requests/second peak. Re-evaluate from measurement; these are not measured load results.

- Provisional API target: p95 < 500 ms for catalog/discovery reads and < 800 ms for writes, at the assumed peak, excluding Google network verification and cold starts.
- Provisional production availability target: 99.5% monthly; no availability claim until operated and measured.
- Capacity and authorization correctness take priority over response latency.
- Discovery and discussion use keyset pagination and bounded page sizes, not unbounded collection responses.
- Android should show cached public listings during connectivity loss and explicit stale status. Mutations require a network response; no queued offline approvals, joins, or messages.
- Future Compose UI must support TalkBack, scalable text, contrast, and clear timezone/capacity information. No screens are specified or created here.
- Structured logs must exclude credentials, profile details, meetup notes, and message bodies.

Traceability: [workflows](../architecture/workflows.md), [contract](../api/openapi.yaml), [database](../data/database-design.md), and [verification](../quality/verification.md) define the corresponding mechanisms.
