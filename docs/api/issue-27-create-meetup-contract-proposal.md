# Proposal: create-meetup API contract (issue #27)

**Status: APPROVED by the user on 12 Dec 2026. Implemented in PRs 1 to 3; corrected after review the same day.**
The frozen `docs/api/openapi.yaml` and `docs/api/b01-connected-slice-openapi.yaml` are not touched. If approved, the slice OpenAPI gets one new path in the implementation PR, with a contract test.

Builds on: B01 rules (B01-1, B01-5, B01-6), ADR 0003 (lock order), ADR 0005 (time), ADR 0006 (retries), tables `catalog_movies` and `catalog_theatres` (migration 0008), the existing eligibility gate (`require_eligible_actor`).

## 1. The route

```
POST /slice/v1/organizer/meetups        (Bearer session, full scope)
```

Same prefix style as the other organizer routes. Success returns the existing `MeetupSummaryPayload`, so Android needs no new model.

### Request body (strict, unknown fields rejected)

| Field | Type | Rule |
| --- | --- | --- |
| `plan_id` | string, UUID | Chosen by the app. Also the retry key (see decision D1). |
| `movie_id` | string | An active row in `catalog_movies`. |
| `theatre_id` | string | An active row in `catalog_theatres`. |
| `starts_at` | string, RFC 3339 with explicit offset (`Z` or `+05:30`) | The offset must be the theatre's own offset at that moment (India: `+05:30`; `Z` is refused there). Stored as UTC. |
| `capacity` | integer, 1 to 10 | Guests, not counting the organizer (B01-1). Booleans and floats rejected. |
| `confirm_similar` | boolean, optional, default false | Set true only after the app showed the "you already have a similar meetup" warning (D6). |

The app never sends the organizer, timezone, status, version or title. The server sets them:

- organizer = the signed-in account
- `theatre_timezone` = from the catalog (decision D3)
- status `active`, version 1

### Example

```json
POST /slice/v1/organizer/meetups
{
  "plan_id": "6f1c2a52-2c8e-4b7a-9d57-0b1d3f6a9e10",
  "movie_id": "movie-123",
  "theatre_id": "theatre-45",
  "starts_at": "2026-12-20T19:30:00+05:30",
  "capacity": 4
}
```

### Responses

| Code | When | Body |
| --- | --- | --- |
| 201 | New meetup created | `MeetupSummaryPayload`, read after saving (normally version 1, `approved_count` 0, `my_request` null) |
| 200 | Same `plan_id`, same organizer, movie, theatre and `starts_at` (a retry) | Same payload, read fresh |
| 401 | No or bad session | `authentication_required` |
| 403 | Account not eligible | Existing gate codes unchanged: `profile_incomplete`, `mobile_verification_required`, `age_restricted`, `verification_uncertain`, `backup_required`, and so on |
| 409 | `plan_id` already used with a different movie, theatre or `starts_at`, or by another account | `plan_id_conflict` (same answer for both, so nobody can probe other people's ids) |
| 409 | Organizer already has 5 active meetups (D5) | `organizer_limit_reached` |
| 409 | Organizer has a similar meetup (same movie and theatre, start within 3 hours) and `confirm_similar` is not true (D6) | `similar_meetup_exists`, with the existing `plan_id` so the app can show it |
| 422 | Bad input | `invalid_capacity`, `invalid_starts_at` (includes impossible dates), `unknown_catalog_entry`, `starts_at_offset_mismatch`, `starts_too_soon`, `starts_too_far` |
| 503 | Database unavailable or commit result uncertain | `service_unavailable`. The app retries with the **same** `plan_id`, so a lost reply cannot create two meetups. |

Also possible: 422 `validation_error` (wrong shape, unknown field, bad id), 403 `inaccessible` (account
restricted or deleted during the request) and 503 `authentication_unavailable`.

Errors use the existing `ErrorEnvelope`; `similar_meetup_exists` adds one field, `plan_id`, which is always
the caller's own meetup. `plan_id_conflict` does reveal that an id is taken; ids are random UUIDs and
eligible accounts can already list meetups.

The duplicate warning is a client promise, not a server check: the app sends `confirm_similar=true` only
after showing the warning.

### Catalog list (PR 3)

```
GET /slice/v1/catalog        (Bearer session, same eligibility gate)
200 {"movies":   [{"movie_id", "title"}],
     "theatres": [{"theatre_id", "name", "timezone"}]}
```

Active rows only, sorted by name. The create screen needs the ids, and the theatre timezone to send the right offset.

## 2. Behavior rules

1. **Eligibility** is the same gate as joining: signed in, full session, verified state `eligible`. While phone verification is off (pilot), that means Google sign-in plus name and age done. Browse-only accounts get 403 `profile_incomplete`. No new "organizer role" is added for the pilot (decision D4).
2. **Time.** The instant must be at least the minimum lead (D2) after database `clock_timestamp()` and no later than the maximum horizon (D2). The check uses the database clock, read after the account lock, same as the join path.
3. **Catalog.** `movie_id` and `theatre_id` must each be an active catalog row. The app cannot invent a movie or a venue. The pairing makes no claim that the theatre shows the film.
4. **Fixed after posting** (B01-5). Movie, theatre and start time cannot be changed. To change them, cancel and create again. Capacity edit and cancel stay as they are today.
5. **No ticket or showtime promise.** Response and copy say the organizer entered the time. Nothing here says the showing is real or booked.
6. **Retry safety.** See D1. Android requirement (#28): save `plan_id` and the request body on the device **before** sending, and keep them until a definite answer: 201, 200, 409 `plan_id_conflict` or `organizer_limit_reached`, or 422. Keep them on 401, 403, 503 and timeouts (the meetup may already be saved): sign in again as the same account and resend. On `similar_meetup_exists`, resend the same `plan_id` with `confirm_similar`. After a lost reply or app restart, resend exactly that saved request. If the organizer wants a different capacity, resend first, then use the capacity route.
7. **Private data.** The response shows organizer name and age only, same as today.

## 3. Database and lock order

Order follows PR22-R4 and ADR 0003: **accounts, then plans**. No join request is involved.

```
1. BEGIN (READ COMMITTED)
2. lock the organizer's account row   FOR UPDATE
     (one create at a time per organizer; also blocks a concurrent account delete)
3. look up plan_id
     found, same organizer, movie, theatre, starts_at -> replay (200), stop here
     found, anything else                             -> 409 plan_id_conflict
4. read the database clock            (after the lock)
5. find the catalog row, check the offset against its timezone, then the time window
6. count the organizer's active meetups (limit 5), then check for a similar one
7. INSERT INTO plans ... ON CONFLICT (id) DO NOTHING
     if no row was inserted (someone else took the id first): apply step 3 again
8. COMMIT   (an unknown commit result is reported as uncertain, never as success)
```

Why this order:

- **`FOR UPDATE`, not `FOR SHARE`:** a shared lock lets two creates by the same organizer run together. Both would count 4 and both would insert, giving 6.
- **Replay first:** a retry must not fail on "limit reached", "similar meetup" (it would match itself) or "starts too soon" for a meetup that is already saved.
- **Capacity is not compared on retry:** it can be edited after posting, so a retry returns the current meetup (D7). Reusing a `plan_id` with a different `capacity` gets 200 with the **saved** capacity. Nothing changes; capacity changes only through the existing capacity route.

Nothing in this order changes the B01 join/approve/cancel lock order.

Migration impact (D3): additive migration 0008 creates `catalog_movies` and `catalog_theatres` (each theatre has an IANA `timezone`, default `Asia/Kolkata`) and copies any rows from `catalog_meetups`, which is left in place. It does not touch `plans`, `join_requests` or accounts.

## 4. Decisions

Record of the user's decisions (12 Dec 2026, summarised):

| # | Decision | Note |
| --- | --- | --- |
| D1 | Left to best practice | Choice of A is Claude's |
| D2 | At least 30 minutes ahead | 60-day maximum and the settings are Claude's defaults |
| D3 | Dynamic per theatre | |
| D4 | Any eligible account | |
| D5 | Limit of 5 at a time | |
| D6 | Allow, but make the organizer aware and avoid redundancy | Warn-then-confirm and the 3-hour window are Claude's design |
| D7 | Retry shows the meetup as it is now | |

Items marked as Claude's were confirmed when the user approved this contract.
Chat is not part of this issue. B01-7 defers group chat. See section 6.

| # | Question | Options | Recommendation |
| --- | --- | --- | --- |
| D1 | How do retries stay safe? | **A.** App sends a UUID `plan_id`. The plans primary key is the retry guard. No new table. **B.** ADR 0006 as written: `Idempotency-Key` header plus a new `idempotency_records` table (24-hour window, cleanup job). | **A.** Same safety, much less code, no table to clean up. It differs from ADR 0006, so I need your OK to treat A as the accepted exception. |
| D2 | Allowed start window | Minimum lead and maximum horizon, 30 minutes and 60 days (server settings) | Decided: 30 minutes minimum, 60 days maximum. Both are server settings, so they can change without a code change. |
| D3 | Where does the theatre timezone come from? | **A.** One server constant `Asia/Kolkata` for the pilot (India has no daylight saving, so the ADR 0005 gap/fold problem cannot occur). **B.** A `theatre_timezone` column on the catalog, ready for other countries. | Decided: B, dynamic per theatre (column on the catalog, default Asia/Kolkata). |
| D4 | Who may create? | Any eligible account, or a separate organizer approval | Any eligible account. A separate organizer role would be new product policy and needs your approval. #29 (`is_organizer` field) then just means "owns this plan". |
| D5 | Limit on open meetups per organizer | None, or a cap (for example 5 upcoming active) | Decided: 5 active at a time. |
| D6 | Duplicate meetups (same movie, theatre and time by the same organizer) | Allow or reject | Decided: allow, but warn first (409 `similar_meetup_exists`, then the app resends with `confirm_similar`). |
| D7 | What does a retry return? | The current meetup, or the stored first reply | Current meetup (no stored replies). |

## 5. Tests to write first (red before green)

Order is the PR order. Each PR stays small (under about 400 lines).

**PR 1: pure rules + service (no HTTP, no database)**
- capacity 0, 11, True, 2.5, "3" rejected; 1 and 10 accepted
- `starts_at`: impossible dates such as 31 February rejected; no offset rejected; offset not matching the theatre timezone rejected (`Z` for an India theatre); offset converted to UTC; exactly at minimum lead rejected or accepted per D2 boundary; exactly at horizon
- unknown catalog pair rejected; known pair accepted
- retry still succeeds when the organizer is at the limit, or the start is now under 30 minutes away
- retry with the same movie, theatre and time returns replay (also after a capacity edit); changed time returns conflict; other account's `plan_id` returns the same conflict
- organizer cap boundary: with 4 active the 5th is created; with 5 active the next is refused; cancelled or past meetups do not count

**PR 2: PostgreSQL adapter (real database)**

Required to merge: the limit and duplicate-warning tests must run concurrently on real PostgreSQL. Unit tests do not count for them.
- created row read back from a fresh connection: organizer, UTC time, capacity, version 1, `created_at` equals `updated_at`
- two parallel creates with the same `plan_id`: exactly one row, both callers get a valid answer
- two parallel creates by one organizer with 4 active: exactly one succeeds (fails with a shared lock)
- two parallel similar creates without `confirm_similar`: exactly one succeeds
- create racing account deletion: serial outcome either way, no orphan plan
- injected failure before commit: no row
- unknown commit result is reported as uncertain
- plan read back works through the existing list, detail and join paths

**PR 3: HTTP routes + OpenAPI**
- catalog list: active rows only, eligibility gate, contract match
- every status in the table above, strict body, unknown field 422, missing or wrong auth 401
- each eligibility code from the existing gate returns 403 and creates nothing
- contract test: new path matches the FastAPI schema; frozen openapi byte hash unchanged
- end-to-end: create, then list, then another account sends interest, then organizer approves

## Before pilot use

A catalog row does not prove the source is suitable. The route can be built and tested with test rows, but organizers must not use it until the catalog owner is named and has checked the real rows (#30).

## 6. Not in this issue

Group chat that opens when the organizer approves someone (requested by the user; it needs its own decision because B01-7 and D-013 deferred chat and its privacy rules; I suggest a new issue after the create flow works). Editing movie, theatre or time after posting. Ticket booking. Notifications. Catalog management screens (catalog rows are still added by an operator with SQL). Android create screen (#28 after the backend is done). A separate organizer approval flow. Any change to B01 join, approve, withdraw, resize or cancel behavior.

## 7. Approval

D1 to D7 are decided and the contract was approved on 12 Dec 2026.
