-- 068_assets.sql

CREATE TABLE IF NOT EXISTS g1.asset (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    tenant_id       TEXT NOT NULL REFERENCES g1.tenants(tenant_id) ON DELETE CASCADE,
    name            TEXT NOT NULL,
    asset_type      TEXT NOT NULL
                        CHECK (asset_type IN ('hardware', 'software', 'license')),
    category        TEXT,
    status          TEXT NOT NULL DEFAULT 'active'
                        CHECK (status IN ('active', 'inactive', 'retired', 'disposed')),
    -- hardware
    manufacturer    TEXT,
    model           TEXT,
    serial_number   TEXT,
    location        TEXT,
    purchase_date   DATE,
    warranty_expiry DATE,
    -- software
    version         TEXT,
    installed_on    TEXT,
    -- license
    vendor          TEXT,
    license_key     TEXT,
    seats_total     INT,
    seats_used      INT,
    expiry_date     DATE,
    -- common
    assigned_to     TEXT,
    tags            TEXT[] NOT NULL DEFAULT '{}',
    notes           TEXT,
    metadata        JSONB NOT NULL DEFAULT '{}',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX IF NOT EXISTS asset_tenant_serial ON g1.asset (tenant_id, serial_number)
    WHERE serial_number IS NOT NULL;
CREATE INDEX IF NOT EXISTS asset_tenant_type ON g1.asset (tenant_id, asset_type);
CREATE INDEX IF NOT EXISTS asset_tenant_status ON g1.asset (tenant_id, status);
CREATE INDEX IF NOT EXISTS asset_tenant_expiry ON g1.asset (tenant_id, expiry_date)
    WHERE expiry_date IS NOT NULL;
CREATE INDEX IF NOT EXISTS asset_tenant_time ON g1.asset (tenant_id, created_at DESC);

GRANT SELECT, INSERT, UPDATE, DELETE ON g1.asset TO jlmirror_app;
