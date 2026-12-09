-- F3-06: Seed dos planos JL (G13 §Record #69, 2026-11-25)
-- Idempotente — usa ON CONFLICT DO UPDATE; seguro para re-aplicar.

BEGIN;

-- ── PLANOS ────────────────────────────────────────────────────────────────────

INSERT INTO g1.plans (plan_id, display_name, description, sort_order, price_monthly, price_currency, state)
VALUES
    ('starter',         'Starter',         'Monitoramento básico para pequenas equipes',                  10, NULL, 'BRL', 'active'),
    ('professional',    'Professional',    'Plataforma completa de monitoramento e ITSM',                 20, NULL, 'BRL', 'active'),
    ('enterprise',      'Enterprise',      'Capacidade ilimitada + automação, AIOps e APM',               30, NULL, 'BRL', 'active'),
    ('msp',             'MSP',             'Gerenciamento multi-tenant para MSPs (até 50 clientes)',      40, NULL, 'BRL', 'active'),
    ('msp-enterprise',  'MSP Enterprise',  'MSP sem limites — clientes, dispositivos e usuários ilimitados', 50, NULL, 'BRL', 'active'),
    ('internal-jl',     'JL Internal',     'Plano interno JL — acesso total, sem limites',               99, NULL, 'BRL', 'active')
ON CONFLICT (plan_id) DO UPDATE
    SET display_name  = EXCLUDED.display_name,
        description   = EXCLUDED.description,
        sort_order    = EXCLUDED.sort_order,
        state         = EXCLUDED.state,
        updated_at    = now();


-- ── CAPABILITIES ──────────────────────────────────────────────────────────────

-- Starter
INSERT INTO g1.plan_capabilities (plan_id, capability) VALUES
    ('starter', 'monitoring'),
    ('starter', 'alerting'),
    ('starter', 'notifications'),
    ('starter', 'maintenance'),
    ('starter', 'noc_stream')
ON CONFLICT DO NOTHING;

-- Professional (Starter + mais)
INSERT INTO g1.plan_capabilities (plan_id, capability) VALUES
    ('professional', 'monitoring'),
    ('professional', 'alerting'),
    ('professional', 'alertmanager_integration'),
    ('professional', 'notifications'),
    ('professional', 'maintenance'),
    ('professional', 'escalation'),
    ('professional', 'itsm_incidents'),
    ('professional', 'itsm_changes'),
    ('professional', 'sla'),
    ('professional', 'kb'),
    ('professional', 'helpdesk'),
    ('professional', 'human_ops'),
    ('professional', 'oncall'),
    ('professional', 'synthetic'),
    ('professional', 'reports'),
    ('professional', 'finops'),
    ('professional', 'billing'),
    ('professional', 'status_page'),
    ('professional', 'noc_stream')
ON CONFLICT DO NOTHING;

-- Enterprise (Professional + mais)
INSERT INTO g1.plan_capabilities (plan_id, capability) VALUES
    ('enterprise', 'monitoring'),
    ('enterprise', 'alerting'),
    ('enterprise', 'alertmanager_integration'),
    ('enterprise', 'notifications'),
    ('enterprise', 'maintenance'),
    ('enterprise', 'escalation'),
    ('enterprise', 'itsm_incidents'),
    ('enterprise', 'itsm_changes'),
    ('enterprise', 'sla'),
    ('enterprise', 'kb'),
    ('enterprise', 'helpdesk'),
    ('enterprise', 'human_ops'),
    ('enterprise', 'oncall'),
    ('enterprise', 'synthetic'),
    ('enterprise', 'infra'),
    ('enterprise', 'config_drift'),
    ('enterprise', 'automation'),
    ('enterprise', 'reports'),
    ('enterprise', 'aiops'),
    ('enterprise', 'incident_response'),
    ('enterprise', 'apm'),
    ('enterprise', 'executive_dashboard'),
    ('enterprise', 'finops'),
    ('enterprise', 'billing'),
    ('enterprise', 'status_page'),
    ('enterprise', 'noc_stream'),
    ('enterprise', 'branding'),
    ('enterprise', 'api_keys')
ON CONFLICT DO NOTHING;

-- MSP (Professional + multi-tenant)
INSERT INTO g1.plan_capabilities (plan_id, capability) VALUES
    ('msp', 'monitoring'),
    ('msp', 'alerting'),
    ('msp', 'alertmanager_integration'),
    ('msp', 'notifications'),
    ('msp', 'maintenance'),
    ('msp', 'escalation'),
    ('msp', 'itsm_incidents'),
    ('msp', 'itsm_changes'),
    ('msp', 'sla'),
    ('msp', 'kb'),
    ('msp', 'helpdesk'),
    ('msp', 'human_ops'),
    ('msp', 'oncall'),
    ('msp', 'synthetic'),
    ('msp', 'reports'),
    ('msp', 'finops'),
    ('msp', 'billing'),
    ('msp', 'status_page'),
    ('msp', 'noc_stream'),
    ('msp', 'msp_overview'),
    ('msp', 'client_companies')
ON CONFLICT DO NOTHING;

-- MSP Enterprise (Enterprise + multi-tenant)
INSERT INTO g1.plan_capabilities (plan_id, capability) VALUES
    ('msp-enterprise', 'monitoring'),
    ('msp-enterprise', 'alerting'),
    ('msp-enterprise', 'alertmanager_integration'),
    ('msp-enterprise', 'notifications'),
    ('msp-enterprise', 'maintenance'),
    ('msp-enterprise', 'escalation'),
    ('msp-enterprise', 'itsm_incidents'),
    ('msp-enterprise', 'itsm_changes'),
    ('msp-enterprise', 'sla'),
    ('msp-enterprise', 'kb'),
    ('msp-enterprise', 'helpdesk'),
    ('msp-enterprise', 'human_ops'),
    ('msp-enterprise', 'oncall'),
    ('msp-enterprise', 'synthetic'),
    ('msp-enterprise', 'infra'),
    ('msp-enterprise', 'config_drift'),
    ('msp-enterprise', 'automation'),
    ('msp-enterprise', 'reports'),
    ('msp-enterprise', 'aiops'),
    ('msp-enterprise', 'incident_response'),
    ('msp-enterprise', 'apm'),
    ('msp-enterprise', 'executive_dashboard'),
    ('msp-enterprise', 'finops'),
    ('msp-enterprise', 'billing'),
    ('msp-enterprise', 'status_page'),
    ('msp-enterprise', 'noc_stream'),
    ('msp-enterprise', 'branding'),
    ('msp-enterprise', 'api_keys'),
    ('msp-enterprise', 'msp_overview'),
    ('msp-enterprise', 'client_companies')
ON CONFLICT DO NOTHING;

-- Internal JL (tudo)
INSERT INTO g1.plan_capabilities (plan_id, capability) VALUES
    ('internal-jl', 'monitoring'),
    ('internal-jl', 'alerting'),
    ('internal-jl', 'alertmanager_integration'),
    ('internal-jl', 'notifications'),
    ('internal-jl', 'maintenance'),
    ('internal-jl', 'escalation'),
    ('internal-jl', 'itsm_incidents'),
    ('internal-jl', 'itsm_changes'),
    ('internal-jl', 'sla'),
    ('internal-jl', 'kb'),
    ('internal-jl', 'helpdesk'),
    ('internal-jl', 'human_ops'),
    ('internal-jl', 'oncall'),
    ('internal-jl', 'synthetic'),
    ('internal-jl', 'infra'),
    ('internal-jl', 'config_drift'),
    ('internal-jl', 'automation'),
    ('internal-jl', 'reports'),
    ('internal-jl', 'aiops'),
    ('internal-jl', 'incident_response'),
    ('internal-jl', 'apm'),
    ('internal-jl', 'executive_dashboard'),
    ('internal-jl', 'finops'),
    ('internal-jl', 'billing'),
    ('internal-jl', 'status_page'),
    ('internal-jl', 'noc_stream'),
    ('internal-jl', 'branding'),
    ('internal-jl', 'api_keys'),
    ('internal-jl', 'msp_overview'),
    ('internal-jl', 'client_companies'),
    ('internal-jl', 'client_portal')
ON CONFLICT DO NOTHING;


-- ── QUOTAS ────────────────────────────────────────────────────────────────────
-- quota_value: -1 = ilimitado

INSERT INTO g1.plan_quotas (plan_id, quota_key, quota_value) VALUES
    -- Starter
    ('starter', 'max_devices',           50),
    ('starter', 'max_agents',             2),
    ('starter', 'max_users',              5),
    ('starter', 'max_monitors',          10),
    ('starter', 'max_oncall_schedules',   2),
    ('starter', 'max_automation_rules',   5),
    ('starter', 'max_reports',            5),
    ('starter', 'max_api_keys',           5),
    ('starter', 'data_retention_days',   30),
    ('starter', 'max_client_tenants',    -1),
    -- Professional
    ('professional', 'max_devices',         500),
    ('professional', 'max_agents',            5),
    ('professional', 'max_users',            20),
    ('professional', 'max_monitors',         50),
    ('professional', 'max_oncall_schedules', 10),
    ('professional', 'max_automation_rules', 20),
    ('professional', 'max_reports',          20),
    ('professional', 'max_api_keys',         20),
    ('professional', 'data_retention_days',  90),
    ('professional', 'max_client_tenants',   -1),
    -- Enterprise (ilimitado)
    ('enterprise', 'max_devices',          -1),
    ('enterprise', 'max_agents',           -1),
    ('enterprise', 'max_users',            -1),
    ('enterprise', 'max_monitors',         -1),
    ('enterprise', 'max_oncall_schedules', -1),
    ('enterprise', 'max_automation_rules', -1),
    ('enterprise', 'max_reports',          -1),
    ('enterprise', 'max_api_keys',         -1),
    ('enterprise', 'data_retention_days',  365),
    ('enterprise', 'max_client_tenants',   -1),
    -- MSP
    ('msp', 'max_devices',           500),
    ('msp', 'max_agents',              5),
    ('msp', 'max_users',              20),
    ('msp', 'max_monitors',           50),
    ('msp', 'max_oncall_schedules',   10),
    ('msp', 'max_automation_rules',   20),
    ('msp', 'max_reports',            20),
    ('msp', 'max_api_keys',           20),
    ('msp', 'data_retention_days',    90),
    ('msp', 'max_client_tenants',     50),
    -- MSP Enterprise (ilimitado)
    ('msp-enterprise', 'max_devices',          -1),
    ('msp-enterprise', 'max_agents',           -1),
    ('msp-enterprise', 'max_users',            -1),
    ('msp-enterprise', 'max_monitors',         -1),
    ('msp-enterprise', 'max_oncall_schedules', -1),
    ('msp-enterprise', 'max_automation_rules', -1),
    ('msp-enterprise', 'max_reports',          -1),
    ('msp-enterprise', 'max_api_keys',         -1),
    ('msp-enterprise', 'data_retention_days',  365),
    ('msp-enterprise', 'max_client_tenants',   -1),
    -- Internal JL (ilimitado)
    ('internal-jl', 'max_devices',          -1),
    ('internal-jl', 'max_agents',           -1),
    ('internal-jl', 'max_users',            -1),
    ('internal-jl', 'max_monitors',         -1),
    ('internal-jl', 'max_oncall_schedules', -1),
    ('internal-jl', 'max_automation_rules', -1),
    ('internal-jl', 'max_reports',          -1),
    ('internal-jl', 'max_api_keys',         -1),
    ('internal-jl', 'data_retention_days',  -1),
    ('internal-jl', 'max_client_tenants',   -1)
ON CONFLICT (plan_id, quota_key) DO UPDATE
    SET quota_value = EXCLUDED.quota_value;

COMMIT;
