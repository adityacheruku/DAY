-- Additive migration 0003: same-challenge multi-instance OTP, WhatsApp-first channels,
-- durable IP/device abuse limits, under-18 account restriction, and restricted DOB review audit.
-- Preserves 0001 and 0002 untouched for clean additive upgrades.

ALTER TABLE accounts
    ADD COLUMN age_restricted boolean NOT NULL DEFAULT false,
    ADD COLUMN age_restricted_at timestamptz NULL;

ALTER TABLE accounts
    ADD CONSTRAINT chk_accounts_age_restricted CHECK (
        (age_restricted = false AND age_restricted_at IS NULL)
        OR (age_restricted = true AND age_restricted_at IS NOT NULL)
    );

ALTER TABLE otp_challenges
    ADD COLUMN key_version integer NOT NULL DEFAULT 1 CHECK (key_version >= 1),
    ADD COLUMN channel varchar(20) NOT NULL DEFAULT 'whatsapp' CHECK (channel IN ('whatsapp', 'sms')),
    ADD COLUMN resend_count smallint NOT NULL DEFAULT 0 CHECK (resend_count >= 0),
    ADD COLUMN last_sent_at timestamptz NOT NULL DEFAULT clock_timestamp();

-- Invalidate any older unconsumed duplicate active challenges left by draft 0002 deployments
-- before enforcing at most one active challenge per (phone_hash, purpose, account_id).
WITH ranked_active AS (
    SELECT
        challenge_id,
        ROW_NUMBER() OVER (
            PARTITION BY phone_hash, purpose, account_id
            ORDER BY created_at DESC, challenge_id DESC
        ) AS rn
    FROM otp_challenges
    WHERE used_at IS NULL AND invalidated_at IS NULL
)
UPDATE otp_challenges oc
SET invalidated_at = clock_timestamp()
FROM ranked_active ra
WHERE oc.challenge_id = ra.challenge_id
  AND ra.rn > 1;

CREATE UNIQUE INDEX uq_otp_active_binding
    ON otp_challenges (phone_hash, purpose, account_id)
    NULLS NOT DISTINCT
    WHERE used_at IS NULL AND invalidated_at IS NULL;

CREATE TABLE otp_dispatches (
    dispatch_id     uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    challenge_id    uuid        NOT NULL REFERENCES otp_challenges(challenge_id) ON DELETE CASCADE,
    channel         varchar(20) NOT NULL CHECK (channel IN ('whatsapp', 'sms')),
    send_seq        smallint    NOT NULL CHECK (send_seq >= 1),
    status          varchar(20) NOT NULL CHECK (status IN ('pending', 'sent', 'failed', 'ambiguous')),
    provider_ref    text        NULL,
    error_code      text        NULL,
    created_at      timestamptz NOT NULL DEFAULT clock_timestamp(),
    updated_at      timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE (challenge_id, send_seq)
);

CREATE TABLE otp_abuse_limits (
    scope_kind      varchar(16) NOT NULL CHECK (scope_kind IN ('phone', 'device', 'ip')),
    scope_key_hash  text        NOT NULL CHECK (char_length(scope_key_hash) BETWEEN 32 AND 256),
    window_start    timestamptz NOT NULL,
    dispatch_count  integer     NOT NULL DEFAULT 0 CHECK (dispatch_count >= 0),
    attempt_count   integer     NOT NULL DEFAULT 0 CHECK (attempt_count >= 0),
    PRIMARY KEY (scope_kind, scope_key_hash, window_start)
);

CREATE TABLE reviewer_accounts (
    reviewer_id     uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    reviewer_label  text        NOT NULL CHECK (char_length(reviewer_label) BETWEEN 1 AND 100 AND btrim(reviewer_label) = reviewer_label),
    active          boolean     NOT NULL DEFAULT true,
    created_at      timestamptz NOT NULL DEFAULT clock_timestamp(),
    revoked_at      timestamptz NULL
);

CREATE TABLE reviewer_sessions (
    session_id      uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    reviewer_id     uuid        NOT NULL REFERENCES reviewer_accounts(reviewer_id) ON DELETE CASCADE,
    token_hash      text        NOT NULL UNIQUE CHECK (char_length(token_hash) BETWEEN 64 AND 256),
    created_at      timestamptz NOT NULL DEFAULT clock_timestamp(),
    expires_at      timestamptz NOT NULL,
    revoked_at      timestamptz NULL,
    CONSTRAINT chk_reviewer_sessions_expires CHECK (expires_at > created_at)
);

ALTER TABLE dob_correction_requests
    ADD COLUMN reviewed_by uuid NULL REFERENCES reviewer_accounts(reviewer_id) ON DELETE RESTRICT,
    ADD COLUMN reviewed_at timestamptz NULL,
    ADD COLUMN outcome_reason varchar(64) NULL,
    ADD COLUMN reviewer_note text NULL CHECK (reviewer_note IS NULL OR char_length(reviewer_note) <= 1000),
    ADD COLUMN previous_dob date NULL;

CREATE INDEX idx_dob_corrections_account_created
    ON dob_correction_requests (account_id, created_at DESC);

CREATE INDEX idx_dob_corrections_status_created
    ON dob_correction_requests (status, created_at ASC);

CREATE TABLE dob_review_audit_events (
    event_id        uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    request_id      uuid        NULL REFERENCES dob_correction_requests(request_id) ON DELETE CASCADE,
    reviewer_id     uuid        NOT NULL REFERENCES reviewer_accounts(reviewer_id) ON DELETE RESTRICT,
    action          varchar(32) NOT NULL CHECK (action IN ('queue_viewed', 'detail_viewed', 'approved', 'rejected')),
    occurred_at     timestamptz NOT NULL DEFAULT clock_timestamp()
);

CREATE INDEX idx_dob_review_audit_occurred
    ON dob_review_audit_events (occurred_at DESC);
