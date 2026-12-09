-- Migration 022: Enable and force RLS on tables across multiple schemas
-- that were missing tenant isolation.
--
-- Tables covered:
--   notification.notification_destination_config   (FORCE was missing)
--   notification.provider_ref_binding              (no RLS at all)
--   human_operations.*                             (6 tables, no RLS)
--   incident_response.policy                       (no RLS)
--   incident_response.application_error_event      (no RLS)
--   incident_response.dedupe_entry                 (no RLS)
--
-- incident_response.action_request already has ENABLE+FORCE RLS (021).
-- jlmirror_worker: BYPASSRLS for all schemas — no policy change needed.

BEGIN;

-- ── notification.notification_destination_config ──────────────────────────────
-- ENABLE RLS was set in 012_g22_email_notification.sql; FORCE was missing.

ALTER TABLE notification.notification_destination_config FORCE ROW LEVEL SECURITY;

-- ── notification.provider_ref_binding ─────────────────────────────────────────

ALTER TABLE notification.provider_ref_binding ENABLE ROW LEVEL SECURITY;
ALTER TABLE notification.provider_ref_binding FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS provider_ref_binding_tenant ON notification.provider_ref_binding;
CREATE POLICY provider_ref_binding_tenant ON notification.provider_ref_binding
    USING  (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''))
    WITH CHECK (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''));

-- ── human_operations ──────────────────────────────────────────────────────────

ALTER TABLE human_operations.resource_responsibility_assignment ENABLE ROW LEVEL SECURITY;
ALTER TABLE human_operations.resource_responsibility_assignment FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS rra_tenant ON human_operations.resource_responsibility_assignment;
CREATE POLICY rra_tenant ON human_operations.resource_responsibility_assignment
    USING  (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''))
    WITH CHECK (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''));

ALTER TABLE human_operations.alert_action_assignment ENABLE ROW LEVEL SECURITY;
ALTER TABLE human_operations.alert_action_assignment FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS aaa_tenant ON human_operations.alert_action_assignment;
CREATE POLICY aaa_tenant ON human_operations.alert_action_assignment
    USING  (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''))
    WITH CHECK (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''));

ALTER TABLE human_operations.alert_acknowledgement ENABLE ROW LEVEL SECURITY;
ALTER TABLE human_operations.alert_acknowledgement FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS ack_tenant ON human_operations.alert_acknowledgement;
CREATE POLICY ack_tenant ON human_operations.alert_acknowledgement
    USING  (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''))
    WITH CHECK (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''));

ALTER TABLE human_operations.visibility_requirement ENABLE ROW LEVEL SECURITY;
ALTER TABLE human_operations.visibility_requirement FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS vr_tenant ON human_operations.visibility_requirement;
CREATE POLICY vr_tenant ON human_operations.visibility_requirement
    USING  (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''))
    WITH CHECK (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''));

ALTER TABLE human_operations.visibility_receipt ENABLE ROW LEVEL SECURITY;
ALTER TABLE human_operations.visibility_receipt FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS vreceipt_tenant ON human_operations.visibility_receipt;
CREATE POLICY vreceipt_tenant ON human_operations.visibility_receipt
    USING  (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''))
    WITH CHECK (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''));

ALTER TABLE human_operations.current_action_projection ENABLE ROW LEVEL SECURITY;
ALTER TABLE human_operations.current_action_projection FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS cap_tenant ON human_operations.current_action_projection;
CREATE POLICY cap_tenant ON human_operations.current_action_projection
    USING  (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''))
    WITH CHECK (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''));

-- ── incident_response ─────────────────────────────────────────────────────────
-- incident_response.policy has tenant_id as PRIMARY KEY (one row per tenant).

ALTER TABLE incident_response.policy ENABLE ROW LEVEL SECURITY;
ALTER TABLE incident_response.policy FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS ir_policy_tenant ON incident_response.policy;
CREATE POLICY ir_policy_tenant ON incident_response.policy
    USING  (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''))
    WITH CHECK (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''));

ALTER TABLE incident_response.application_error_event ENABLE ROW LEVEL SECURITY;
ALTER TABLE incident_response.application_error_event FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS aee_tenant ON incident_response.application_error_event;
CREATE POLICY aee_tenant ON incident_response.application_error_event
    USING  (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''))
    WITH CHECK (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''));

ALTER TABLE incident_response.dedupe_entry ENABLE ROW LEVEL SECURITY;
ALTER TABLE incident_response.dedupe_entry FORCE  ROW LEVEL SECURITY;
DROP POLICY IF EXISTS dedupe_entry_tenant ON incident_response.dedupe_entry;
CREATE POLICY dedupe_entry_tenant ON incident_response.dedupe_entry
    USING  (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''))
    WITH CHECK (tenant_id = NULLIF(current_setting('jlmirror.tenant_id', true), ''));

COMMIT;
