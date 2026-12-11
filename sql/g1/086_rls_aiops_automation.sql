-- RLS para aiops.anomaly_config, aiops.anomaly_false_positive e g1.automation_script_version.
-- Todas têm tenant_id mas estavam sem ENABLE/FORCE RLS.

BEGIN;

ALTER TABLE aiops.anomaly_config      ENABLE ROW LEVEL SECURITY;
ALTER TABLE aiops.anomaly_config      FORCE  ROW LEVEL SECURITY;
ALTER TABLE aiops.anomaly_false_positive ENABLE ROW LEVEL SECURITY;
ALTER TABLE aiops.anomaly_false_positive FORCE  ROW LEVEL SECURITY;

DROP POLICY IF EXISTS anomaly_config_tenant         ON aiops.anomaly_config;
DROP POLICY IF EXISTS anomaly_false_positive_tenant ON aiops.anomaly_false_positive;
CREATE POLICY anomaly_config_tenant ON aiops.anomaly_config
    USING (tenant_id = current_setting('jlmirror.tenant_id', true));

CREATE POLICY anomaly_false_positive_tenant ON aiops.anomaly_false_positive
    USING (tenant_id = current_setting('jlmirror.tenant_id', true));

ALTER TABLE g1.automation_script_version ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.automation_script_version FORCE  ROW LEVEL SECURITY;

DROP POLICY IF EXISTS automation_script_version_tenant ON g1.automation_script_version;
CREATE POLICY automation_script_version_tenant ON g1.automation_script_version
    USING (tenant_id = current_setting('jlmirror.tenant_id', true));

COMMIT;
