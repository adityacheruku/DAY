-- Additive migration 0005 (issue #25): nonce issuance budgets and bounded cleanup.
-- Budgets reuse otp_abuse_limits with two new scope kinds so they never spend OTP budgets.
ALTER TABLE otp_abuse_limits DROP CONSTRAINT otp_abuse_limits_scope_kind_check;
ALTER TABLE otp_abuse_limits ADD CONSTRAINT otp_abuse_limits_scope_kind_check
    CHECK (scope_kind IN ('phone', 'device', 'ip', 'nonce_ip', 'nonce_acct'));

-- Supports the bounded purge of expired nonces and of old nonce counters.
CREATE INDEX idx_auth_nonces_expires_at ON auth_nonces (expires_at);
CREATE INDEX idx_otp_abuse_limits_nonce_window
    ON otp_abuse_limits (window_start)
    WHERE scope_kind IN ('nonce_ip', 'nonce_acct');
