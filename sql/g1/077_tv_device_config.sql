-- G13 TV Mode: configuração persistente por dispositivo display_principal.
-- Isolamento por tenant via RLS (FORCE para cobrir o owner jlmirror_app).

CREATE TABLE IF NOT EXISTS g1.tv_device_config (
    principal_id  TEXT PRIMARY KEY REFERENCES g1.principals(principal_id),
    tenant_id     TEXT NOT NULL,
    label         TEXT,
    brightness    INTEGER NOT NULL DEFAULT 100 CHECK (brightness BETWEEN 0 AND 100),
    theme         TEXT NOT NULL DEFAULT 'dark' CHECK (theme IN ('light', 'dark', 'auto')),
    rotation      INTEGER NOT NULL DEFAULT 0 CHECK (rotation IN (0, 90, 180, 270)),
    default_view  TEXT NOT NULL DEFAULT 'dashboard',
    updated_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_tv_device_config_tenant
    ON g1.tv_device_config (tenant_id);

ALTER TABLE g1.tv_device_config ENABLE ROW LEVEL SECURITY;
ALTER TABLE g1.tv_device_config FORCE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS tv_device_config_tenant ON g1.tv_device_config;
CREATE POLICY tv_device_config_tenant ON g1.tv_device_config
    USING (tenant_id = current_setting('jlmirror.tenant_id', true));

GRANT SELECT, INSERT, UPDATE ON g1.tv_device_config TO jlmirror_app;
GRANT SELECT ON g1.tv_device_config TO jlmirror_owner;
