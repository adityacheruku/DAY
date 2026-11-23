# ADR 0003: PostgreSQL and serialized plan mutations

Status: Proposed for Phase 1 review  
Date: 2026-11-23

## Context

Several pending requests may compete for the final place. Host capacity edits, cancellation, and guest withdrawal race with approval and message posting. Application instances may scale horizontally.

## Decision

Use PostgreSQL, READ COMMITTED transactions, and a common plan-row lock before request rows. Count approved requests after locking. Derive membership from the host or an approved request; do not maintain a separate membership table or cached approved counter. Compute available spaces from authoritative rows. Check the database clock after lock acquisition.

Creation idempotency uses a transaction-scoped advisory lock on the actor/operation/key before plan locking, then a unique persisted record. Advisory hash collisions only serialize unrelated operations and cannot merge records; compare the full unique tuple and payload digest.

## Alternatives

Client checks and process mutexes fail across instances. An unlocked count followed by insert/update allows overfill. A separate counter plus membership table would require extra reconciliation. Serializable transactions are viable but add retry pressure when a shared explicit aggregate lock already fits the workload.

## Consequences

Popular plans serialize writes and may return bounded lock-timeout 503 responses. Lock order must be consistent in every writer. Real PostgreSQL concurrency tests are mandatory in future implementation; database constraints alone cannot enforce aggregate capacity. Sharding is deferred.
