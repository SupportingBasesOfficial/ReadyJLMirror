-- Usuários de teste para produção — requerem Keycloak real (OIDC).
-- NÃO usa dev-issuer. Execute APÓS criar os usuários no Keycloak via seed_test_users.sh.
--
-- Script de criação Keycloak: scripts/seed_test_users.sh
-- Senha: Argos@Test123
--
-- MAPA DE ACESSO:
--  Username             | Email                           | Tenant         | Role
--  ---------------------|----------------------------------|----------------|----------
--  test-msp-admin       | test-msp-admin@argos.test       | msp-alpha      | admin
--  test-msp-operator    | test-msp-operator@argos.test    | msp-alpha      | operator (+delegated tenant:a)
--  test-tenant-admin    | test-tenant-admin@argos.test    | dev            | admin
--  test-operator        | test-operator@argos.test        | dev            | operator
--  test-viewer          | test-viewer@argos.test          | dev            | viewer
--  test-client-admin    | test-client-admin@argos.test    | tenant:a       | admin
--
-- Nota: idp_subject_ref = UUID do Keycloak — valores dependem do ambiente.
-- Use seed_test_users.sh para criar Keycloak + DB de forma idempotente.
--
-- Este arquivo documenta a estrutura; para apply use o script shell.

-- Delegated grant: test-msp-operator pode acessar tenant:a via org:msp-alpha
INSERT INTO g1.delegated_grants
    (grant_id, source_organization_id, target_tenant_id,
     principal_id, permissions, state, granted_by)
VALUES
    ('grant-test-msp-op-a', 'org:msp-alpha', 'tenant:a',
     'principal.test-msp-operator',
     ARRAY['tenant:read','monitoring:read','monitoring:operate',
           'alerting:read','alerting:operate','observability:read'],
     'active', 'seed-test')
ON CONFLICT DO NOTHING;
