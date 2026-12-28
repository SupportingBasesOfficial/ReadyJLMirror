-- g10 functions are SECURITY DEFINER with OWNER jlmirror_g10_itsm_executor.
-- itsm.g10_create_incident reads g1.tenant_settings for the adapter ref.
-- The executor role needs USAGE on schema g1 and SELECT on that table.

BEGIN;

GRANT USAGE ON SCHEMA g1 TO jlmirror_g10_itsm_executor;
GRANT SELECT ON g1.tenant_settings TO jlmirror_g10_itsm_executor;

COMMIT;
