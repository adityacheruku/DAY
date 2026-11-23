# HTTP API conventions

> Phase 2A contract freeze: OpenAPI YAML remains byte-for-byte unchanged. Phase 2A only annotates surrounding Markdown; it does not add OTP endpoints, eligibility states, profile fields, or new response shapes. See D-020–D-022 for unresolved design gates.

[openapi.yaml](openapi.yaml) is the frozen Phase 1 transport proposal. Its identity/profile sections are not an authoritative implementation contract for the revised MVP: they omit phone/OTP and public age and allow an incomplete Google-only session flow. The [decision register](../governance/decision-register.md) governs the approved requirements; affected implementation is blocked until reviewed replacement specifications exist. Other contract mechanisms remain proposals, not blanket approvals. This document explains retained cross-cutting semantics. `/v1` is the version prefix. The example origin `https://api.day.example` is reserved documentation, not a deployed service.

## Authentication and visibility

All product endpoints require a Day bearer access token. Challenge creation, Google exchange, and refresh are unauthenticated but rate limited. Logout revokes the current Day session; it does not revoke the Google account or sign the device out of Google.

The Google token-verification behavior below is a retained technical proposal, not a complete login contract. Validate trusted issuer, signature/algorithm, audience for the configured server client ID, expiry/issued-at bounds, and server challenge nonce. Accept only explicit issuer variants, normalize after validation, and validate `azp` when present against configured allowed clients. Never trust a client email or a decoded but unverified token. Return Day credentials rather than Google credentials only under the eventual reviewed access policy. A valid Google factor must not bypass mandatory phone verification, and phone possession does not establish adulthood.

Public plan means visible to any **authenticated** Day user. A plan detail is either a `public` projection or a `member` projection. The latter contains meetup note and approved participant summaries. List endpoints always return summaries. Responses containing personal, membership, note, or discussion data use `Cache-Control: no-store`; initial HTTP contract uses no-store for all authenticated endpoints, with Android maintaining only explicit public DTO caches.

## Wire format

- JSON UTF-8; UUID identifiers; snake_case fields; enum values lowercase.
- Instants use RFC 3339 with an explicit offset on input and `Z` on output. Theatre-local date uses `YYYY-MM-DD`, separate from `starts_at`.
- Unknown request fields are rejected with 422. Clients must tolerate additional response fields and unknown future enum values safely. Additive response changes are allowed within v1; required request changes or incompatible semantics require a new major contract.
- Trim display names, notes, and message edges before length validation. An empty note normalizes to null. Message bodies and names cannot normalize to empty. Render all content as text, never HTML.
- No client-supplied host ID, request owner, author ID, count, status, or timestamps is writable.
- Requests and messages are limited to 16 KiB at ingress; Google exchange up to 32 KiB. Error bodies do not echo sensitive input.

## Pagination

All list responses have `items`, `next_cursor`, and no total count. Normal list cursors are null at exhaustion; discussion always returns a non-null polling cursor. `limit` defaults to 20, maximum 100. Cursors are opaque, signed, filter-bound, actor-bound where private, and valid for 24 hours. Altering filters with a cursor returns 400 `INVALID_CURSOR`.

Discovery sorts ascending `(starts_at, id)` and includes only active plans whose start is after the current database time. The initial cursor captures an upper creation-time bound to exclude newer plans while traversal continues. My plans sort descending `(starts_at, id)`; requests descending `(created_at, id)`; catalogs ascending `(normalized title/name, id)`. All regular list cursors capture that upper creation-time bound. Catalog edits, newly committed concurrent inserts, time passing, or live capacity changes can still change membership in filtered results; pagination is not a repeatable snapshot guarantee.

Discussion uses ascending per-plan `sequence`. `after` is an optional prior high-water cursor; each response's `next_cursor` is a high-water cursor even for an empty page. Under the plan lock, capture its committed message_sequence, authorize membership, and read messages above the prior cursor up to that boundary. When more than `limit` messages exist, the next cursor points to the last returned sequence; otherwise it points to the captured boundary, initially zero for an empty thread. Poll with that cursor to receive later messages. Membership changes and message insertion use the same plan lock. Cursor expiry requires refetching history; no data loss claim across expiry.

## Conditional updates and idempotency

Plan responses carry an integer `version`. Host mutations use the custom `If-Plan-Version` header containing that integer. This is a domain concurrency precondition rather than an HTTP representation validator: status changes with time, and private projections differ by actor, without necessarily changing the stored plan version. No ETag or HTTP If-Match semantics are defined.

Host PATCH and cancellation require `If-Plan-Version`; missing is 428, mismatched is 412. Other operations enforce current state under a lock and do not require it. `version` increments for edits/cancellation and request transitions; message insertion does not affect it. No HTTP If-Match is defined by this contract.

Plan/request/message creation require UUID `Idempotency-Key` for 24-hour replay protection. Same actor, operation, path, and normalized payload return the original successful status/body with `Idempotency-Replayed: true`; mismatched payload returns 409. Replayed plan creation does not promise a current plan snapshot: GET the resource afterward. Member-only response replay rechecks access. Session exchange/rotation must never be automatically retried with a consumed credential/challenge after an ambiguous response.

## Errors and status codes

Errors use `application/problem+json` with `type`, `title`, `status`, `code`, `detail`, and `request_id`; validation errors may add field paths. Do not expose stack traces, database constraint names, or Google tokens. An initial implementation must override FastAPI's default validation envelope to match this contract.

| Status | Meaning / representative codes |
| --- | --- |
| 400 | INVALID_CURSOR, INVALID_REQUEST |
| 401 | AUTH_REQUIRED, TOKEN_INVALID, SESSION_REVOKED, GOOGLE_TOKEN_INVALID, CHALLENGE_INVALID, REFRESH_INVALID |
| 403 | FORBIDDEN (visible resource, disallowed actor) |
| 404 | NOT_FOUND (including concealed private resources) |
| 409 | PLAN_FULL, PLAN_CLOSED, REQUEST_EXISTS, INVALID_TRANSITION, CAPACITY_BELOW_APPROVED, IDEMPOTENCY_CONFLICT, CATALOG_INACTIVE |
| 412 | PLAN_VERSION_MISMATCH |
| 413 | PAYLOAD_TOO_LARGE |
| 422 | VALIDATION_ERROR (including invalid zone conversion or past creation time) |
| 428 | PLAN_VERSION_REQUIRED |
| 429 | RATE_LIMITED, with Retry-After seconds |
| 503 | TEMPORARILY_UNAVAILABLE, with Retry-After when known |

Use 201 for successful creations and 200 for decisions, withdrawal, refresh/exchange, and updates; logout returns 204. Resource-specific errors apply only where the corresponding rule is relevant. Authentication and current authorization run before a replay response or private resource projection.

## Example behavior

A plan with capacity 2 and one approved guest has one available space even if five requests are pending. A second approval returns 200 and zero spaces; another approval returns 409 `PLAN_FULL`. A withdrawn approved guest subsequently fetching plan details receives the public projection and cannot read messages.

Example problem:

```json
{
  "type": "urn:day:problem:plan-full",
  "title": "Plan is full",
  "status": 409,
  "code": "PLAN_FULL",
  "detail": "No companion places remain. Refresh the plan before trying again.",
  "request_id": "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"
}
```
