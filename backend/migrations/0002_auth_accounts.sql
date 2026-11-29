-- Additive migration 0002: persistent accounts, authentication, recovery, and session management.
-- Preserves 0001 (B01 plans/requests) completely unchanged.
-- Approved decisions:
-- - Initial access requires verified mobile + 18+ self-declaration (not verified adulthood).
-- - Before meetup access, each account must establish Google link or acknowledged recovery codes.
-- - Private DOB is retained while the account exists solely to compute age; excluded from
--   public responses and logs; correction-request route provided; deleted on account deletion.

CREATE TABLE accounts (
    account_id              uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    phone_hash              text        NULL
                                        CHECK (phone_hash IS NULL OR char_length(phone_hash) BETWEEN 32 AND 256),
    phone_verified_at       timestamptz NULL,
    display_name            text        NOT NULL
                                        CHECK (char_length(display_name) BETWEEN 1 AND 100 AND btrim(display_name) = display_name),
    declared_dob            date        NOT NULL,
    declaration_accepted_at timestamptz NOT NULL,
    onboarding_complete     boolean     NOT NULL DEFAULT false,
    created_at              timestamptz NOT NULL DEFAULT clock_timestamp(),
    updated_at              timestamptz NOT NULL DEFAULT clock_timestamp(),
    CONSTRAINT chk_accounts_phone_consistency CHECK (
        (phone_hash IS NULL AND phone_verified_at IS NULL)
        OR (phone_hash IS NOT NULL AND phone_verified_at IS NOT NULL)
    )
);

-- At most one active account can hold a verified phone hash (no silent merging/reassignment).
CREATE UNIQUE INDEX uq_accounts_phone_hash
    ON accounts (phone_hash)
    WHERE phone_hash IS NOT NULL;

CREATE TABLE backup_methods (
    account_id      uuid        PRIMARY KEY REFERENCES accounts(account_id) ON DELETE CASCADE,
    method          varchar(20) NOT NULL CHECK (method IN ('google', 'recovery_codes')),
    established_at  timestamptz NOT NULL
);

CREATE TABLE google_links (
    account_id  uuid        PRIMARY KEY REFERENCES accounts(account_id) ON DELETE CASCADE,
    google_sub  text        NOT NULL UNIQUE CHECK (char_length(google_sub) BETWEEN 1 AND 256),
    linked_at   timestamptz NOT NULL,
    nonce_used  text        NOT NULL UNIQUE CHECK (char_length(nonce_used) BETWEEN 1 AND 128)
);

CREATE TABLE recovery_code_sets (
    set_id          uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    account_id      uuid        NOT NULL REFERENCES accounts(account_id) ON DELETE CASCADE,
    created_at      timestamptz NOT NULL DEFAULT clock_timestamp(),
    acknowledged    boolean     NOT NULL DEFAULT false,
    superseded_at   timestamptz NULL
);

-- At most one active acknowledged recovery set and one pending unacknowledged set per account.
CREATE UNIQUE INDEX uq_recovery_sets_one_active
    ON recovery_code_sets (account_id)
    WHERE acknowledged = true AND superseded_at IS NULL;

CREATE UNIQUE INDEX uq_recovery_sets_one_pending
    ON recovery_code_sets (account_id)
    WHERE acknowledged = false AND superseded_at IS NULL;

CREATE TABLE recovery_codes (
    code_id     uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    set_id      uuid        NOT NULL REFERENCES recovery_code_sets(set_id) ON DELETE CASCADE,
    code_hash   text        NOT NULL CHECK (char_length(code_hash) BETWEEN 64 AND 256),
    used_at     timestamptz NULL,
    created_at  timestamptz NOT NULL DEFAULT clock_timestamp()
);

CREATE TABLE otp_challenges (
    challenge_id    uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    account_id      uuid        NULL REFERENCES accounts(account_id) ON DELETE CASCADE,
    phone_hash      text        NOT NULL CHECK (char_length(phone_hash) BETWEEN 32 AND 256),
    purpose         varchar(20) NOT NULL CHECK (purpose IN ('phone_verify', 'new_device', 'phone_replace')),
    otp_hash        text        NOT NULL CHECK (char_length(otp_hash) BETWEEN 64 AND 256),
    expires_at      timestamptz NOT NULL,
    invalidated_at  timestamptz NULL,
    used_at         timestamptz NULL,
    attempt_count   smallint    NOT NULL DEFAULT 0 CHECK (attempt_count >= 0),
    nonce           text        NOT NULL CHECK (char_length(nonce) BETWEEN 1 AND 128),
    created_at      timestamptz NOT NULL DEFAULT clock_timestamp()
);

CREATE TABLE auth_nonces (
    nonce       text        PRIMARY KEY CHECK (char_length(nonce) BETWEEN 16 AND 128),
    account_id  uuid        NULL REFERENCES accounts(account_id) ON DELETE CASCADE,
    purpose     varchar(32) NOT NULL CHECK (purpose IN ('link_google', 'new_device_backup', 'recovery_start')),
    expires_at  timestamptz NOT NULL,
    used_at     timestamptz NULL,
    created_at  timestamptz NOT NULL DEFAULT clock_timestamp()
);

CREATE TABLE sessions (
    session_id              uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    account_id              uuid        NOT NULL REFERENCES accounts(account_id) ON DELETE CASCADE,
    session_secret_hash     text        NOT NULL CHECK (char_length(session_secret_hash) BETWEEN 64 AND 256),
    device_fingerprint_hash text        NULL,
    session_scope           varchar(32) NOT NULL
                                        CHECK (session_scope IN ('onboarding', 'new_device_pending_backup', 'recovery_restricted', 'full')),
    backup_verified         boolean     NOT NULL DEFAULT false,
    created_at              timestamptz NOT NULL DEFAULT clock_timestamp(),
    expires_at              timestamptz NOT NULL,
    revoked_at              timestamptz NULL,
    CONSTRAINT chk_sessions_revoked_after_created CHECK (
        revoked_at IS NULL OR revoked_at >= created_at
    ),
    CONSTRAINT chk_sessions_expires_after_created CHECK (expires_at > created_at)
);

CREATE TABLE otp_rate_limits (
    phone_hash      text        NOT NULL,
    window_start    timestamptz NOT NULL,
    dispatch_count  smallint    NOT NULL DEFAULT 0 CHECK (dispatch_count >= 0),
    attempt_count   smallint    NOT NULL DEFAULT 0 CHECK (attempt_count >= 0),
    PRIMARY KEY (phone_hash, window_start)
);

CREATE TABLE dob_correction_requests (
    request_id      uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
    account_id      uuid        NOT NULL REFERENCES accounts(account_id) ON DELETE CASCADE,
    requested_dob   date        NOT NULL,
    reason          text        NOT NULL CHECK (char_length(reason) BETWEEN 1 AND 2000),
    created_at      timestamptz NOT NULL DEFAULT clock_timestamp(),
    status          varchar(20) NOT NULL DEFAULT 'pending'
                                CHECK (status IN ('pending', 'approved', 'rejected'))
);

CREATE INDEX idx_sessions_account_active
    ON sessions (account_id, expires_at DESC)
    WHERE revoked_at IS NULL;

CREATE INDEX idx_otp_challenges_phone_purpose
    ON otp_challenges (phone_hash, purpose, created_at DESC)
    WHERE used_at IS NULL AND invalidated_at IS NULL;

CREATE INDEX idx_recovery_codes_set_unused
    ON recovery_codes (set_id)
    WHERE used_at IS NULL;
