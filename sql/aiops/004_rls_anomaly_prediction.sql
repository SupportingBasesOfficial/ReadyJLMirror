-- Migration 004: Enable and force RLS on aiops tables missing tenant isolation.
--
-- Tables covered:
--   aiops.anomaly_config          (tenant_id TEXT)
--   aiops.anomaly_false_positive  (tenant_id TEXT)
--   aiops.prediction_outcome      (tenant_id TEXT)
--
-- aiops.analysis_run and aiops.finding already have ENABLE+FORCE RLS
-- (003_analysis_run_rls.sql and 001_g12_aiops_core.sql respectively).
--
-- jlmirror_worker: BYPASSRLS — no policy change needed.
-- jlmirror_app:    sees only rows where tenant_id matches session GUC.

BEGIN;

ALTER TABLE aiops.anomaly_config ENABLE ROW LEVEL SECURITY;
ALTER TABLE aiops.anomaly_config FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS anomaly_config_tenant ON aiops.anomaly_config;
CREATE POLICY anomaly_config_tenant ON aiops.anomaly_config
    USING  (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''))
    WITH CHECK (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''));

ALTER TABLE aiops.anomaly_false_positive ENABLE ROW LEVEL SECURITY;
ALTER TABLE aiops.anomaly_false_positive FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS anomaly_false_positive_tenant ON aiops.anomaly_false_positive;
CREATE POLICY anomaly_false_positive_tenant ON aiops.anomaly_false_positive
    USING  (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''))
    WITH CHECK (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''));

ALTER TABLE aiops.prediction_outcome ENABLE ROW LEVEL SECURITY;
ALTER TABLE aiops.prediction_outcome FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS prediction_outcome_tenant ON aiops.prediction_outcome;
CREATE POLICY prediction_outcome_tenant ON aiops.prediction_outcome
    USING  (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''))
    WITH CHECK (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''));

COMMIT;
