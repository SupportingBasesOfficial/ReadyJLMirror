-- G15: Billing provider configuration — platform-level (not tenant-scoped).
-- Stores Stripe integration settings; secret key and webhook secret are
-- stored as OpenBao KV key references (never raw secrets in this table).
-- Only one row exists (key = 'default'); UPSERT enforced by PRIMARY KEY.

BEGIN;

CREATE TABLE IF NOT EXISTS g1.billing_provider_config (
    config_key              TEXT PRIMARY KEY DEFAULT 'default',
    adapter                 TEXT NOT NULL DEFAULT 'stub'
                            CHECK (adapter IN ('stub', 'stripe')),

    -- Stripe — publishable key is safe to store plain; secret keys as refs
    stripe_pk               TEXT,                    -- pk_live_... / pk_test_...
    stripe_sk_ref           TEXT,                    -- OpenBao KV ref for sk_live/test
    stripe_wh_secret_ref    TEXT,                    -- OpenBao KV ref for whsec_...

    -- Billing settings
    billing_cycle           TEXT NOT NULL DEFAULT 'monthly'
                            CHECK (billing_cycle IN ('monthly', 'annual')),
    trial_days              INTEGER NOT NULL DEFAULT 0
                            CHECK (trial_days >= 0 AND trial_days <= 365),
    default_currency        TEXT NOT NULL DEFAULT 'BRL'
                            CHECK (default_currency IN ('BRL', 'USD', 'EUR')),

    -- Stripe Customer Portal — optional return URL after customer leaves portal
    portal_return_url       TEXT,

    updated_at              TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_by              TEXT
);

-- Seed the default row (stub adapter; Stripe not configured yet)
INSERT INTO g1.billing_provider_config (config_key)
VALUES ('default')
ON CONFLICT (config_key) DO NOTHING;

GRANT SELECT, INSERT, UPDATE ON g1.billing_provider_config TO jlmirror_app;

COMMIT;
