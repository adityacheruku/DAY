# Verification strategy

## Phase 1 checks

Validate Markdown links, YAML syntax, local OpenAPI references, operation-ID uniqueness, path parameters, required properties, and alignment among domain workflows, schema, and contract. Review Mermaid source for matching entities and dependency direction. These checks cannot verify runtime behavior, database query plans, or rendered Android accessibility.

No application tests, runtime services, migrations, screens, or deployment should be added to perform Phase 1 verification.

## Future verification after implementation authorization

| Layer | Meaningful tests |
| --- | --- |
| Android domain/ViewModel | Request states, capacity conflict recovery, cached public/stale state, navigation effect handling |
| Android identity/data | Single-flight refresh, atomic credential replacement, lost refresh response reauthentication, credential clearing |
| Compose | Accessibility, large text, timezone labels, lifecycle resume, active/past/cancelled actions (only once screens exist) |
| Backend domain | Allowed transitions, host exclusion, guest capacity, start boundary, private projection policy |
| PostgreSQL integration | Two approvals for one place; approval versus capacity reduction/cancellation/withdrawal; discussion post versus withdrawal |
| Contract | Request/response validation, unknown fields, problem envelopes, all role/status combinations, private data absence |
| Identity integration | Wrong issuer/audience/azp/signature/nonce/expiry; challenge reuse; duplicate Google identity provisioning |
| Idempotency | Parallel same-key creates, changed payload, rollback, key expiry, reauthorization on private replay |
| Operational | Connection budget, load envelope, timeout behavior, backup restore, secret and dependency scanning |

Use real PostgreSQL for concurrency tests; SQLite and mocked repositories cannot verify row-lock behavior. Use a controlled token-verifier adapter for ordinary automated tests, plus isolated integration checks against configured Google test accounts. Never put a real token in a fixture.

## Required race schedules

- One remaining space, two approvals: one 200 and one 409; approved count never exceeds capacity.
- Capacity reduction to approved count versus approval: serialize, allowing either valid outcome but never overfill.
- Cancellation versus request/message: earlier locked transaction may commit; later transaction must observe cancellation and fail.
- Withdrawal versus message: a message that wins the lock may commit; a message after withdrawal fails. Private replay after withdrawal fails.
- Two refreshes with one credential: first may rotate; second revokes the family as reuse. Client single-flight prevents normal duplicate refresh.
- Plan edit with stale version: 412, no mutation. Missing version: 428, no mutation.
- Lock held across start time: obtain clock after lock and reject the new transition even if its request arrived before start.

## Time and pagination cases

Test UTC midnight, theatre/device zone mismatch, daylight saving gaps/folds, different zones for the same local date, equal timestamp cursor tiebreaks on regular lists, monotonic message sequences despite timestamp ties/clock corrections, empty discussion poll, late inserts during discovery traversal, altered/expired cursor, and inactive catalog references on historical plans. Assertions must compare membership and capacity against the database, not response counters alone.

Performance and availability targets are hypotheses until measured in a representative environment. No runtime pass or deployment readiness should be inferred from Phase 1 document validation.
