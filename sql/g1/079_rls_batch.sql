-- F3-01: RLS batch — tabelas g1 sem RLS
-- Ordem: sql_console_history (prioridade máxima) → restantes por domínio

-- ── sql_console_history (prioridade máxima — exposição de queries SQL) ─────
ALTER TABLE g1.sql_console_history ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.sql_console_history FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS sql_console_history_tenant ON g1.sql_console_history;
CREATE POLICY sql_console_history_tenant ON g1.sql_console_history
    USING (tenant_id = current_setting('jlmirror.tenant_id', true))
    WITH CHECK (tenant_id = current_setting('jlmirror.tenant_id', true));

-- ── user_layout ──────────────────────────────────────────────────────────────
ALTER TABLE g1.user_layout ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.user_layout FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS user_layout_tenant ON g1.user_layout;
CREATE POLICY user_layout_tenant ON g1.user_layout
    USING (tenant_id = current_setting('jlmirror.tenant_id', true))
    WITH CHECK (tenant_id = current_setting('jlmirror.tenant_id', true));

-- ── oncall ───────────────────────────────────────────────────────────────────
ALTER TABLE g1.oncall_schedule ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.oncall_schedule FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS oncall_schedule_tenant ON g1.oncall_schedule;
CREATE POLICY oncall_schedule_tenant ON g1.oncall_schedule
    USING (tenant_id = current_setting('jlmirror.tenant_id', true))
    WITH CHECK (tenant_id = current_setting('jlmirror.tenant_id', true));

ALTER TABLE g1.oncall_shift ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.oncall_shift FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS oncall_shift_tenant ON g1.oncall_shift;
CREATE POLICY oncall_shift_tenant ON g1.oncall_shift
    USING (tenant_id = current_setting('jlmirror.tenant_id', true))
    WITH CHECK (tenant_id = current_setting('jlmirror.tenant_id', true));

-- ── knowledge base ───────────────────────────────────────────────────────────
ALTER TABLE g1.kb_category ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.kb_category FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS kb_category_tenant ON g1.kb_category;
CREATE POLICY kb_category_tenant ON g1.kb_category
    USING (tenant_id = current_setting('jlmirror.tenant_id', true))
    WITH CHECK (tenant_id = current_setting('jlmirror.tenant_id', true));

ALTER TABLE g1.kb_article ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.kb_article FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS kb_article_tenant ON g1.kb_article;
CREATE POLICY kb_article_tenant ON g1.kb_article
    USING (tenant_id = current_setting('jlmirror.tenant_id', true))
    WITH CHECK (tenant_id = current_setting('jlmirror.tenant_id', true));

ALTER TABLE g1.kb_article_incident ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.kb_article_incident FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS kb_article_incident_tenant ON g1.kb_article_incident;
CREATE POLICY kb_article_incident_tenant ON g1.kb_article_incident
    USING (tenant_id = current_setting('jlmirror.tenant_id', true))
    WITH CHECK (tenant_id = current_setting('jlmirror.tenant_id', true));

-- ── security ─────────────────────────────────────────────────────────────────
ALTER TABLE g1.security_rule ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.security_rule FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS security_rule_tenant ON g1.security_rule;
CREATE POLICY security_rule_tenant ON g1.security_rule
    USING (tenant_id = current_setting('jlmirror.tenant_id', true))
    WITH CHECK (tenant_id = current_setting('jlmirror.tenant_id', true));

ALTER TABLE g1.security_finding ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.security_finding FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS security_finding_tenant ON g1.security_finding;
CREATE POLICY security_finding_tenant ON g1.security_finding
    USING (tenant_id = current_setting('jlmirror.tenant_id', true))
    WITH CHECK (tenant_id = current_setting('jlmirror.tenant_id', true));

-- ── chatops ───────────────────────────────────────────────────────────────────
ALTER TABLE g1.chatops_workspace ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.chatops_workspace FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS chatops_workspace_tenant ON g1.chatops_workspace;
CREATE POLICY chatops_workspace_tenant ON g1.chatops_workspace
    USING (tenant_id = current_setting('jlmirror.tenant_id', true))
    WITH CHECK (tenant_id = current_setting('jlmirror.tenant_id', true));

ALTER TABLE g1.chatops_channel_binding ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.chatops_channel_binding FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS chatops_channel_binding_tenant ON g1.chatops_channel_binding;
CREATE POLICY chatops_channel_binding_tenant ON g1.chatops_channel_binding
    USING (tenant_id = current_setting('jlmirror.tenant_id', true))
    WITH CHECK (tenant_id = current_setting('jlmirror.tenant_id', true));

ALTER TABLE g1.chatops_outbound_message ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.chatops_outbound_message FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS chatops_outbound_message_tenant ON g1.chatops_outbound_message;
CREATE POLICY chatops_outbound_message_tenant ON g1.chatops_outbound_message
    USING (tenant_id = current_setting('jlmirror.tenant_id', true))
    WITH CHECK (tenant_id = current_setting('jlmirror.tenant_id', true));

ALTER TABLE g1.chatops_command_log ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.chatops_command_log FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS chatops_command_log_tenant ON g1.chatops_command_log;
CREATE POLICY chatops_command_log_tenant ON g1.chatops_command_log
    USING (tenant_id = current_setting('jlmirror.tenant_id', true))
    WITH CHECK (tenant_id = current_setting('jlmirror.tenant_id', true));

-- ── firewall ─────────────────────────────────────────────────────────────────
ALTER TABLE g1.firewall_ruleset ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.firewall_ruleset FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS firewall_ruleset_tenant ON g1.firewall_ruleset;
CREATE POLICY firewall_ruleset_tenant ON g1.firewall_ruleset
    USING (tenant_id = current_setting('jlmirror.tenant_id', true))
    WITH CHECK (tenant_id = current_setting('jlmirror.tenant_id', true));

ALTER TABLE g1.firewall_rule ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.firewall_rule FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS firewall_rule_tenant ON g1.firewall_rule;
CREATE POLICY firewall_rule_tenant ON g1.firewall_rule
    USING (tenant_id = current_setting('jlmirror.tenant_id', true))
    WITH CHECK (tenant_id = current_setting('jlmirror.tenant_id', true));

ALTER TABLE g1.firewall_rule_version ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.firewall_rule_version FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS firewall_rule_version_tenant ON g1.firewall_rule_version;
CREATE POLICY firewall_rule_version_tenant ON g1.firewall_rule_version
    USING (tenant_id = current_setting('jlmirror.tenant_id', true))
    WITH CHECK (tenant_id = current_setting('jlmirror.tenant_id', true));

ALTER TABLE g1.firewall_deployment ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.firewall_deployment FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS firewall_deployment_tenant ON g1.firewall_deployment;
CREATE POLICY firewall_deployment_tenant ON g1.firewall_deployment
    USING (tenant_id = current_setting('jlmirror.tenant_id', true))
    WITH CHECK (tenant_id = current_setting('jlmirror.tenant_id', true));

-- ── kubernetes ───────────────────────────────────────────────────────────────
ALTER TABLE g1.k8s_cluster ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.k8s_cluster FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS k8s_cluster_tenant ON g1.k8s_cluster;
CREATE POLICY k8s_cluster_tenant ON g1.k8s_cluster
    USING (tenant_id = current_setting('jlmirror.tenant_id', true))
    WITH CHECK (tenant_id = current_setting('jlmirror.tenant_id', true));

ALTER TABLE g1.k8s_resource ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.k8s_resource FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS k8s_resource_tenant ON g1.k8s_resource;
CREATE POLICY k8s_resource_tenant ON g1.k8s_resource
    USING (tenant_id = current_setting('jlmirror.tenant_id', true))
    WITH CHECK (tenant_id = current_setting('jlmirror.tenant_id', true));

ALTER TABLE g1.k8s_sync_log ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.k8s_sync_log FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS k8s_sync_log_tenant ON g1.k8s_sync_log;
CREATE POLICY k8s_sync_log_tenant ON g1.k8s_sync_log
    USING (tenant_id = current_setting('jlmirror.tenant_id', true))
    WITH CHECK (tenant_id = current_setting('jlmirror.tenant_id', true));

-- ── workflows ─────────────────────────────────────────────────────────────────
ALTER TABLE g1.workflow ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.workflow FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS workflow_tenant ON g1.workflow;
CREATE POLICY workflow_tenant ON g1.workflow
    USING (tenant_id = current_setting('jlmirror.tenant_id', true))
    WITH CHECK (tenant_id = current_setting('jlmirror.tenant_id', true));

ALTER TABLE g1.workflow_step ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.workflow_step FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS workflow_step_tenant ON g1.workflow_step;
CREATE POLICY workflow_step_tenant ON g1.workflow_step
    USING (tenant_id = current_setting('jlmirror.tenant_id', true))
    WITH CHECK (tenant_id = current_setting('jlmirror.tenant_id', true));

ALTER TABLE g1.workflow_run ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.workflow_run FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS workflow_run_tenant ON g1.workflow_run;
CREATE POLICY workflow_run_tenant ON g1.workflow_run
    USING (tenant_id = current_setting('jlmirror.tenant_id', true))
    WITH CHECK (tenant_id = current_setting('jlmirror.tenant_id', true));

ALTER TABLE g1.workflow_step_run ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.workflow_step_run FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS workflow_step_run_tenant ON g1.workflow_step_run;
CREATE POLICY workflow_step_run_tenant ON g1.workflow_step_run
    USING (tenant_id = current_setting('jlmirror.tenant_id', true))
    WITH CHECK (tenant_id = current_setting('jlmirror.tenant_id', true));

-- ── marketplace / tenant_integration ─────────────────────────────────────────
ALTER TABLE g1.tenant_integration ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.tenant_integration FORCE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS tenant_integration_tenant ON g1.tenant_integration;
CREATE POLICY tenant_integration_tenant ON g1.tenant_integration
    USING (tenant_id = current_setting('jlmirror.tenant_id', true))
    WITH CHECK (tenant_id = current_setting('jlmirror.tenant_id', true));
