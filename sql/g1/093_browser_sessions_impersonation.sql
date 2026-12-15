-- migration 093: impersonation support for platform admins
-- Adds nullable columns to track active impersonation on a browser session.
-- When set, the BFF proxy substitutes these IDs in signed context headers
-- and enforces read-only (GET/HEAD only) for the duration.

BEGIN;

ALTER TABLE g1.browser_sessions
    ADD COLUMN IF NOT EXISTS impersonation_principal_id TEXT
        REFERENCES g1.principals(principal_id),
    ADD COLUMN IF NOT EXISTS impersonation_tenant_id    TEXT;

COMMIT;
