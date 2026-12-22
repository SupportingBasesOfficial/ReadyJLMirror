-- Allow jlmirror_owner (used by CI and superuser connections) to SET ROLE
-- to jlmirror_g25_onboarding_app_invoker so the onboarding endpoint works
-- regardless of which DB user the connection pool uses.
-- Also grant schema USAGE so the role can reach g1.g25_register_tenant.
BEGIN;
GRANT jlmirror_g25_onboarding_app_invoker TO jlmirror_owner;
GRANT USAGE ON SCHEMA g1 TO jlmirror_g25_onboarding_app_invoker;
COMMIT;
