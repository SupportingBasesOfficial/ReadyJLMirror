-- G2: Per-user preferences. Timezone and date_format override the tenant default
-- when set. NULL means "follow tenant setting".

BEGIN;

CREATE TABLE IF NOT EXISTS g1.user_preferences (
    tenant_id    TEXT        NOT NULL REFERENCES g1.tenants(tenant_id),
    principal_id TEXT        NOT NULL REFERENCES g1.principals(principal_id),
    timezone     TEXT,
    date_format  TEXT,
    updated_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT pk_user_preferences PRIMARY KEY (tenant_id, principal_id)
);

CREATE INDEX IF NOT EXISTS idx_user_prefs_principal
    ON g1.user_preferences (principal_id);

GRANT SELECT, INSERT, UPDATE ON g1.user_preferences TO jlmirror_app;

COMMENT ON TABLE g1.user_preferences IS
    'Per-user overrides for timezone and date_format. '
    'NULL = inherit from g1.tenant_settings.';

COMMIT;
