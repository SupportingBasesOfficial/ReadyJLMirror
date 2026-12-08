-- F3-01: RLS para incident_response.action_request
-- O worker jlmirror_g11_ir_executor usa BYPASSRLS (decisão arquitetural intencional)

ALTER TABLE incident_response.action_request ENABLE ROW LEVEL SECURITY;
ALTER TABLE incident_response.action_request FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS action_request_tenant ON incident_response.action_request;
CREATE POLICY action_request_tenant ON incident_response.action_request
    USING (tenant_id = current_setting('jlmirror.tenant_id', true))
    WITH CHECK (tenant_id = current_setting('jlmirror.tenant_id', true));
