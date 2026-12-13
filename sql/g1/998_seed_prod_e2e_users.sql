-- Provisionamento dos usuários E2E de produção no banco JLMirror.
-- Estes usuários existem no Keycloak (realm: jlmirror) mas não tinham
-- registros em g1.principals — o BFF "fail closed" em produção para
-- subjects desconhecidos.
--
-- NOTA HISTÓRICA (2026-12-13): Este arquivo foi escrito assumindo que os
-- principals seriam criados com IDs `principal.prod-e2e-*`. Na prática,
-- o seed_test_users.sh foi executado antes em produção, criando os
-- principals com IDs `principal.test-*` (ex: principal.test-msp-admin).
-- Como os idp_subject_ref (UUIDs do Keycloak) já estavam vinculados a
-- esses IDs, o ON CONFLICT atualiza apenas display_name/email sem mudar
-- o principal_id — e os INSERTs em tenant_memberships com IDs prod-e2e-*
-- ficam órfãos. No ambiente de produção atual, esta migration foi
-- pulada (inserida em _migrations sem executar) em 2026-12-13.
-- O banco está correto com os IDs test-*.
--
-- Para novos ambientes: aplicar APENAS se os UUIDs do Keycloak não
-- existirem em g1.principals ainda.
--
-- Mapeamento de tenants:
--   test-msp-admin, test-msp-operator  → tenant:msp-alpha (MSP)
--   test-tenant-admin, test-operator,
--   test-viewer, test-client-admin     → tenant:a (cliente do MSP)
--
-- Keycloak issuer: https://auth.jlinformatica.com.br/realms/jlmirror

BEGIN;

-- ─── MSP Admin ───────────────────────────────────────────────────────────────
INSERT INTO g1.principals
    (principal_id, kind, credential_generation,
     idp_subject_ref, idp_issuer, display_name, email)
VALUES
    ('principal.prod-e2e-msp-admin', 'human_browser_session',
     'cred-gen-prod-e2e-msp-admin',
     'a97fd6b2-979c-4d4b-bc4a-0e18d6fd800e',
     'https://auth.jlinformatica.com.br/realms/jlmirror',
     'MSP Admin', 'test-msp-admin@argos.test')
ON CONFLICT (idp_subject_ref) DO UPDATE
    SET display_name = EXCLUDED.display_name,
        email        = EXCLUDED.email;

INSERT INTO g1.tenant_memberships (membership_id, tenant_id, principal_id, role)
VALUES ('mem-prod-e2e-msp-admin', 'tenant:msp-alpha',
        'principal.prod-e2e-msp-admin', 'admin')
ON CONFLICT (tenant_id, principal_id) DO NOTHING;

-- ─── MSP Operator ─────────────────────────────────────────────────────────────
INSERT INTO g1.principals
    (principal_id, kind, credential_generation,
     idp_subject_ref, idp_issuer, display_name, email)
VALUES
    ('principal.prod-e2e-msp-operator', 'human_browser_session',
     'cred-gen-prod-e2e-msp-operator',
     '35f90ab4-24b4-4997-a35f-8172e031e835',
     'https://auth.jlinformatica.com.br/realms/jlmirror',
     'MSP Operator', 'test-msp-operator@argos.test')
ON CONFLICT (idp_subject_ref) DO UPDATE
    SET display_name = EXCLUDED.display_name,
        email        = EXCLUDED.email;

INSERT INTO g1.tenant_memberships (membership_id, tenant_id, principal_id, role)
VALUES ('mem-prod-e2e-msp-operator', 'tenant:msp-alpha',
        'principal.prod-e2e-msp-operator', 'operator')
ON CONFLICT (tenant_id, principal_id) DO NOTHING;

-- ─── Tenant Admin ─────────────────────────────────────────────────────────────
INSERT INTO g1.principals
    (principal_id, kind, credential_generation,
     idp_subject_ref, idp_issuer, display_name, email)
VALUES
    ('principal.prod-e2e-tenant-admin', 'human_browser_session',
     'cred-gen-prod-e2e-tenant-admin',
     'f72bb76a-c911-4ae0-999a-c2fcc89ddc75',
     'https://auth.jlinformatica.com.br/realms/jlmirror',
     'Tenant Admin', 'test-tenant-admin@argos.test')
ON CONFLICT (idp_subject_ref) DO UPDATE
    SET display_name = EXCLUDED.display_name,
        email        = EXCLUDED.email;

INSERT INTO g1.tenant_memberships (membership_id, tenant_id, principal_id, role)
VALUES ('mem-prod-e2e-tenant-admin', 'tenant:a',
        'principal.prod-e2e-tenant-admin', 'admin')
ON CONFLICT (tenant_id, principal_id) DO NOTHING;

-- ─── Operator ─────────────────────────────────────────────────────────────────
INSERT INTO g1.principals
    (principal_id, kind, credential_generation,
     idp_subject_ref, idp_issuer, display_name, email)
VALUES
    ('principal.prod-e2e-operator', 'human_browser_session',
     'cred-gen-prod-e2e-operator',
     '9f4ec18c-a36c-481a-949f-17ceef0cf35a',
     'https://auth.jlinformatica.com.br/realms/jlmirror',
     'Operator', 'test-operator@argos.test')
ON CONFLICT (idp_subject_ref) DO UPDATE
    SET display_name = EXCLUDED.display_name,
        email        = EXCLUDED.email;

INSERT INTO g1.tenant_memberships (membership_id, tenant_id, principal_id, role)
VALUES ('mem-prod-e2e-operator', 'tenant:a',
        'principal.prod-e2e-operator', 'operator')
ON CONFLICT (tenant_id, principal_id) DO NOTHING;

-- ─── Viewer ───────────────────────────────────────────────────────────────────
INSERT INTO g1.principals
    (principal_id, kind, credential_generation,
     idp_subject_ref, idp_issuer, display_name, email)
VALUES
    ('principal.prod-e2e-viewer', 'human_browser_session',
     'cred-gen-prod-e2e-viewer',
     'c3c75958-f475-40ff-a01b-43e871aacb3b',
     'https://auth.jlinformatica.com.br/realms/jlmirror',
     'Viewer', 'test-viewer@argos.test')
ON CONFLICT (idp_subject_ref) DO UPDATE
    SET display_name = EXCLUDED.display_name,
        email        = EXCLUDED.email;

INSERT INTO g1.tenant_memberships (membership_id, tenant_id, principal_id, role)
VALUES ('mem-prod-e2e-viewer', 'tenant:a',
        'principal.prod-e2e-viewer', 'viewer')
ON CONFLICT (tenant_id, principal_id) DO NOTHING;

-- ─── Client Admin ─────────────────────────────────────────────────────────────
INSERT INTO g1.principals
    (principal_id, kind, credential_generation,
     idp_subject_ref, idp_issuer, display_name, email)
VALUES
    ('principal.prod-e2e-client-admin', 'human_browser_session',
     'cred-gen-prod-e2e-client-admin',
     'e5291a00-b2e2-4423-b3c8-387a5b84b6f3',
     'https://auth.jlinformatica.com.br/realms/jlmirror',
     'Client Admin', 'test-client-admin@argos.test')
ON CONFLICT (idp_subject_ref) DO UPDATE
    SET display_name = EXCLUDED.display_name,
        email        = EXCLUDED.email;

INSERT INTO g1.tenant_memberships (membership_id, tenant_id, principal_id, role)
VALUES ('mem-prod-e2e-client-admin', 'tenant:a',
        'principal.prod-e2e-client-admin', 'admin')
ON CONFLICT (tenant_id, principal_id) DO NOTHING;

-- ─── Verificação ──────────────────────────────────────────────────────────────
-- Após aplicar, confirme com:
--   SELECT p.principal_id, p.display_name, m.tenant_id, m.role
--     FROM g1.principals p
--     JOIN g1.tenant_memberships m USING (principal_id)
--    WHERE p.principal_id LIKE 'principal.prod-e2e-%'
--    ORDER BY m.tenant_id, m.role;

COMMIT;
