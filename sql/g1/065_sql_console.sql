-- 065_sql_console.sql

CREATE TABLE IF NOT EXISTS g1.sql_console_history (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id       TEXT NOT NULL REFERENCES g1.tenants(tenant_id) ON DELETE CASCADE,
    query_text      TEXT NOT NULL,
    status          TEXT NOT NULL DEFAULT 'completed' CHECK (status IN ('completed', 'failed')),
    duration_ms     INTEGER,
    row_count       INTEGER,
    error_message   TEXT,
    executed_by     TEXT,
    executed_at     TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS sql_console_history_tenant_time ON g1.sql_console_history (tenant_id, executed_at DESC);
CREATE INDEX IF NOT EXISTS sql_console_history_executed_by ON g1.sql_console_history (executed_by);

GRANT SELECT, INSERT ON g1.sql_console_history TO jlmirror_app;
