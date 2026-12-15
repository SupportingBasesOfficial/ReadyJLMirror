-- Fix: data_retention worker precisa de SELECT em plan_quotas para verificar
-- limites de retenção por plano. A tabela foi criada em 044_g13_plan_catalog.sql
-- com GRANT apenas para jlmirror_app; o worker ficou sem acesso.

BEGIN;

GRANT SELECT ON g1.plan_quotas TO jlmirror_worker;

COMMIT;
