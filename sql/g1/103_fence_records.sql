-- Migration 095: Durable fence authority for g1.fence_records.
-- Implements FenceAuthorityPort from jlmirror_authority.fencing.
-- Provides cross-replica, crash-safe fence state via atomic CAS updates.
-- Used by shared/pg_auth.PgFenceStore in production deployments.

BEGIN;

CREATE TABLE IF NOT EXISTS g1.fence_records (
    fence_scope_id        TEXT PRIMARY KEY,
    current_fence_epoch   BIGINT NOT NULL CHECK (current_fence_epoch > 0),
    current_generation_id TEXT NOT NULL,
    authority_state       TEXT NOT NULL,
    updated_at            TIMESTAMPTZ NOT NULL DEFAULT now()
);

GRANT SELECT, INSERT, UPDATE ON g1.fence_records TO jlmirror_app;
GRANT SELECT ON g1.fence_records TO jlmirror_worker;

COMMIT;
