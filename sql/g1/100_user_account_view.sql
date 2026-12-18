-- g1.user_account: compatibility view over principals.
-- Routers use LEFT JOIN g1.user_account u ON u.id = <principal_id_col>
-- to enrich responses with full_name. Principals carry no display name
-- column; full_name is NULL until a richer profile table is added.

BEGIN;

CREATE OR REPLACE VIEW g1.user_account AS
SELECT
    principal_id  AS id,
    NULL::TEXT    AS full_name
FROM g1.principals;

GRANT SELECT ON g1.user_account TO jlmirror_app;
GRANT SELECT ON g1.user_account TO jlmirror_worker;
GRANT SELECT ON g1.user_account TO jlmirror_owner;

COMMIT;
