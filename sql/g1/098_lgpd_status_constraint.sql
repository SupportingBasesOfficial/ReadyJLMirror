-- Defensive hardening for g1.lgpd_deletion_requests.
-- The table is created by either 026_prod_gap_grants.sql or 030_lgpd.sql
-- depending on migration history. Both include the CHECK constraint, but
-- this migration makes the invariant explicit and idempotent so any
-- environment that received them out-of-order is guaranteed compliant.

BEGIN;

-- Add CHECK constraint only if it does not already exist.
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
         WHERE conrelid = 'g1.lgpd_deletion_requests'::regclass
           AND contype  = 'c'
           AND conname  = 'lgpd_deletion_requests_status_check'
    ) THEN
        ALTER TABLE g1.lgpd_deletion_requests
            ADD CONSTRAINT lgpd_deletion_requests_status_check
            CHECK (status IN ('pending', 'processing', 'completed', 'rejected'));
    END IF;
END
$$;

-- Partial index: speed up worker polls for pending requests.
CREATE INDEX IF NOT EXISTS lgpd_deletion_requests_pending_idx
    ON g1.lgpd_deletion_requests (requested_at)
    WHERE status = 'pending';

-- Covering index: list by principal without heap fetch.
CREATE INDEX IF NOT EXISTS lgpd_deletion_requests_principal_idx
    ON g1.lgpd_deletion_requests (principal_id, requested_at DESC);

COMMIT;
