-- Invalidate unconsumed draft challenges during the transition to derived OTPs.
-- Users can request a fresh challenge after upgrading.
UPDATE otp_challenges SET invalidated_at = clock_timestamp()
WHERE used_at IS NULL AND invalidated_at IS NULL;

-- Keep requested DOB only while a correction needs review; erase historical copies.
ALTER TABLE dob_correction_requests ALTER COLUMN requested_dob DROP NOT NULL;
UPDATE dob_correction_requests SET requested_dob = NULL, previous_dob = NULL
WHERE status <> 'pending';
ALTER TABLE dob_correction_requests ADD CONSTRAINT chk_pending_dob_present
CHECK (status <> 'pending' OR requested_dob IS NOT NULL);
