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

-- ── 4. Track processing state on alertmanager_event ───────────────────────

ALTER TABLE g1.alertmanager_event
    ADD COLUMN IF NOT EXISTS processed_at TIMESTAMPTZ,
    ADD COLUMN IF NOT EXISTS alert_id     TEXT;

-- Fast path for the processor: unprocessed events only.
CREATE INDEX IF NOT EXISTS alertmanager_event_unprocessed_idx
    ON g1.alertmanager_event (tenant_id, received_at)
    WHERE processed_at IS NULL;

-- ── 5. Grant UPDATE to worker (INSERT already granted in 019) ─────────────

GRANT UPDATE ON g1.alertmanager_event TO jlmirror_worker;

COMMIT;
