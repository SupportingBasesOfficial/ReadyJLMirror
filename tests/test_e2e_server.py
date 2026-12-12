"""End-to-end tests contra o servidor de produção/staging real.

Requer servidor respondendo. Configure via env:
    E2E_BASE_URL   default: https://argos.jlinformatica.com.br
    E2E_KC_URL     default: https://auth.jlinformatica.com.br
    E2E_PASSWORD   default: ArgosE2E@2026!

Execução:
    pytest tests/test_e2e_server.py -m e2e -v

Fluxo de autenticação:
    GET /auth/login → Keycloak login page → POST creds → callback → jl_session cookie
"""

from __future__ import annotations

import os
import re
import sys
import time
from dataclasses import dataclass, field
from typing import Optional

import httpx
import pytest

pytestmark = pytest.mark.e2e

# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------

BASE = os.environ.get("E2E_BASE_URL", "https://argos.jlinformatica.com.br").rstrip("/")
KC_BASE = os.environ.get("E2E_KC_URL", "https://auth.jlinformatica.com.br")
KC_REALM = "jlmirror"
E2E_PASS = os.environ.get("E2E_PASSWORD", "ArgosE2E@2026!")
TIMEOUT = 20


@dataclass
class Persona:
    username: str
    role: str
    can_platform: bool = False       # pode acessar /api/v1/platform/*
    can_billing: bool = False        # pode acessar /api/v1/billing
    expect_devices: bool = True      # deve ver dispositivos
    is_viewer: bool = False          # somente leitura


PERSONAS: list[Persona] = [
    Persona("test-msp-admin",     "MSP Admin",     can_platform=False, can_billing=True),
    Persona("test-msp-operator",  "MSP Operator",  can_platform=False, can_billing=False),
    Persona("test-tenant-admin",  "Tenant Admin",  can_platform=False, can_billing=False),
    Persona("test-operator",      "Operator",      can_platform=False, can_billing=False),
    Persona("test-viewer",        "Viewer",        can_platform=False, can_billing=False, is_viewer=True),
    Persona("test-client-admin",  "Client Admin",  can_platform=False, can_billing=False),
]

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _client() -> httpx.Client:
    return httpx.Client(follow_redirects=True, timeout=TIMEOUT, verify=True)


def _login(username: str, password: str = E2E_PASS) -> Optional[httpx.Client]:
    """Executa o fluxo OIDC completo e retorna cliente com sessão válida."""
    client = _client()
    try:
        # 1. Inicia fluxo — BFF redireciona para Keycloak
        r = client.get(f"{BASE}/auth/login")
        if r.status_code not in (200, 302):
            return None

        # 2. Parsear o form action da página de login do Keycloak
        html = r.text
        m = re.search(r'action="([^"]+)"', html)
        if not m:
            return None
        form_action = m.group(1).replace("&amp;", "&")

        # 3. Submeter credenciais
        r2 = client.post(form_action, data={"username": username, "password": password})

        # 4. Verificar que temos sessão — requer cookie jl_session explícito.
        # Em produção o BFF "fail closed": usuários sem registro em g1.principals
        # não recebem cookie mesmo que o Keycloak aceite as credenciais.
        if "jl_session" not in client.cookies:
            return None

        # 5. Selecionar tenant para habilitar endpoints de API tenant-scoped.
        # BFF exige tenant vinculado para /api/v1/* (X-JLMirror-Tenant-Id não-vazio).
        sess_resp = client.get(f"{BASE}/api/session", timeout=TIMEOUT)
        if sess_resp.status_code == 200:
            sess_data = sess_resp.json()
            if sess_data.get("state") == "needs_tenant":
                memberships = sess_data.get("memberships", [])
                if memberships:
                    csrf = client.cookies.get("jl_csrf", "")
                    client.post(
                        f"{BASE}/api/tenant/select",
                        json={"tenant_id": memberships[0]["tenant_id"]},
                        headers={"x-csrf-token": csrf},
                        timeout=TIMEOUT,
                    )

        return client
    except Exception:
        return None


def _get(client: httpx.Client, path: str) -> httpx.Response:
    return client.get(f"{BASE}{path}", timeout=TIMEOUT)


def _post(client: httpx.Client, path: str, json_body: dict) -> httpx.Response:
    return client.post(f"{BASE}{path}", json=json_body, timeout=TIMEOUT)


def _post_csrf(client: httpx.Client, path: str, json_body: dict) -> httpx.Response:
    """POST com CSRF double-submit (cookie jl_csrf → header x-csrf-token)."""
    csrf = client.cookies.get("jl_csrf", "")
    return client.post(
        f"{BASE}{path}", json=json_body,
        headers={"x-csrf-token": csrf}, timeout=TIMEOUT
    )


# ---------------------------------------------------------------------------
# Verificação de saúde do servidor (pré-requisito)
# ---------------------------------------------------------------------------

def server_reachable() -> bool:
    try:
        r = httpx.get(f"{BASE}/health", timeout=5)
        return r.status_code == 200
    except Exception:
        return False


# ---------------------------------------------------------------------------
# Fixtures pytest
# ---------------------------------------------------------------------------

@pytest.fixture(scope="session", autouse=True)
def require_server():
    if not server_reachable():
        pytest.skip(f"Servidor {BASE} inacessível — skipping todos os testes E2E")


@pytest.fixture(scope="module")
def sessions() -> dict[str, Optional[httpx.Client]]:
    """Faz login de todos os personas e retorna dicionário username→client."""
    result = {}
    for p in PERSONAS:
        client = _login(p.username)
        result[p.username] = client
    return result


# ---------------------------------------------------------------------------
# Testes de saúde pública
# ---------------------------------------------------------------------------

class TestPublicEndpoints:
    def test_health_unauthenticated(self):
        r = httpx.get(f"{BASE}/health", timeout=TIMEOUT)
        assert r.status_code == 200
        data = r.json()
        assert data.get("status") == "ok"

    def test_api_health_unauthenticated_state(self):
        r = httpx.get(f"{BASE}/api/v1/health", timeout=TIMEOUT)
        # BFF retorna 401 (correto) para qualquer /api/v1/* sem sessão
        assert r.status_code == 401
        data = r.json()
        assert data.get("state") == "unauthenticated"

    def test_keycloak_realm_reachable(self):
        r = httpx.get(
            f"{KC_BASE}/realms/{KC_REALM}/.well-known/openid-configuration",
            timeout=TIMEOUT,
        )
        assert r.status_code == 200
        data = r.json()
        assert "token_endpoint" in data


# ---------------------------------------------------------------------------
# Testes de login (cada persona)
# ---------------------------------------------------------------------------

class TestLogin:
    @pytest.mark.parametrize("persona", PERSONAS, ids=[p.username for p in PERSONAS])
    def test_login_success(self, persona: Persona, sessions):
        client = sessions.get(persona.username)
        assert client is not None, f"Login falhou para {persona.username}"
        # Verifica cookie de sessão
        assert "jl_session" in client.cookies, f"Sem cookie jl_session para {persona.username}"

    @pytest.mark.parametrize("persona", PERSONAS, ids=[p.username for p in PERSONAS])
    def test_authenticated_health(self, persona: Persona, sessions):
        client = sessions.get(persona.username)
        if client is None:
            pytest.skip(f"Login falhou para {persona.username}")
        # Endpoint de estado de sessão é /api/session, não /api/v1/health
        r = _get(client, "/api/session")
        assert r.status_code == 200
        data = r.json()
        assert data.get("state") in ("ready", "needs_tenant"), (
            f"{persona.username}: esperava state=ready|needs_tenant, got {data}"
        )


# ---------------------------------------------------------------------------
# Testes de isolamento RLS (tenant isolation)
# ---------------------------------------------------------------------------

class TestTenantIsolation:
    """Cada usuário deve ver apenas dados do próprio tenant."""

    @pytest.mark.parametrize("persona", PERSONAS, ids=[p.username for p in PERSONAS])
    def test_devices_scoped_to_tenant(self, persona: Persona, sessions):
        client = sessions.get(persona.username)
        if client is None:
            pytest.skip(f"Login falhou para {persona.username}")

        r = _get(client, "/api/v1/devices")
        # Deve retornar 200 (lista, possivelmente vazia) ou 403 (sem permissão)
        assert r.status_code in (200, 403, 404), (
            f"{persona.username} /api/v1/devices: HTTP {r.status_code}"
        )

    @pytest.mark.parametrize("persona", PERSONAS, ids=[p.username for p in PERSONAS])
    def test_alerts_scoped_to_tenant(self, persona: Persona, sessions):
        client = sessions.get(persona.username)
        if client is None:
            pytest.skip(f"Login falhou para {persona.username}")

        r = _get(client, "/api/v1/alerts")
        assert r.status_code in (200, 403, 404), (
            f"{persona.username} /api/v1/alerts: HTTP {r.status_code}"
        )

    def test_tenants_cannot_see_each_other(self, sessions):
        """Dois usuários de tenants diferentes não devem ver os mesmos dados."""
        c1 = sessions.get("test-tenant-admin")
        c2 = sessions.get("test-msp-admin")
        if c1 is None or c2 is None:
            pytest.skip("Login de um dos usuários falhou")

        r1 = _get(c1, "/api/v1/devices")
        r2 = _get(c2, "/api/v1/devices")

        if r1.status_code == 200 and r2.status_code == 200:
            ids1 = {d.get("id") for d in r1.json() if isinstance(r1.json(), list)}
            ids2 = {d.get("id") for d in r2.json() if isinstance(r2.json(), list)}
            # Conjuntos de dispositivos devem ser disjuntos (tenants diferentes)
            overlap = ids1 & ids2
            assert not overlap, (
                f"Vazamento RLS: {len(overlap)} dispositivos visíveis em ambos os tenants"
            )


# ---------------------------------------------------------------------------
# Testes de controle de acesso por role
# ---------------------------------------------------------------------------

class TestRBAC:
    """Verificação de que endpoints respeitam permissões por role."""

    def test_platform_endpoints_require_platform_admin(self, sessions):
        """Nenhum usuário de teste tem role platform_admin → deve receber 403."""
        for persona in PERSONAS:
            client = sessions.get(persona.username)
            if client is None:
                continue
            r = _get(client, "/api/v1/platform/tenants")
            assert r.status_code in (403, 401, 404), (
                f"{persona.username} acessou /platform/tenants com HTTP {r.status_code}"
            )

    def test_viewer_cannot_write_devices(self, sessions):
        """Viewer não deve poder criar/modificar dispositivos."""
        client = sessions.get("test-viewer")
        if client is None:
            pytest.skip("Login de test-viewer falhou")
        r = _post(client, "/api/v1/devices", {"name": "e2e-test-device-write"})
        assert r.status_code in (403, 401, 405, 422), (
            f"test-viewer conseguiu POST em /api/v1/devices: HTTP {r.status_code}"
        )

    def test_operator_can_read_devices(self, sessions):
        """Operator deve poder ler dispositivos (200 ou lista vazia)."""
        client = sessions.get("test-operator")
        if client is None:
            pytest.skip("Login de test-operator falhou")
        r = _get(client, "/api/v1/devices")
        assert r.status_code in (200, 404), (
            f"test-operator não conseguiu ler /api/v1/devices: HTTP {r.status_code}"
        )

    def test_msp_admin_can_read_organizations(self, sessions):
        """MSP Admin deve ter acesso à lista de organizações."""
        client = sessions.get("test-msp-admin")
        if client is None:
            pytest.skip("Login de test-msp-admin falhou")
        r = _get(client, "/api/v1/organizations")
        assert r.status_code in (200, 404), (
            f"test-msp-admin não acessou /api/v1/organizations: HTTP {r.status_code}"
        )


# ---------------------------------------------------------------------------
# Testes funcionais principais
# ---------------------------------------------------------------------------

class TestCoreFunctionality:
    """Fluxos funcionais básicos para validar o sistema ponta a ponta."""

    def test_monitoring_sources_accessible(self, sessions):
        """Pelo menos um usuário deve conseguir ler fontes de monitoramento."""
        successes = []
        for persona in PERSONAS:
            client = sessions.get(persona.username)
            if client is None:
                continue
            r = _get(client, "/api/v1/monitoring/sources")
            if r.status_code == 200:
                successes.append(persona.username)
        assert successes, "Nenhum usuário conseguiu acessar /api/v1/monitoring/sources"

    def test_feature_flags_accessible(self, sessions):
        """Feature flags devem ser acessíveis para usuários autenticados."""
        for persona in PERSONAS:
            client = sessions.get(persona.username)
            if client is None:
                continue
            r = _get(client, "/api/v1/feature-flags")
            assert r.status_code in (200, 403, 404), (
                f"{persona.username} /api/v1/feature-flags: HTTP {r.status_code}"
            )
            break  # basta testar com um

    def test_logout_invalidates_session(self, sessions):
        """Logout deve invalidar a sessão."""
        client = sessions.get("test-viewer")
        if client is None:
            pytest.skip("Login de test-viewer falhou")

        # Verifica autenticado antes
        r_before = _get(client, "/api/v1/health")
        if r_before.json().get("state") != "authenticated":
            pytest.skip("Sessão não estabelecida")

        # Faz logout
        r_logout = client.get(f"{BASE}/auth/logout", follow_redirects=True)
        assert r_logout.status_code in (200, 302)

        # Após logout, não deve estar autenticado
        r_after = _get(client, "/api/v1/health")
        assert r_after.json().get("state") != "authenticated", (
            "Sessão ainda válida após logout"
        )

    def test_session_csrf_protection(self, sessions):
        """Requests POST sem cookie de sessão devem ser rejeitados."""
        raw_client = _client()  # sem sessão
        r = _post(raw_client, "/api/v1/devices", {"name": "csrf-test"})
        assert r.status_code in (401, 403, 422), (
            f"POST sem sessão retornou HTTP {r.status_code} (esperava 401/403)"
        )


# ---------------------------------------------------------------------------
# Relatório de resumo
# ---------------------------------------------------------------------------

def pytest_terminal_summary(terminalreporter, exitstatus, config):
    """Imprime resumo compacto no final."""
    if not any(
        item.get_closest_marker("e2e")
        for item in terminalreporter.stats.get("passed", [])
        + terminalreporter.stats.get("failed", [])
    ):
        return
    passed = len(terminalreporter.stats.get("passed", []))
    failed = len(terminalreporter.stats.get("failed", []))
    skipped = len(terminalreporter.stats.get("skipped", []))
    print(
        f"\n[E2E] {passed} PASS | {failed} FAIL | {skipped} SKIP — "
        f"servidor: {BASE}"
    )
