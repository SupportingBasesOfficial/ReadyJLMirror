-- G15: Add Stripe-specific columns to billing tables.
-- Idempotent — uses IF NOT EXISTS / ADD COLUMN IF NOT EXISTS.

BEGIN;

-- Stripe customer and invoice references on billing_invoice
ALTER TABLE g1.billing_invoice
    ADD COLUMN IF NOT EXISTS stripe_customer_id  TEXT,
    ADD COLUMN IF NOT EXISTS stripe_invoice_id   TEXT,
    ADD COLUMN IF NOT EXISTS stripe_subscription_id TEXT;

CREATE INDEX IF NOT EXISTS idx_billing_invoice_stripe_customer
    ON g1.billing_invoice (stripe_customer_id)
    WHERE stripe_customer_id IS NOT NULL;

CREATE INDEX IF NOT EXISTS idx_billing_invoice_stripe_invoice
    ON g1.billing_invoice (stripe_invoice_id)
    WHERE stripe_invoice_id IS NOT NULL;

-- Stripe customer + subscription references on tenants (denormalized for fast lookup)
ALTER TABLE g1.tenants
    ADD COLUMN IF NOT EXISTS stripe_customer_id    TEXT,
    ADD COLUMN IF NOT EXISTS stripe_subscription_id TEXT;

CREATE INDEX IF NOT EXISTS idx_tenants_stripe_customer
    ON g1.tenants (stripe_customer_id)
    WHERE stripe_customer_id IS NOT NULL;

COMMIT;
