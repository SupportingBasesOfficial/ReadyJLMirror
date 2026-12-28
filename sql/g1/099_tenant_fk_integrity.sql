-- Migration 099: add missing FK constraints to g1.tenants for referential integrity.
--
-- Only 6 tables lack coverage entirely (no transitive protection via a CASCADE parent
-- that itself references g1.tenants). The other 25 tables flagged in audit are
-- transitively protected — e.g. backup_snapshot cascades from backup_job which has FK,
-- firewall_rule cascades from firewall_ruleset which has FK, etc.
--
-- Explicitly excluded:
--   g1.usage_meters    — billing records must survive tenant deletion (see 096_*)
--   g1.apm_request_log — tenant_id is nullable (request log, not tenant-owned row)
--   g1.security_finding — transitively covered once security_rule gets FK below
--
-- ON DELETE RESTRICT (default for operational data):
--   The application's tenant-delete workflow must clean these up before deleting the tenant.
--
-- ON DELETE CASCADE (for pure config/preference tables):
--   tenant_status_config and user_layout have no independent business meaning after
--   the tenant is gone — cascade is correct here.

BEGIN;

DO $$
BEGIN

  -- g1.report_delivery — delivery history with no parent reference to tenants
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint c
    JOIN pg_class t ON t.oid = c.conrelid
    JOIN pg_namespace n ON n.oid = t.relnamespace
    WHERE n.nspname = 'g1' AND t.relname = 'report_delivery'
      AND c.conname = 'fk_report_delivery_tenant'
  ) THEN
    ALTER TABLE g1.report_delivery
      ADD CONSTRAINT fk_report_delivery_tenant
      FOREIGN KEY (tenant_id) REFERENCES g1.tenants(tenant_id)
      ON DELETE RESTRICT;
  END IF;

  -- g1.security_rule — operational config with no parent table
  -- (g1.security_finding cascades from security_rule, so this gives transitive coverage)
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint c
    JOIN pg_class t ON t.oid = c.conrelid
    JOIN pg_namespace n ON n.oid = t.relnamespace
    WHERE n.nspname = 'g1' AND t.relname = 'security_rule'
      AND c.conname = 'fk_security_rule_tenant'
  ) THEN
    ALTER TABLE g1.security_rule
      ADD CONSTRAINT fk_security_rule_tenant
      FOREIGN KEY (tenant_id) REFERENCES g1.tenants(tenant_id)
      ON DELETE RESTRICT;
  END IF;

  -- g1.sla_breach — historical breach records with no parent reference to tenants
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint c
    JOIN pg_class t ON t.oid = c.conrelid
    JOIN pg_namespace n ON n.oid = t.relnamespace
    WHERE n.nspname = 'g1' AND t.relname = 'sla_breach'
      AND c.conname = 'fk_sla_breach_tenant'
  ) THEN
    ALTER TABLE g1.sla_breach
      ADD CONSTRAINT fk_sla_breach_tenant
      FOREIGN KEY (tenant_id) REFERENCES g1.tenants(tenant_id)
      ON DELETE RESTRICT;
  END IF;

  -- g1.tenant_status_config — status page config (tenant_id is PK); CASCADE is correct
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint c
    JOIN pg_class t ON t.oid = c.conrelid
    JOIN pg_namespace n ON n.oid = t.relnamespace
    WHERE n.nspname = 'g1' AND t.relname = 'tenant_status_config'
      AND c.conname = 'fk_tenant_status_config_tenant'
  ) THEN
    ALTER TABLE g1.tenant_status_config
      ADD CONSTRAINT fk_tenant_status_config_tenant
      FOREIGN KEY (tenant_id) REFERENCES g1.tenants(tenant_id)
      ON DELETE CASCADE;
  END IF;

  -- g1.tv_device_config — TV dashboard config; parent is g1.principals which is
  -- cross-tenant (no tenant_id), so there is no transitive coverage here
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint c
    JOIN pg_class t ON t.oid = c.conrelid
    JOIN pg_namespace n ON n.oid = t.relnamespace
    WHERE n.nspname = 'g1' AND t.relname = 'tv_device_config'
      AND c.conname = 'fk_tv_device_config_tenant'
  ) THEN
    ALTER TABLE g1.tv_device_config
      ADD CONSTRAINT fk_tv_device_config_tenant
      FOREIGN KEY (tenant_id) REFERENCES g1.tenants(tenant_id)
      ON DELETE RESTRICT;
  END IF;

  -- g1.user_layout — UI layout preferences with no parent; CASCADE is correct
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint c
    JOIN pg_class t ON t.oid = c.conrelid
    JOIN pg_namespace n ON n.oid = t.relnamespace
    WHERE n.nspname = 'g1' AND t.relname = 'user_layout'
      AND c.conname = 'fk_user_layout_tenant'
  ) THEN
    ALTER TABLE g1.user_layout
      ADD CONSTRAINT fk_user_layout_tenant
      FOREIGN KEY (tenant_id) REFERENCES g1.tenants(tenant_id)
      ON DELETE CASCADE;
  END IF;

END $$;

COMMIT;
