-- Seed inicial do catálogo de planos G13 (Record #69, Mauricio, 25/11/2026)
-- 5 planos: Starter, Professional, Enterprise, MSP, MSP Enterprise
-- Idempotente: ON CONFLICT DO NOTHING

-- ─── Planos ─────────────────────────────────────────────────────────────────
INSERT INTO g1.plans (plan_id, display_name, description, sort_order, price_monthly, price_currency, state)
VALUES
  ('starter',       'Starter',       'Monitoramento básico para pequenas equipes',          10,     990, 'BRL', 'active'),
  ('professional',  'Professional',  'Plataforma completa para TI corporativa',             20,    3990, 'BRL', 'active'),
  ('enterprise',    'Enterprise',    'Plataforma completa com AIOps e automação avançada',  30,    9990, 'BRL', 'active'),
  ('msp',           'MSP',           'Multi-tenant para provedores de serviços gerenciados', 40,   7990, 'BRL', 'active'),
  ('msp-enterprise','MSP Enterprise','Multi-tenant ilimitado com todos os módulos',          50,  19990, 'BRL', 'active')
ON CONFLICT (plan_id) DO NOTHING;

-- ─── Capabilities ────────────────────────────────────────────────────────────

-- Starter: módulos básicos de monitoramento
INSERT INTO g1.plan_capabilities (plan_id, capability)
VALUES
  ('starter', 'monitoring'),
  ('starter', 'alerting'),
  ('starter', 'notifications'),
  ('starter', 'maintenance'),
  ('starter', 'noc_stream')
ON CONFLICT DO NOTHING;

-- Professional: Starter + ITSM, SLA, escalação, sintético, relatórios etc.
INSERT INTO g1.plan_capabilities (plan_id, capability)
SELECT 'professional', capability FROM g1.plan_capabilities WHERE plan_id = 'starter'
ON CONFLICT DO NOTHING;

INSERT INTO g1.plan_capabilities (plan_id, capability)
VALUES
  ('professional', 'alertmanager_integration'),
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
  ('professional', 'status_page')
ON CONFLICT DO NOTHING;

-- Enterprise: Professional + automação, AIOps, APM, IR, dashboard executivo etc.
INSERT INTO g1.plan_capabilities (plan_id, capability)
SELECT 'enterprise', capability FROM g1.plan_capabilities WHERE plan_id = 'professional'
ON CONFLICT DO NOTHING;

INSERT INTO g1.plan_capabilities (plan_id, capability)
VALUES
  ('enterprise', 'automation'),
  ('enterprise', 'aiops'),
  ('enterprise', 'incident_response'),
  ('enterprise', 'apm'),
  ('enterprise', 'executive_dashboard'),
  ('enterprise', 'config_drift'),
  ('enterprise', 'infra'),
  ('enterprise', 'branding'),
  ('enterprise', 'api_keys')
ON CONFLICT DO NOTHING;

-- MSP: Professional + visão multi-tenant
INSERT INTO g1.plan_capabilities (plan_id, capability)
SELECT 'msp', capability FROM g1.plan_capabilities WHERE plan_id = 'professional'
ON CONFLICT DO NOTHING;

INSERT INTO g1.plan_capabilities (plan_id, capability)
VALUES
  ('msp', 'msp_overview'),
  ('msp', 'client_companies'),
  ('msp', 'client_portal')
ON CONFLICT DO NOTHING;

-- MSP Enterprise: Enterprise + visão multi-tenant
INSERT INTO g1.plan_capabilities (plan_id, capability)
SELECT 'msp-enterprise', capability FROM g1.plan_capabilities WHERE plan_id = 'enterprise'
ON CONFLICT DO NOTHING;

INSERT INTO g1.plan_capabilities (plan_id, capability)
VALUES
  ('msp-enterprise', 'msp_overview'),
  ('msp-enterprise', 'client_companies'),
  ('msp-enterprise', 'client_portal')
ON CONFLICT DO NOTHING;

-- ─── Quotas ──────────────────────────────────────────────────────────────────

-- Starter
INSERT INTO g1.plan_quotas (plan_id, quota_key, quota_value)
VALUES
  ('starter', 'max_devices',          50),
  ('starter', 'max_users',             5),
  ('starter', 'max_agents',            2),
  ('starter', 'max_monitors',          5),
  ('starter', 'max_oncall_schedules',  1),
  ('starter', 'max_automation_rules',  0),
  ('starter', 'max_reports',           2),
  ('starter', 'max_api_keys',          2),
  ('starter', 'data_retention_days',  30),
  ('starter', 'max_client_tenants',    0)
ON CONFLICT DO NOTHING;

-- Professional
INSERT INTO g1.plan_quotas (plan_id, quota_key, quota_value)
VALUES
  ('professional', 'max_devices',          500),
  ('professional', 'max_users',             20),
  ('professional', 'max_agents',            10),
  ('professional', 'max_monitors',          50),
  ('professional', 'max_oncall_schedules',  10),
  ('professional', 'max_automation_rules',  20),
  ('professional', 'max_reports',           20),
  ('professional', 'max_api_keys',          10),
  ('professional', 'data_retention_days',   90),
  ('professional', 'max_client_tenants',     0)
ON CONFLICT DO NOTHING;

-- Enterprise: ilimitado (-1)
INSERT INTO g1.plan_quotas (plan_id, quota_key, quota_value)
VALUES
  ('enterprise', 'max_devices',          -1),
  ('enterprise', 'max_users',            -1),
  ('enterprise', 'max_agents',           -1),
  ('enterprise', 'max_monitors',         -1),
  ('enterprise', 'max_oncall_schedules', -1),
  ('enterprise', 'max_automation_rules', -1),
  ('enterprise', 'max_reports',          -1),
  ('enterprise', 'max_api_keys',         -1),
  ('enterprise', 'data_retention_days', 365),
  ('enterprise', 'max_client_tenants',    0)
ON CONFLICT DO NOTHING;

-- MSP
INSERT INTO g1.plan_quotas (plan_id, quota_key, quota_value)
VALUES
  ('msp', 'max_devices',          500),
  ('msp', 'max_users',             20),
  ('msp', 'max_agents',            10),
  ('msp', 'max_monitors',          50),
  ('msp', 'max_oncall_schedules',  10),
  ('msp', 'max_automation_rules',  20),
  ('msp', 'max_reports',           20),
  ('msp', 'max_api_keys',          20),
  ('msp', 'data_retention_days',   90),
  ('msp', 'max_client_tenants',    50)
ON CONFLICT DO NOTHING;

-- MSP Enterprise: ilimitado
INSERT INTO g1.plan_quotas (plan_id, quota_key, quota_value)
VALUES
  ('msp-enterprise', 'max_devices',          -1),
  ('msp-enterprise', 'max_users',            -1),
  ('msp-enterprise', 'max_agents',           -1),
  ('msp-enterprise', 'max_monitors',         -1),
  ('msp-enterprise', 'max_oncall_schedules', -1),
  ('msp-enterprise', 'max_automation_rules', -1),
  ('msp-enterprise', 'max_reports',          -1),
  ('msp-enterprise', 'max_api_keys',         -1),
  ('msp-enterprise', 'data_retention_days', 730),
  ('msp-enterprise', 'max_client_tenants',   -1)
ON CONFLICT DO NOTHING;
