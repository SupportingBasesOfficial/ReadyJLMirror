-- Idempotency guard for sync usage metering.
--
-- Workers use ON CONFLICT DO NOTHING on snapshot evidence INSERT to survive
-- crash-and-retry. Without a matching guard here, a retry that happens after
-- record_sync_usage committed but before the op-state UPDATE committed would
-- double-bill the tenant.
--
-- Design: sync_operation_id is stored as plain TEXT (no FK) so billing records
-- survive even when monitoring ops are pruned by data retention. The partial
-- unique index enforces one meter row per (tenant, sync_op, meter kind);
-- rows with sync_operation_id IS NULL are intentionally not covered, leaving
-- room for future non-sync meter kinds.

BEGIN;

ALTER TABLE g1.usage_meters
  ADD COLUMN IF NOT EXISTS sync_operation_id TEXT;

CREATE UNIQUE INDEX IF NOT EXISTS uq_usage_meters_sync_op
  ON g1.usage_meters (tenant_id, sync_operation_id, meter)
  WHERE sync_operation_id IS NOT NULL;

COMMIT;
