-- Additive initial migration for accepted B01 meetup plans and join requests.
-- Identity and catalog foreign keys remain deferred until D-015 and D-020..D-022
-- schemas are reviewed and authorized. Do not add retention/deletion jobs or
-- independently maintained seat-count or membership tables here.

CREATE TABLE plans (
    id text PRIMARY KEY
        CHECK (char_length(id) BETWEEN 1 AND 128 AND btrim(id) = id),
    organizer_id text NOT NULL
        CHECK (char_length(organizer_id) BETWEEN 1 AND 128 AND btrim(organizer_id) = organizer_id),
    movie_id text NOT NULL
        CHECK (char_length(movie_id) BETWEEN 1 AND 128 AND btrim(movie_id) = movie_id),
    theatre_id text NOT NULL
        CHECK (char_length(theatre_id) BETWEEN 1 AND 128 AND btrim(theatre_id) = theatre_id),
    theatre_timezone text NOT NULL
        CHECK (char_length(theatre_timezone) BETWEEN 1 AND 64 AND btrim(theatre_timezone) = theatre_timezone),
    starts_at timestamptz NOT NULL,
    capacity smallint NOT NULL
        CHECK (capacity BETWEEN 1 AND 10),
    status varchar(16) NOT NULL
        CHECK (status IN ('active', 'cancelled')),
    cancelled_at timestamptz NULL,
    version bigint NOT NULL DEFAULT 1
        CHECK (version >= 1),
    created_at timestamptz NOT NULL,
    updated_at timestamptz NOT NULL,
    CONSTRAINT chk_plans_cancelled_at_consistency CHECK (
        (status = 'active' AND cancelled_at IS NULL)
        OR (status = 'cancelled' AND cancelled_at IS NOT NULL)
    ),
    CONSTRAINT chk_plans_updated_after_created CHECK (updated_at >= created_at),
    CONSTRAINT chk_plans_cancelled_after_created CHECK (
        cancelled_at IS NULL OR cancelled_at >= created_at
    )
);

CREATE TABLE join_requests (
    id text PRIMARY KEY
        CHECK (char_length(id) BETWEEN 1 AND 128 AND btrim(id) = id),
    plan_id text NOT NULL REFERENCES plans (id) ON DELETE RESTRICT,
    requester_id text NOT NULL
        CHECK (char_length(requester_id) BETWEEN 1 AND 128 AND btrim(requester_id) = requester_id),
    status varchar(16) NOT NULL
        CHECK (status IN ('pending', 'approved', 'declined', 'withdrawn')),
    decided_at timestamptz NULL,
    withdrawn_at timestamptz NULL,
    created_at timestamptz NOT NULL,
    updated_at timestamptz NOT NULL,
    CONSTRAINT uq_join_requests_plan_requester UNIQUE (plan_id, requester_id),
    CONSTRAINT chk_join_requests_status_timestamps CHECK (
        (status = 'pending' AND decided_at IS NULL AND withdrawn_at IS NULL)
        OR (status IN ('approved', 'declined') AND decided_at IS NOT NULL AND withdrawn_at IS NULL)
        OR (status = 'withdrawn' AND withdrawn_at IS NOT NULL)
    ),
    CONSTRAINT chk_join_requests_updated_after_created CHECK (updated_at >= created_at),
    CONSTRAINT chk_join_requests_decided_after_created CHECK (
        decided_at IS NULL OR decided_at >= created_at
    ),
    CONSTRAINT chk_join_requests_withdrawn_after_created CHECK (
        withdrawn_at IS NULL OR withdrawn_at >= created_at
    )
);

CREATE INDEX idx_plans_organizer_starts_at
    ON plans (organizer_id, starts_at DESC, id DESC);

CREATE INDEX idx_plans_active_starts_at
    ON plans (starts_at, id)
    WHERE status = 'active';

CREATE INDEX idx_join_requests_plan_status_created
    ON join_requests (plan_id, status, created_at, id);

CREATE INDEX idx_join_requests_requester_created
    ON join_requests (requester_id, created_at DESC, id DESC);
