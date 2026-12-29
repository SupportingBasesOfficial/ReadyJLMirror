-- Migration 105 (ex-097): performance indexes for router query patterns
-- Identified by auditing 12 routers: assets, patches, webhooks, data_transfer,
-- chatops, backup, contracts, capacity, discovery, firewall, logs, marketplace.
-- Patches/webhooks/logs/firewall/marketplace/contracts: indexes already adequate.

BEGIN;

-- ── capacity ────────────────────────────────────────────────────────────────
-- forecast and trend queries filter on (tenant_id, resource_id, metric_name)
-- and order by sampled_at. Existing indexes cover pairs but not the triple.
CREATE INDEX IF NOT EXISTS idx_capacity_metric_resource_metric_time
    ON g1.capacity_metric (tenant_id, resource_id, metric_name, sampled_at DESC);

-- ── data_transfer ───────────────────────────────────────────────────────────
-- list_exports and list_imports filter by entity_type; no index existed.
CREATE INDEX IF NOT EXISTS idx_export_job_tenant_entity
    ON g1.export_job (tenant_id, entity_type);

CREATE INDEX IF NOT EXISTS idx_import_job_tenant_entity
    ON g1.import_job (tenant_id, entity_type);

-- ── chatops ─────────────────────────────────────────────────────────────────
-- list_messages filters by status; inbound_webhook filters by platform+status.
CREATE INDEX IF NOT EXISTS idx_chatops_msg_tenant_status
    ON g1.chatops_outbound_message (tenant_id, status);

CREATE INDEX IF NOT EXISTS idx_chatops_workspace_tenant_platform_status
    ON g1.chatops_workspace (tenant_id, platform, status);

-- ── assets ──────────────────────────────────────────────────────────────────
-- list_assets filters by category; no index existed.
CREATE INDEX IF NOT EXISTS idx_asset_tenant_category
    ON g1.asset (tenant_id, category)
    WHERE category IS NOT NULL;

-- ── discovery ───────────────────────────────────────────────────────────────
-- list_results filters by device_type; stats queries filter is_new and
-- imported_to_inventory as booleans — partial indexes are most selective.
CREATE INDEX IF NOT EXISTS idx_discovery_result_tenant_device_type
    ON g1.discovery_result (tenant_id, device_type)
    WHERE device_type IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_discovery_result_tenant_new
    ON g1.discovery_result (tenant_id)
    WHERE is_new = TRUE;

CREATE INDEX IF NOT EXISTS idx_discovery_result_tenant_pending_import
    ON g1.discovery_result (tenant_id)
    WHERE imported_to_inventory = FALSE;

-- ── backup ──────────────────────────────────────────────────────────────────
-- backup_stats aggregates filter snapshots by status='pending'.
CREATE INDEX IF NOT EXISTS idx_backup_snapshot_tenant_status
    ON g1.backup_snapshot (tenant_id, status);

COMMIT;
