# Backend architecture

> Phase 2A reconciliation: the [decision register](../governance/decision-register.md) approves Google and OTP login with mandatory mobile verification, 18+, and public name+age only. The frozen identity/profile contract and schema are incomplete and blocked from implementation; no routes, fields, linking rules, or assurance method are specified here. Other Phase 1 mechanisms remain proposals.

## Proposed stack

Python FastAPI with Pydantic transport schemas, SQLAlchemy 2 async adapters, an async PostgreSQL driver, Alembic migrations, and pytest-based tests are the proposed implementation tools. The [B06 toolchain baseline](../development/toolchain-baseline.md) records the selected versions and when each dependency is needed. Lock generation and runtime checks belong to authorized scaffolding. PostgreSQL 17 is the infrastructure baseline; verify support at provider selection. No Python package, routes, ORM models, or migrations are implemented here.

## Boundaries

| Module | Owns | Interfaces used by others |
| --- | --- | --- |
| Identity | Historical Google/challenge/session design; reviewed Google+OTP/mobile-verification redesign pending | Authenticated actor and session verification; eligibility/phone gating unresolved |
| Profiles | Historical display-name/status design; approved public name+age requirement not yet modeled | Minimal public profile projection; age semantics pending |
| Catalog | Movie and theatre reference data | Active catalog lookup, theatre timezone |
| Plans | Plan aggregate and discovery | Locked plan access, membership-safe plan projections |
| Participation | Request lifecycle and approval rules | Membership check and approved count within a unit of work |
| Coordination | Private meetup-note policy and discussion | Authorized read/write discussion use cases |

The plans table stores the meetup note; the coordination application policy controls its projection. Membership comes from host ownership or an approved request, not an independently mutable role table.

Routes validate transport structure, resolve identity, invoke application use cases, and map results/errors. They do not contain business rules or call ORM queries directly. Application ports cover repositories, unit of work, clock, token verifier/signer, entropy, and audit recording. Domain rules are framework independent.

## Transactions and concurrency

PostgreSQL uses READ COMMITTED with explicit row locks; no in-memory mutex is a correctness boundary. Creation first acquires its idempotency advisory lock. All writes involving an existing plan then acquire its row lock before a request row if applicable. Discussion writes and capacity edits use the same order. Count approved requests after acquiring the plan lock. Every operation checks account status and authorization inside its transaction; new state changes also check plan cancellation and start time. Authorized no-op replays follow the documented replay rules.

For time-sensitive writes, obtain database `clock_timestamp()` **after** acquiring locks; transaction-start `now()` can be stale after a lock wait. Capture this checked time once for that decision. Authorization is evaluated against current membership in that transaction. Plan cancellation and a competing write serialize on the same plan lock.

No external network call is made while holding plan/session locks. In the historical Google factor proposal, signature verification occurs before the identity transaction. The transaction locks the challenge, checks its expiry/consumption, and creates or locates the unique identity. This sequence alone must not grant full access: mandatory mobile verification and unresolved eligibility gating require a reviewed replacement design (D-020–D-022). A conflict on `(issuer, subject)` is retried by re-reading the existing user inside a new transaction, without consuming a challenge on rollback.

Transient database deadlocks/serialization failures may be retried internally with bounded backoff for idempotent use cases. Do not retry authentication rotation using a consumed refresh secret. Transaction commit precedes HTTP success. Connection loss after commit is handled by creation idempotency or a fresh read for deterministic actions.

## Reads and authorization

Discovery queries use a consistent statement snapshot for capacity and status. Detail retrieval returns a discriminated public or member projection. Host request lists include requester display names; ordinary viewers cannot enumerate requests. Participant lists and notes are available only through the member projection. Discussion reads combine membership and message lookup in one transaction/snapshot so a request cannot authorize from an earlier cached check.

An unauthorized resource-specific request uses 404 when existence would reveal private information (request IDs, discussion). An authenticated public-plan viewer attempting a host-only edit receives 403. The OpenAPI contract specifies error envelopes; transport status is not a substitute for use-case policy.

## Operational concerns

Stateless FastAPI instances share no local durable state. Each request has a correlation ID and deadline. Bound database pools, statement timeouts, payloads, and pagination. Use an internal unprivileged cleanup job for expired challenges, refresh history, and idempotency records; it is not needed to calculate a plan's past status. Health probes and metrics are internal infrastructure endpoints outside the public product API.

API-generated IDs use UUIDs. Logs carry resource IDs and reason codes only where useful; never log request/response bodies from authentication, profiles, notes, or discussion. OpenTelemetry traces exclude personal content. No event broker or background notification delivery is required in the initial architecture.
