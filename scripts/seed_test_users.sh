#!/usr/bin/env bash
# Seed test users — roda no HOST, usa docker exec internamente
set -euo pipefail

KC_SERVER="http://localhost:8080"
KC_REALM="jlmirror"
KC_ADMIN="admin"
KC_PASS="M7UY_-hxEfpsR6kT9njmIzhOBk0N7E_Q"
TEST_PASS="Argos@Test123"
ISSUER="https://auth.jlinformatica.com.br/realms/jlmirror"

KCADM_CMD="docker exec argos-keycloak-1 /opt/keycloak/bin/kcadm.sh"

kcadm() {
  $KCADM_CMD "$@" --no-config --server "$KC_SERVER" --realm master \
    --user "$KC_ADMIN" --password "$KC_PASS"
}

psql_exec() {
  docker exec argos-db-1 psql -U jlmirror_owner -d jlmirror -c "$1"
}

get_kc_uuid() {
  local username="$1"
  kcadm get "users?username=${username}&exact=true" -r "$KC_REALM" --fields id 2>/dev/null \
    | grep '"id"' | awk -F'"' '{print $4}' | head -1
}

create_and_seed() {
  local username="$1" first="$2" last="$3" email="$4"
  local principal_id="$5" display="$6" tenant="$7" role="$8"

  echo "-> $username"

  # Create in Keycloak (idempotent)
  kcadm create users -r "$KC_REALM" \
    -s "username=$username" -s "firstName=$first" -s "lastName=$last" \
    -s "email=$email" -s "emailVerified=true" -s "enabled=true" 2>&1 | grep -v "^$" || true

  # Set password
  kcadm set-password -r "$KC_REALM" --username "$username" \
    --new-password "$TEST_PASS" 2>&1 | grep -v "^$" || true

  # Get UUID
  local kc_uuid
  kc_uuid=$(get_kc_uuid "$username")
  echo "   Keycloak UUID: $kc_uuid"

  if [ -z "$kc_uuid" ]; then
    echo "   ERRO: UUID não encontrado para $username"
    return 1
  fi

  local cred_gen="cred-test-${username}"
  local mem_id="mem-test-${username}-${tenant//:/}"

  # Provision in DB
  psql_exec "
    INSERT INTO g1.principals
      (principal_id, kind, credential_generation,
       idp_subject_ref, idp_issuer, active, display_name, email)
    VALUES
      ('${principal_id}', 'human_browser_session', '${cred_gen}',
       '${kc_uuid}', '${ISSUER}', TRUE, '${display}', '${email}')
    ON CONFLICT (principal_id) DO UPDATE SET
      idp_subject_ref = EXCLUDED.idp_subject_ref,
      idp_issuer = EXCLUDED.idp_issuer,
      active = TRUE;

    INSERT INTO g1.tenant_memberships
      (membership_id, tenant_id, principal_id, role, state)
    VALUES
      ('${mem_id}', '${tenant}', '${principal_id}', '${role}', 'active')
    ON CONFLICT DO NOTHING;
  " 2>&1
  echo "   DB: OK"
}

echo "=== Criando usuários de teste ==="
echo ""

create_and_seed "test-msp-admin" "MSP" "Admin" "test-msp-admin@argos.test" \
  "principal.test-msp-admin" "MSP Admin (Teste)" "tenant:msp-alpha" "admin"

create_and_seed "test-msp-operator" "MSP" "Operator" "test-msp-operator@argos.test" \
  "principal.test-msp-operator" "MSP Operator (Teste)" "tenant:msp-alpha" "operator"

# Delegated grant para msp-operator acessar tenant:a
docker exec argos-db-1 psql -U jlmirror_owner -d jlmirror -c "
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
" 2>&1

create_and_seed "test-tenant-admin" "Tenant" "Admin" "test-tenant-admin@argos.test" \
  "principal.test-tenant-admin" "Tenant Admin (Teste)" "tenant:dev" "admin"

create_and_seed "test-operator" "Test" "Operator" "test-operator@argos.test" \
  "principal.test-operator" "Operador (Teste)" "tenant:dev" "operator"

create_and_seed "test-viewer" "Test" "Viewer" "test-viewer@argos.test" \
  "principal.test-viewer" "Visualizador (Teste)" "tenant:dev" "viewer"

create_and_seed "test-client-admin" "Client" "Admin" "test-client-admin@argos.test" \
  "principal.test-client-admin" "Client Admin (Teste)" "tenant:a" "admin"

echo ""
echo "=== LOGINS DE TESTE PRONTOS ==="
echo "URL: https://argos.jlinformatica.com.br"
echo "Senha: $TEST_PASS"
echo ""
echo "Username             | Tenant       | Role"
echo "---------------------|--------------|-------"
echo "mauricio@jl...       | (platform)   | platform_admin"
echo "jean@jl...           | (platform)   | platform_admin"
echo "test-msp-admin       | msp-alpha    | admin"
echo "test-msp-operator    | msp-alpha    | operator (+delegated tenant:a)"
echo "test-tenant-admin    | dev          | admin"
echo "test-operator        | dev          | operator"
echo "test-viewer          | dev          | viewer"
echo "test-client-admin    | tenant:a     | admin"
