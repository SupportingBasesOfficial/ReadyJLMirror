-- F2-03: Alertmanager → alerting.alert processor
--
-- Extends alerting.alert to accept source_kind='alertmanager' so that
-- alertmanager_event rows can be promoted to first-class alerts visible
-- in the alerts dashboard.  Alertmanager alerts bypass the policy
-- evaluation pipeline (no alert_policy_version row exists); the FK to
-- alert_policy_version is dropped.  The alertmanager source_id is used
-- as the synthetic policy_id and 1 as the synthetic policy_version so
-- the NOT NULL constraints and unique-active-occurrence index remain
-- intact.

BEGIN;

-- ── 1. Extend source_kind on alerting.alert ────────────────────────────────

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
        'alertmanager'
    ));

-- ── 2. Drop FK to alert_policy_version ────────────────────────────────────
-- Alertmanager alerts have no matching alert_policy_version row; the FK
-- must be removed.  Policy integrity for the other source kinds is still
-- enforced at the application layer (alerting_eval.py).

DO $$
DECLARE r RECORD;
BEGIN
    FOR r IN
        SELECT conname FROM pg_constraint
         WHERE conrelid = 'alerting.alert'::regclass
           AND contype = 'f'
           AND pg_get_constraintdef(oid) LIKE '%alert_policy_version%'
    LOOP
        EXECUTE format('ALTER TABLE alerting.alert DROP CONSTRAINT %I', r.conname);
    END LOOP;
END $$;

-- ── 3. Add alertmanager linkage columns to alerting.alert ─────────────────

ALTER TABLE alerting.alert
    ADD COLUMN IF NOT EXISTS alertmanager_source_id  TEXT,
    ADD COLUMN IF NOT EXISTS alertmanager_fingerprint TEXT;

-- ── 4-5. Extend g1.alertmanager_event (only when the table exists) ─────────
-- The migrate script applies sql/ in global lexicographic order, so
-- alerting/008 runs before g1/019_g34_alertmanager.sql creates the table.
-- Wrapping in DO $$ avoids a hard failure in environments without TimescaleDB
-- where the g1 migrations have not yet run. The columns/index/grant are
-- applied by g1 migrations once the table exists.

DO $$
BEGIN
    IF EXISTS (
        SELECT 1 FROM information_schema.tables
        WHERE table_schema = 'g1' AND table_name = 'alertmanager_event'
    ) THEN
        -- 4. Track processing state on alertmanager_event
        ALTER TABLE g1.alertmanager_event
            ADD COLUMN IF NOT EXISTS processed_at TIMESTAMPTZ,
            ADD COLUMN IF NOT EXISTS alert_id     TEXT;

        -- Fast path for the processor: unprocessed events only.
        IF NOT EXISTS (
            SELECT 1 FROM pg_indexes
            WHERE schemaname = 'g1'
              AND tablename  = 'alertmanager_event'
              AND indexname  = 'alertmanager_event_unprocessed_idx'
        ) THEN
            CREATE INDEX alertmanager_event_unprocessed_idx
                ON g1.alertmanager_event (tenant_id, received_at)
                WHERE processed_at IS NULL;
        END IF;

        -- 5. Grant UPDATE to worker (INSERT already granted in 019)
        GRANT UPDATE ON g1.alertmanager_event TO jlmirror_worker;
    END IF;
END
$$;

COMMIT;
