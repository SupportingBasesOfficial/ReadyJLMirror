-- G33 relatórios: ENABLE + FORCE RLS em 3 tabelas + coluna triggered_by.
-- Sem FORCE RLS, o owner jlmirror_app bypassa o isolamento de tenant.

ALTER TABLE g1.report_template ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.report_template FORCE ROW LEVEL SECURITY;

ALTER TABLE g1.report_schedule ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.report_schedule FORCE ROW LEVEL SECURITY;

ALTER TABLE g1.report_delivery ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.report_delivery FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS report_template_tenant ON g1.report_template;
DROP POLICY IF EXISTS report_schedule_tenant ON g1.report_schedule;
DROP POLICY IF EXISTS report_delivery_tenant ON g1.report_delivery;
CREATE POLICY report_template_tenant ON g1.report_template
    USING (tenant_id = current_setting('jlmirror.tenant_id', true));

CREATE POLICY report_schedule_tenant ON g1.report_schedule
    USING (tenant_id = current_setting('jlmirror.tenant_id', true));

CREATE POLICY report_delivery_tenant ON g1.report_delivery
    USING (tenant_id = current_setting('jlmirror.tenant_id', true));

-- Registra quem disparou um envio manual (NULL = agendamento automático).
ALTER TABLE g1.report_delivery
    ADD COLUMN IF NOT EXISTS triggered_by TEXT;

CREATE INDEX IF NOT EXISTS idx_report_delivery_pending
    ON g1.report_delivery (tenant_id, created_at)
    WHERE outcome = 'pending';
