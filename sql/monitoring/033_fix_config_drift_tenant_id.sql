-- 033: corrigir tipo tenant_id em config_baseline e config_drift_event.
-- g1.tenants.tenant_id é TEXT; as demais tabelas monitoring também usam TEXT.
-- As duas tabelas em 025_config_drift.sql foram criadas com UUID por engano.
-- Idempotente — ALTER TYPE TEXT é no-op se a coluna já for TEXT.
-- Precisa dropar a RLS policy antes de alterar tipo, recriar depois.

-- config_baseline
DROP POLICY IF EXISTS config_baseline_tenant_policy ON monitoring.config_baseline;

ALTER TABLE monitoring.config_baseline
    ALTER COLUMN tenant_id TYPE TEXT;

CREATE POLICY config_baseline_tenant_policy
    ON monitoring.config_baseline
    USING  (monitoring.tenant_matches(tenant_id))
    WITH CHECK (monitoring.tenant_matches(tenant_id));

-- config_drift_event
DROP POLICY IF EXISTS config_drift_event_tenant_policy ON monitoring.config_drift_event;

ALTER TABLE monitoring.config_drift_event
    ALTER COLUMN tenant_id TYPE TEXT;

CREATE POLICY config_drift_event_tenant_policy
    ON monitoring.config_drift_event
    USING  (monitoring.tenant_matches(tenant_id))
    WITH CHECK (monitoring.tenant_matches(tenant_id));
