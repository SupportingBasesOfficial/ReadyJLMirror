-- Fix: add alert_id column to monitoring.synthetic_check.
--
-- alerting/009_synthetic_check_alerts.sql adds this column conditionally
-- (only if the table already exists), but when migrations run in alphabetical
-- order (alerting/ before monitoring/), the table doesn't exist yet when
-- alerting/009 runs. monitoring/024 then creates the table without alert_id.
-- This migration closes that gap unconditionally.

BEGIN;

ALTER TABLE monitoring.synthetic_check
    ADD COLUMN IF NOT EXISTS alert_id TEXT;

COMMIT;
