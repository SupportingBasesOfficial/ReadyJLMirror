-- Data retention grants — allow the worker role to purge old operational data.
-- audit.audit_event has DELETE revoked from app roles (accountability evidence),
-- so we use a SECURITY DEFINER function owned by jlmirror_owner.

BEGIN;

-- Operational automation history: workers may delete old runs.
GRANT DELETE ON g1.automation_run TO jlmirror_app;
GRANT DELETE ON g1.automation_run TO jlmirror_worker;

-- Privileged purge helper for audit events.
-- Runs as jlmirror_owner (table owner), callable by app/worker roles.
CREATE OR REPLACE FUNCTION g1.purge_expired_audit_events(
    p_tenant_id TEXT,
    p_days      INTEGER,
    p_batch     INTEGER DEFAULT 1000
) RETURNS INTEGER
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = audit, g1, pg_catalog
AS $$
DECLARE
    deleted INTEGER;
BEGIN
    WITH to_delete AS (
        SELECT audit_event_id
          FROM audit.audit_event
         WHERE tenant_id = p_tenant_id
           AND occurred_at < now() - make_interval(days => p_days)
         LIMIT p_batch
    )
    DELETE FROM audit.audit_event
     WHERE tenant_id = p_tenant_id
       AND audit_event_id IN (SELECT audit_event_id FROM to_delete);

    GET DIAGNOSTICS deleted = ROW_COUNT;
    RETURN deleted;
END;
$$;

GRANT EXECUTE ON FUNCTION g1.purge_expired_audit_events(TEXT, INTEGER, INTEGER)
    TO jlmirror_app;
GRANT EXECUTE ON FUNCTION g1.purge_expired_audit_events(TEXT, INTEGER, INTEGER)
    TO jlmirror_worker;

COMMIT;
