-- Idempotency guard for sync usage metering.
--
-- Workers use ON CONFLICT DO NOTHING on the snapshot evidence INSERT
-- to survive crash-and-retry. Without a matching guard here, a retry
-- that happens after record_sync_usage committed but before the
-- op-state UPDATE committed would double-bill the tenant.
--
-- Fix: store the sync_operation_id on each usage record and enforce
-- one meter record per (tenant, sync_op, meter) via a partial unique
-- index (NULL sync_operation_id rows are exempt — reserved for
-- future non-sync meters).

BEGIN;

ALTER TABLE g1.usage_meters
  ADD COLUMN IF NOT EXISTS sync_operation_id TEXT
    REFERENCES monitoring.monitoring_sync_operation (monitoring_sync_operation_id)
    ON DELETE SET NULL;

-- Partial unique index: one billing record per (tenant, sync op, meter kind).
-- Rows where sync_operation_id IS NULL are intentionally not covered.
CREATE UNIQUE INDEX IF NOT EXISTS uq_usage_meters_sync_op
  ON g1.usage_meters (tenant_id, sync_operation_id, meter)
  WHERE sync_operation_id IS NOT NULL;

COMMIT;
