-- F2-06: Synthetic check → alerting.alert integration
--
-- Extends alerting.alert to accept source_kind='synthetic_check' and
-- adds an alert_id column to monitoring.synthetic_check so the worker
-- can track the currently open alert for each check.

BEGIN;

-- ── 1. Extend source_kind CHECK on alerting.alert ─────────────────────────

DO $$
DECLARE r RECORD;
BEGIN
    FOR r IN
        SELECT conname FROM pg_constraint
         WHERE conrelid = 'alerting.alert'::regclass
           AND contype = 'c'
           AND pg_get_constraintdef(oid) LIKE '%source_kind%'
    LOOP
        EXECUTE format('ALTER TABLE alerting.alert DROP CONSTRAINT %I', r.conname);
    END LOOP;
END $$;

ALTER TABLE alerting.alert
    ADD CONSTRAINT alert_source_kind_check
    CHECK (source_kind IN (
        'monitoring_problem',
        'monitoring_health_projection',
        'alertmanager',
        'synthetic_check'
    ));

-- ── 2. Track the open alert per synthetic check ───────────────────────────
-- monitoring.synthetic_check is created by monitoring/024 which sorts after
-- alerting/ in rglob order; wrap in IF EXISTS so both orderings succeed.

DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM information_schema.tables
         WHERE table_schema = 'monitoring' AND table_name = 'synthetic_check'
    ) THEN
        ALTER TABLE monitoring.synthetic_check
            ADD COLUMN IF NOT EXISTS alert_id TEXT;
    END IF;
END $$;

COMMIT;
