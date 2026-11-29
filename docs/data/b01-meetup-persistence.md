# B01 Meetup Persistence and Transaction Architecture

This document defines the implemented PostgreSQL 17 schema, explicit migration behavior, locking order, and application-service boundaries for accepted B01 meetup operations (`AP-014`, `D-007`–`D-014`, `D-024`).

> Scope note: [database-design.md](database-design.md) remains a historical Phase 1 proposal containing unapproved identity, coordination, and retention schemas. Only the two aggregate tables below are implemented in this increment. Identity (`D-020`–`D-022`), catalog (`D-015`), private DOB storage & retention durations (`D-019`, awaiting coordinator answer), phone-only recovery policy, coordination/messages (`D-013`), and frozen historical [openapi.yaml](../api/openapi.yaml) remain outside this batch. See the [Data role](../agents/data.md), [Backend role](../agents/backend.md), [Android role](../agents/android.md), and [architecture dependency diagrams](../architecture/diagrams.md) for enforced layer boundaries.

## Implemented Tables and Constraints

Migration [0001_b01_plans_and_requests.sql](../../backend/migrations/0001_b01_plans_and_requests.sql) is purely additive and creates:

1. **`plans`**
   - Columns: `id`, `organizer_id`, `movie_id`, `theatre_id`, `theatre_timezone`, `starts_at`, `capacity` (`1..10`), `status` (`'active' | 'cancelled'`), `cancelled_at`, `version` (`>= 1`, starts at `1`), `created_at`, `updated_at`.
   - Constraints: non-empty trimmed IDs (`1..128` chars), `capacity BETWEEN 1 AND 10`, `status IN ('active', 'cancelled')`, `cancelled_at` non-null iff `status = 'cancelled'`, `version >= 1`, and monotonic timestamp guards (`updated_at >= created_at`, `cancelled_at >= created_at`).
   - Indexes: `(organizer_id, starts_at DESC, id DESC)` and partial `(starts_at, id) WHERE status = 'active'`.
   - Occupancy and lifecycle status (`upcoming`, `past`, `cancelled`) are **derived**, never stored in a cached seat counter or membership table.

2. **`join_requests`**
   - Columns: `id`, `plan_id` (`REFERENCES plans (id) ON DELETE RESTRICT`), `requester_id`, `status` (`'pending' | 'approved' | 'declined' | 'withdrawn'`), `decided_at`, `withdrawn_at`, `created_at`, `updated_at`.
   - Lifetime uniqueness: `CONSTRAINT uq_join_requests_plan_requester UNIQUE (plan_id, requester_id)` enforces one lifetime request per `(plan_id, requester_id)` across all statuses, preserving declined and withdrawn history.
   - Timestamp coherence: pending has null `decided_at`/`withdrawn_at`; approved/declined have non-null `decided_at` and null `withdrawn_at`; withdrawn has non-null `withdrawn_at` and preserves any prior `decided_at`.
   - Indexes: `(plan_id, status, created_at, id)` for occupancy count and organizer review, plus `(requester_id, created_at DESC, id DESC)`.
   - No deletion jobs, triggers, or cascade deletes exist.

## Deferred Foreign Keys and Fixture Support

Because user identity (`D-020`–`D-022`) and movie/theatre catalog tables (`D-015`) remain unapproved/deferred, `organizer_id`, `requester_id`, `movie_id`, and `theatre_id` are stored as opaque synthetic text identifiers without foreign keys to placeholder `users`/`movies`/`theatres` tables. Future migrations adding approved identity and catalog tables must reconcile and attach those foreign keys explicitly.

`provision_fixture_plan` in `day_backend.adapters.postgres.repository` is development/test support only and is not an approved public plan-posting workflow. `actor_id` inputs to `MeetupParticipationService` are trusted internal inputs from a future approved access boundary; they do not authenticate callers or verify age/phone/eligibility status.

## Explicit Migrations

`day_backend.adapters.postgres.migrations.apply_migrations` executes explicitly only (never on application import or FastAPI startup):

- Acquires a transaction-scoped advisory lock (`pg_advisory_xact_lock`).
- Ensures `schema_migrations (version PRIMARY KEY, checksum_sha256, applied_at)` exists.
- Computes normalized LF UTF-8 SHA-256 checksums for sorted `[0-9]{4}_*.sql` files.
- Skips already-applied migrations with matching checksums (safe reapplication) and raises `MigrationChecksumMismatchError` (rolling back cleanly) if an applied migration's checksum changed.

## Locking, Isolation, and Error Handling

`PostgresMeetupUnitOfWork` executes every mutation in one bounded transaction (`SET TRANSACTION ISOLATION LEVEL READ COMMITTED`, bounded `lock_timeout` and `statement_timeout`):

1. Lock the `plans` row (`SELECT ... FROM plans WHERE id = %s FOR UPDATE`) first.
2. Lock any target `join_requests` row (`FOR UPDATE`) only after the plan lock.
3. Count approved requests in a separate `SELECT COUNT(*)::integer FROM join_requests WHERE plan_id = %s AND status = 'approved'` statement after acquiring the plan lock so `READ COMMITTED` sees concurrent commits that completed while waiting.
4. Read database wall-clock time via `SELECT clock_timestamp()` after all required locks and normalize to UTC before calling the pure domain evaluators (`day_backend.domain.*`).
5. Apply row writes and increment `plans.version` (`+1`) with `updated_at = evaluated_at` atomically only when the domain outcome is `APPLIED`; `REJECTED` and `UNCHANGED` outcomes perform zero writes and preserve version and timestamps.

Read queries (`get_requester_request_status`, `list_organizer_requests`, `list_meetups_for_actor`, `get_meetup_detail_for_actor`) run in `REPEATABLE READ READ ONLY` transactions with bounded `statement_timeout`, enforcing actor authorization and narrow projection boundaries (discovery pairs plan capacity/derived status only with the caller's own request status, never peer rosters).

SQLSTATE contention (`55P03` lock timeout, `57014` timeout, `40P01` deadlock, `40001` serialization failure) and `23505` unique constraint violations map to sanitized application outcomes without exposing SQL text, constraint details, DSNs, or private state. When a transaction `COMMIT` fails after mutations occurred, unacknowledged, connection-class (`sqlstate IS NULL` or `08xxx`), or server-shutdown (`57P01`/`57P02`) failures return `MutationOutcome.UNKNOWN` (`MutationReason.COMMIT_UNCERTAIN`) without blind retries; server-confirmed SQLSTATE rejections during `COMMIT` (such as deferred `40001` or `23505` failures) map deterministically to their confirmed-rollback outcomes (`CONTENTION` or `REJECTED`).
