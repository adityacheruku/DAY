# ADR 0006: Contract-first REST and bounded retries

Status: Proposed for Phase 1 review  
Date: 2026-11-23

## Context

Mobile networks lose responses, concurrent clients edit plans, and resource projections differ by membership and time. The architecture must describe retry behavior before implementation.

## Decision

Use versioned HTTPS JSON REST and OpenAPI 3.1. Require UUID idempotency keys for plan/request/message creation with a 24-hour replay window. Host plan edits/cancellation require `If-Plan-Version`; return 428 when absent and 412 when stale. Use typed problem responses and signed keyset cursors. Other request transitions are deterministic under locks.

Use a domain version header instead of HTTP If-Match because a plan's rendered status and actor-specific details are not stable representations of the stored version. Do not expose misleading ETags. Safe GET retries are bounded; authentication exchange/rotation never silently retries consumed credentials.

## Alternatives

Blind retries duplicate plans/messages. A request UUID field in every payload could work but is less uniform than a header. Offset pagination is simple but shifts with concurrent inserts. GraphQL is unnecessary for the bounded resource-oriented workflows.

## Consequences

Idempotency data is temporarily sensitive and needs retention and current-access checks. Clients must retain operation IDs across retries. Mutable discovery filters remain live rather than repeatable snapshots. Breaking contract changes require a new major version and compatibility planning for installed apps.
