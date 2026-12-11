-- Migration 086: Enable and force RLS on g1 business tables that were
-- missing tenant isolation. All tables were created with tenant_id but
-- no ENABLE/FORCE/POLICY was applied in their original migrations.
--
-- Tables covered (22 tables):
--   change_request, change_approval, change_task (ITSM)
--   contract, contract_closure, contract_hour_entry (service contracts)
--   correlation_rule, alert_group, alert_group_member (alert correlation)
--   apm_request_log (APM)
--   automation_script_version (script approval)
--   capacity_threshold (capacity planning)
--   cert_tracker, infra_asset (infra governance)
--   client_companies, company_memberships (client management)
--   discovery_session, discovery_scan_log, discovery_result (discovery)
--   export_template, export_job, import_job (data transfer)
--   portal_invite, portal_session (client portal)
--   quota_events (G13 metering)
--   webhook_endpoint, webhook_delivery (outbound webhooks)
--
-- jlmirror_worker: BYPASSRLS — no policy change needed.
-- jlmirror_app:    sees only rows where tenant_id matches session GUC.

BEGIN;

-- ── ITSM Changes ─────────────────────────────────────────────────────────────

ALTER TABLE g1.change_request ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.change_request FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS change_request_tenant ON g1.change_request;
CREATE POLICY change_request_tenant ON g1.change_request
    USING  (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''))
    WITH CHECK (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''));

ALTER TABLE g1.change_approval ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.change_approval FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS change_approval_tenant ON g1.change_approval;
CREATE POLICY change_approval_tenant ON g1.change_approval
    USING  (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''))
    WITH CHECK (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''));

ALTER TABLE g1.change_task ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.change_task FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS change_task_tenant ON g1.change_task;
CREATE POLICY change_task_tenant ON g1.change_task
    USING  (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''))
    WITH CHECK (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''));

-- ── Service Contracts ─────────────────────────────────────────────────────────
-- Tabela foi renomeada em 082_rename_contract_to_service_contract.sql

ALTER TABLE g1.service_contract ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.service_contract FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS service_contract_tenant ON g1.service_contract;
DROP POLICY IF EXISTS contract_tenant ON g1.service_contract;
CREATE POLICY service_contract_tenant ON g1.service_contract
    USING  (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''))
    WITH CHECK (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''));

ALTER TABLE g1.contract_closure ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.contract_closure FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS contract_closure_tenant ON g1.contract_closure;
CREATE POLICY contract_closure_tenant ON g1.contract_closure
    USING  (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''))
    WITH CHECK (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''));

ALTER TABLE g1.contract_hour_entry ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.contract_hour_entry FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS contract_hour_entry_tenant ON g1.contract_hour_entry;
CREATE POLICY contract_hour_entry_tenant ON g1.contract_hour_entry
    USING  (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''))
    WITH CHECK (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''));

-- ── Alert Correlation ─────────────────────────────────────────────────────────

ALTER TABLE g1.correlation_rule ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.correlation_rule FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS correlation_rule_tenant ON g1.correlation_rule;
CREATE POLICY correlation_rule_tenant ON g1.correlation_rule
    USING  (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''))
    WITH CHECK (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''));

ALTER TABLE g1.alert_group ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.alert_group FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS alert_group_tenant ON g1.alert_group;
CREATE POLICY alert_group_tenant ON g1.alert_group
    USING  (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''))
    WITH CHECK (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''));

ALTER TABLE g1.alert_group_member ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.alert_group_member FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS alert_group_member_tenant ON g1.alert_group_member;
CREATE POLICY alert_group_member_tenant ON g1.alert_group_member
    USING  (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''))
    WITH CHECK (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''));

-- ── APM ───────────────────────────────────────────────────────────────────────

ALTER TABLE g1.apm_request_log ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.apm_request_log FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS apm_request_log_tenant ON g1.apm_request_log;
CREATE POLICY apm_request_log_tenant ON g1.apm_request_log
    USING  (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''))
    WITH CHECK (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''));

-- ── Script Approval ───────────────────────────────────────────────────────────

ALTER TABLE g1.automation_script_version ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.automation_script_version FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS automation_script_version_tenant ON g1.automation_script_version;
CREATE POLICY automation_script_version_tenant ON g1.automation_script_version
    USING  (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''))
    WITH CHECK (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''));

-- ── Capacity Planning ─────────────────────────────────────────────────────────

ALTER TABLE g1.capacity_threshold ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.capacity_threshold FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS capacity_threshold_tenant ON g1.capacity_threshold;
CREATE POLICY capacity_threshold_tenant ON g1.capacity_threshold
    USING  (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''))
    WITH CHECK (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''));

-- ── Infra Governance ──────────────────────────────────────────────────────────

ALTER TABLE g1.cert_tracker ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.cert_tracker FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS cert_tracker_tenant ON g1.cert_tracker;
CREATE POLICY cert_tracker_tenant ON g1.cert_tracker
    USING  (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''))
    WITH CHECK (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''));

ALTER TABLE g1.infra_asset ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.infra_asset FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS infra_asset_tenant ON g1.infra_asset;
CREATE POLICY infra_asset_tenant ON g1.infra_asset
    USING  (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''))
    WITH CHECK (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''));

-- ── Client Companies ──────────────────────────────────────────────────────────

ALTER TABLE g1.client_companies ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.client_companies FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS client_companies_tenant ON g1.client_companies;
CREATE POLICY client_companies_tenant ON g1.client_companies
    USING  (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''))
    WITH CHECK (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''));

ALTER TABLE g1.company_memberships ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.company_memberships FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS company_memberships_tenant ON g1.company_memberships;
CREATE POLICY company_memberships_tenant ON g1.company_memberships
    USING  (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''))
    WITH CHECK (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''));

-- ── Discovery ─────────────────────────────────────────────────────────────────

ALTER TABLE g1.discovery_session ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.discovery_session FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS discovery_session_tenant ON g1.discovery_session;
CREATE POLICY discovery_session_tenant ON g1.discovery_session
    USING  (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''))
    WITH CHECK (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''));

ALTER TABLE g1.discovery_scan_log ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.discovery_scan_log FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS discovery_scan_log_tenant ON g1.discovery_scan_log;
CREATE POLICY discovery_scan_log_tenant ON g1.discovery_scan_log
    USING  (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''))
    WITH CHECK (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''));

ALTER TABLE g1.discovery_result ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.discovery_result FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS discovery_result_tenant ON g1.discovery_result;
CREATE POLICY discovery_result_tenant ON g1.discovery_result
    USING  (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''))
    WITH CHECK (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''));

-- ── Data Transfer ─────────────────────────────────────────────────────────────

ALTER TABLE g1.export_template ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.export_template FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS export_template_tenant ON g1.export_template;
CREATE POLICY export_template_tenant ON g1.export_template
    USING  (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''))
    WITH CHECK (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''));

ALTER TABLE g1.export_job ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.export_job FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS export_job_tenant ON g1.export_job;
CREATE POLICY export_job_tenant ON g1.export_job
    USING  (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''))
    WITH CHECK (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''));

ALTER TABLE g1.import_job ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.import_job FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS import_job_tenant ON g1.import_job;
CREATE POLICY import_job_tenant ON g1.import_job
    USING  (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''))
    WITH CHECK (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''));

-- ── Client Portal ─────────────────────────────────────────────────────────────
-- portal_invite e portal_session usam tenant_id TEXT (igual às outras tabelas g1).

ALTER TABLE g1.portal_invite ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.portal_invite FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS portal_invite_tenant ON g1.portal_invite;
CREATE POLICY portal_invite_tenant ON g1.portal_invite
    USING  (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''))
    WITH CHECK (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''));

ALTER TABLE g1.portal_session ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.portal_session FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS portal_session_tenant ON g1.portal_session;
CREATE POLICY portal_session_tenant ON g1.portal_session
    USING  (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''))
    WITH CHECK (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''));

-- ── G13 Quota Events ──────────────────────────────────────────────────────────

ALTER TABLE g1.quota_events ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.quota_events FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS quota_events_tenant ON g1.quota_events;
CREATE POLICY quota_events_tenant ON g1.quota_events
    USING  (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''))
    WITH CHECK (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''));

-- ── Outbound Webhooks ─────────────────────────────────────────────────────────

ALTER TABLE g1.webhook_endpoint ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.webhook_endpoint FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS webhook_endpoint_tenant ON g1.webhook_endpoint;
CREATE POLICY webhook_endpoint_tenant ON g1.webhook_endpoint
    USING  (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''))
    WITH CHECK (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''));

ALTER TABLE g1.webhook_delivery ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.webhook_delivery FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS webhook_delivery_tenant ON g1.webhook_delivery;
CREATE POLICY webhook_delivery_tenant ON g1.webhook_delivery
    USING  (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''))
    WITH CHECK (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''));

COMMIT;
