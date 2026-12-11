-- Additive migration 0007 (issue #61, D-046): Google-first pilot sign-in with deferred profile.
-- A Google-only account is created with no profile. The three profile fields are set together
-- (name, private date of birth, 18+ declaration time) or all stay null.
ALTER TABLE accounts ALTER COLUMN display_name DROP NOT NULL;
ALTER TABLE accounts ALTER COLUMN declared_dob DROP NOT NULL;
ALTER TABLE accounts ALTER COLUMN declaration_accepted_at DROP NOT NULL;
ALTER TABLE accounts ADD CONSTRAINT chk_accounts_profile_all_or_none CHECK (
    (display_name IS NULL AND declared_dob IS NULL AND declaration_accepted_at IS NULL)
    OR (display_name IS NOT NULL AND declared_dob IS NOT NULL AND declaration_accepted_at IS NOT NULL)
);

-- Anonymous pre-login nonce for Google sign-in (account_id is already nullable).
ALTER TABLE auth_nonces DROP CONSTRAINT auth_nonces_purpose_check;
ALTER TABLE auth_nonces ADD CONSTRAINT auth_nonces_purpose_check
    CHECK (purpose IN ('link_google', 'new_device_backup', 'recovery_start', 'google_signin'));

-- Own per-IP budget for Google sign-in nonces so it never spends recovery or OTP budgets.
ALTER TABLE otp_abuse_limits DROP CONSTRAINT otp_abuse_limits_scope_kind_check;
ALTER TABLE otp_abuse_limits ADD CONSTRAINT otp_abuse_limits_scope_kind_check
    CHECK (scope_kind IN ('phone', 'device', 'ip', 'nonce_ip', 'nonce_acct', 'nonce_signin'));
DROP INDEX idx_otp_abuse_limits_nonce_window;
CREATE INDEX idx_otp_abuse_limits_nonce_window
    ON otp_abuse_limits (window_start)
    WHERE scope_kind IN ('nonce_ip', 'nonce_acct', 'nonce_signin');
