"""Bloco 7 — integration tests for routers sem cobertura prévia.

Covers: logs, security_audit, human_ops (alerting operations).

Requires PostgreSQL with G1 schema applied.
Tests skip gracefully when DB is unreachable.
"""

from __future__ import annotations

import asyncio
import os
import sys
import uuid
from unittest.mock import AsyncMock, patch

import psycopg
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

os.environ.setdefault("APP_ENVIRONMENT", "development")
os.environ.setdefault("DEV_AUTH_BYPASS", "true")
os.environ.setdefault("VAPID_PRIVATE_KEY", "test-vapid-private-key")
os.environ.setdefault("VAPID_PUBLIC_KEY", "test-vapid-public-key")
os.environ.setdefault("VAPID_CLAIMS_SUB", "mailto:test@test.com")

pytestmark = [pytest.mark.integration, pytest.mark.asyncio(loop_scope="module")]

_TENANT_CTX = {
    "principal_id": "principal.e2e-dev-bloco7",
    "session_digest": "test-digest-bloco7",
    "session_generation": "gen-test-bloco7",
    "tenant_id": "tenant:dev",
    "role": "admin",
    "correlation_id": None,
}


@pytest.fixture(scope="module")
def event_loop_policy():
    if sys.platform == "win32":
        return asyncio.WindowsSelectorEventLoopPolicy()
    return asyncio.DefaultEventLoopPolicy()


@pytest.fixture(scope="module")
def event_loop(event_loop_policy):
    loop = event_loop_policy.new_event_loop()
    yield loop
    pending = [t for t in asyncio.all_tasks(loop) if not t.done()]
    if pending:
        for t in pending:
            t.cancel()
        try:
            loop.run_until_complete(
                asyncio.wait_for(
                    asyncio.gather(*pending, return_exceptions=True),
                    timeout=10.0,
                )
            )
        except (asyncio.TimeoutError, Exception):
            pass
    loop.close()


@pytest.fixture(scope="module")
def db_available():
    from shared.config import settings

    try:
        with psycopg.connect(settings.db_dsn, connect_timeout=3) as conn:
            conn.execute("SELECT 1 FROM g1.tenants LIMIT 1")
    except Exception:
        pytest.skip("PostgreSQL with G1 schema is not reachable")
    return True


@pytest_asyncio.fixture(scope="module")
async def pool(db_available):
    from shared.db import close_pool, db_connection, init_pool

    await init_pool()
    async with db_connection() as conn:
        await conn.execute(
            """
            INSERT INTO g1.principals
                (principal_id, kind, credential_generation)
            VALUES ('principal.e2e-dev-bloco7', 'human_browser_session', 'gen-e2e-bloco7')
            ON CONFLICT (principal_id) DO NOTHING
            """
        )
        await conn.execute(
            """
            INSERT INTO g1.tenant_memberships
                (membership_id, tenant_id, principal_id, role, state)
            VALUES ('mem-e2e-bloco7-admin', 'tenant:dev', 'principal.e2e-dev-bloco7', 'admin', 'active')
            ON CONFLICT (tenant_id, principal_id) DO NOTHING
            """
        )
        await conn.commit()
    yield
    await close_pool()


@pytest_asyncio.fixture(scope="module")
async def api_client(pool):
    import api.main

    with patch("api.main._verify_bff_context", return_value=_TENANT_CTX), \
         patch("api.main._session_current", new=AsyncMock(return_value=True)):
        async with AsyncClient(
            transport=ASGITransport(app=api.main.app), base_url="http://test"
        ) as client:
            yield client


# ===========================================================================
# logs  — /api/v1/logs
# ===========================================================================

async def test_logs_list_ok(api_client):
    r = await api_client.get("/api/v1/logs")
    assert r.status_code == 200
    assert isinstance(r.json(), list)


async def test_logs_ingest_single(api_client):
    r = await api_client.post(
        "/api/v1/logs",
        json={
            "level": "INFO",
            "message": f"test log {uuid.uuid4().hex[:8]}",
            "source": "bloco7-test",
        },
    )
    assert r.status_code == 201
    data = r.json()
    assert "log_id" in data


async def test_logs_ingest_batch(api_client):
    entries = [
        {"level": "INFO", "message": f"batch-{i}", "source": "bloco7-batch"}
        for i in range(3)
    ]
    r = await api_client.post("/api/v1/logs/batch", json={"entries": entries})
    assert r.status_code == 201
    data = r.json()
    assert data.get("inserted") == 3


async def test_logs_invalid_level_rejected(api_client):
    r = await api_client.post(
        "/api/v1/logs",
        json={"level": "VERBOSE_EXTREME", "message": "bad level"},
    )
    assert r.status_code == 422


async def test_logs_stats(api_client):
    r = await api_client.get("/api/v1/logs/stats")
    assert r.status_code == 200


# ===========================================================================
# security_audit  — /api/v1/security-audit
# ===========================================================================

async def test_security_audit_rules_list(api_client):
    r = await api_client.get("/api/v1/security-audit/rules")
    assert r.status_code == 200
    assert isinstance(r.json(), list)


async def test_security_audit_rule_create_and_delete(api_client):
    r = await api_client.post(
        "/api/v1/security-audit/rules",
        json={
            "name": f"rule-{uuid.uuid4().hex[:6]}",
            "description": "bloco7 test rule",
            "severity": "medium",
            "condition_type": "manual",
        },
    )
    assert r.status_code == 201
    rule_id = r.json()["rule_id"]

    dr = await api_client.delete(f"/api/v1/security-audit/rules/{rule_id}")
    assert dr.status_code == 204


async def test_security_audit_rule_invalid_severity(api_client):
    r = await api_client.post(
        "/api/v1/security-audit/rules",
        json={
            "name": "bad-severity",
            "severity": "ultra_critical",
            "condition_type": "manual",
        },
    )
    assert r.status_code == 422


async def test_security_audit_findings_list(api_client):
    r = await api_client.get("/api/v1/security-audit/findings")
    assert r.status_code == 200
    assert isinstance(r.json(), list)


async def test_security_audit_scan_trigger(api_client):
    r = await api_client.post("/api/v1/security-audit/scan", json={})
    # Scan pode retornar 202 (async) ou 200; nunca 5xx
    assert r.status_code in (200, 201, 202)


# ===========================================================================
# human_ops  — /api/v1/alerting (assign, ack, timeline)
# ===========================================================================

async def test_human_ops_alert_assign_not_found(api_client):
    """Assign em alert inexistente → 404."""
    fake_id = uuid.uuid4().hex
    r = await api_client.post(
        f"/api/v1/alerting/alerts/{fake_id}/assign",
        json={
            "owner_principal_id": "principal.e2e-dev-bloco7",
            "action_kind": "investigate_alert",
        },
    )
    assert r.status_code == 404


async def test_human_ops_alert_ack_not_found(api_client):
    """ACK em alert inexistente → 404."""
    fake_id = uuid.uuid4().hex
    r = await api_client.post(
        f"/api/v1/alerting/alerts/{fake_id}/ack",
        json={},
    )
    assert r.status_code == 404


async def test_human_ops_alert_timeline_not_found(api_client):
    """Timeline de alert inexistente → 404."""
    fake_id = uuid.uuid4().hex
    r = await api_client.get(f"/api/v1/alerting/alerts/{fake_id}/timeline")
    assert r.status_code == 404


# ===========================================================================
# config_drift  — /api/v1/drift
# ===========================================================================

async def test_drift_baselines_list(api_client):
    r = await api_client.get("/api/v1/drift/baselines")
    assert r.status_code == 200
    assert isinstance(r.json(), list)


async def test_drift_baseline_create_and_delete(api_client):
    r = await api_client.post(
        "/api/v1/drift/baselines",
        json={
            "source_id": f"src-{uuid.uuid4().hex[:6]}",
            "resource_ref": "host::test-server",
            "config_key": "ntp.server",
            "expected_value": "pool.ntp.org",
        },
    )
    assert r.status_code == 201
    baseline_id = r.json()["baseline_id"]

    dr = await api_client.delete(f"/api/v1/drift/baselines/{baseline_id}")
    assert dr.status_code == 200


async def test_drift_events_list(api_client):
    r = await api_client.get("/api/v1/drift/events")
    assert r.status_code == 200
    assert isinstance(r.json(), list)


async def test_drift_summary(api_client):
    r = await api_client.get("/api/v1/drift/summary")
    assert r.status_code == 200


# ===========================================================================
# contracts (service contracts)  — /api/v1/contracts
# ===========================================================================

async def test_contracts_list(api_client):
    r = await api_client.get("/api/v1/contracts")
    assert r.status_code == 200
    assert isinstance(r.json(), list)


async def test_contract_create_and_delete(api_client):
    from datetime import date as _date
    today = _date.today().isoformat()
    r = await api_client.post(
        "/api/v1/contracts",
        json={
            "name": f"contrato-{uuid.uuid4().hex[:6]}",
            "contract_type": "recurring",
            "start_date": today,
            "monthly_hours": 40.0,
            "currency": "BRL",
        },
    )
    assert r.status_code == 201
    contract_id = r.json()["contract_id"]

    # Verifica GET individual
    gr = await api_client.get(f"/api/v1/contracts/{contract_id}")
    assert gr.status_code == 200
    assert gr.json()["contract_id"] == contract_id

    # DELETE
    dr = await api_client.delete(f"/api/v1/contracts/{contract_id}")
    assert dr.status_code == 204


async def test_contract_invalid_type(api_client):
    from datetime import date as _date
    r = await api_client.post(
        "/api/v1/contracts",
        json={
            "name": "bad-type",
            "contract_type": "invalid_type",
            "start_date": _date.today().isoformat(),
        },
    )
    assert r.status_code == 422


# ===========================================================================
# user_admin  — /api/v1/admin
# ===========================================================================

async def test_admin_users_list(api_client):
    """GET /api/v1/admin/users → 200 lista de membros do tenant."""
    r = await api_client.get("/api/v1/admin/users")
    assert r.status_code == 200
    assert isinstance(r.json(), list)


async def test_admin_user_create_invalid_role(api_client):
    """Papel inválido → 422 (validação antes de chamar Keycloak)."""
    r = await api_client.post(
        "/api/v1/admin/users",
        json={
            "email": "test@example.com",
            "first_name": "Test",
            "role": "superadmin",  # não existe
        },
    )
    assert r.status_code == 422


async def test_admin_user_create_invalid_email(api_client):
    """Email inválido → 422."""
    r = await api_client.post(
        "/api/v1/admin/users",
        json={
            "email": "not-an-email",
            "first_name": "Test",
            "role": "viewer",
        },
    )
    assert r.status_code == 422


async def test_admin_user_not_found(api_client):
    """GET de usuário inexistente → 404."""
    fake_id = f"principal.nonexistent-{uuid.uuid4().hex[:6]}"
    r = await api_client.get(f"/api/v1/admin/users/{fake_id}")
    assert r.status_code == 404


# ===========================================================================
# observability  — /api/v1/observability
# ===========================================================================

async def test_observability_profiles_list(api_client):
    """GET /observability/profiles → lista de IDs (não usa DB)."""
    r = await api_client.get("/api/v1/observability/profiles")
    assert r.status_code == 200
    assert isinstance(r.json(), list)


async def test_observability_slo_snapshot(api_client):
    """GET /observability/slo → shape de snapshot in-process."""
    r = await api_client.get("/api/v1/observability/slo")
    assert r.status_code == 200
    data = r.json()
    assert isinstance(data, dict)


async def test_observability_profile_not_found(api_client):
    """Perfil inexistente → 404."""
    r = await api_client.get("/api/v1/observability/profiles/profile-nao-existe-xyz")
    assert r.status_code == 404


async def test_observability_audit_events_list(api_client):
    """GET /observability/audit-events → 200 lista (pode estar vazia em dev)."""
    r = await api_client.get("/api/v1/observability/audit-events")
    assert r.status_code == 200
    assert isinstance(r.json(), list)


# ===========================================================================
# workflows  — /workflows
# ===========================================================================

async def test_workflows_list(api_client):
    """GET /workflows/ → 200 lista."""
    r = await api_client.get("/api/v1/workflows/")
    assert r.status_code == 200
    assert isinstance(r.json(), list)


async def test_workflow_crud(api_client):
    """POST → GET → DELETE workflow."""
    r = await api_client.post("/api/v1/workflows/", json={"name": "wf-bloco7-test", "description": "teste"})
    assert r.status_code == 201
    wf = r.json()
    wf_id = wf["workflow_id"]

    r2 = await api_client.get(f"/api/v1/workflows/{wf_id}")
    assert r2.status_code == 200
    assert r2.json()["name"] == "wf-bloco7-test"

    r3 = await api_client.delete(f"/api/v1/workflows/{wf_id}")
    assert r3.status_code == 204


async def test_workflow_runs_list(api_client):
    """GET /workflows/runs → 200 lista (pode estar vazia)."""
    r = await api_client.get("/api/v1/workflows/runs")
    assert r.status_code == 200
    assert isinstance(r.json(), list)


async def test_workflow_step_invalid_type(api_client):
    """Criar step com step_type inválido → 422."""
    r_wf = await api_client.post("/api/v1/workflows/", json={"name": "wf-step-invalid"})
    assert r_wf.status_code == 201
    wf_id = r_wf.json()["workflow_id"]
    r = await api_client.post(
        f"/api/v1/workflows/{wf_id}/steps",
        json={"name": "bad-step", "step_type": "not_a_valid_type"},
    )
    assert r.status_code == 422
    # cleanup
    await api_client.delete(f"/api/v1/workflows/{wf_id}")


# ===========================================================================
# client_companies  — /api/v1/companies
# ===========================================================================

async def test_companies_list(api_client):
    """GET /api/v1/companies → 200 lista (pode estar vazia)."""
    r = await api_client.get("/api/v1/companies")
    assert r.status_code == 200
    assert isinstance(r.json(), list)


async def test_company_crud(api_client):
    """POST → GET → DELETE empresa cliente."""
    slug = f"test-co-{uuid.uuid4().hex[:6]}"
    r = await api_client.post(
        "/api/v1/companies",
        json={"name": "Empresa Teste Bloco7", "slug": slug},
    )
    assert r.status_code == 201
    co = r.json()
    co_id = co["company_id"]

    r2 = await api_client.get(f"/api/v1/companies/{co_id}")
    assert r2.status_code == 200
    assert r2.json()["slug"] == slug

    r3 = await api_client.delete(f"/api/v1/companies/{co_id}")
    assert r3.status_code == 200


async def test_company_not_found(api_client):
    """GET de empresa inexistente → 404."""
    r = await api_client.get(f"/api/v1/companies/co-nonexistent-{uuid.uuid4().hex[:6]}")
    assert r.status_code == 404


# ===========================================================================
# patches  — /patches
# ===========================================================================

async def test_patches_scans_list(api_client):
    """GET /patches/scans → 200 lista."""
    r = await api_client.get("/api/v1/patches/scans")
    assert r.status_code == 200
    assert isinstance(r.json(), list)


async def test_patches_scan_create_and_list(api_client):
    """POST /patches/scans → 201; scan aparece na lista."""
    r = await api_client.post(
        "/api/v1/patches/scans",
        json={"target_host": f"host-bloco7-{uuid.uuid4().hex[:6]}", "target_type": "host"},
    )
    assert r.status_code == 201
    scan_id = r.json()["patch_scan_id"]

    r2 = await api_client.get("/api/v1/patches/scans")
    assert any(s["patch_scan_id"] == scan_id for s in r2.json())


async def test_patches_list(api_client):
    """GET /patches/ → 200 lista."""
    r = await api_client.get("/api/v1/patches/")
    assert r.status_code == 200
    assert isinstance(r.json(), list)


async def test_patches_jobs_list(api_client):
    """GET /patches/jobs → 200 lista."""
    r = await api_client.get("/api/v1/patches/jobs")
    assert r.status_code == 200
    assert isinstance(r.json(), list)


# ===========================================================================
# assets  — /assets
# ===========================================================================

async def test_assets_list(api_client):
    """GET /assets/ → 200 lista."""
    r = await api_client.get("/api/v1/assets/")
    assert r.status_code == 200
    assert isinstance(r.json(), list)


async def test_assets_stats(api_client):
    """GET /assets/stats → shape com totais."""
    r = await api_client.get("/api/v1/assets/stats")
    assert r.status_code == 200
    data = r.json()
    assert "total" in data


async def test_asset_crud(api_client):
    """POST → GET → DELETE ativo."""
    r = await api_client.post(
        "/api/v1/assets/",
        json={"name": f"ativo-bloco7-{uuid.uuid4().hex[:6]}", "asset_type": "hardware"},
    )
    assert r.status_code == 201
    asset_id = r.json()["asset_id"]

    r2 = await api_client.get(f"/api/v1/assets/{asset_id}")
    assert r2.status_code == 200
    assert r2.json()["asset_type"] == "hardware"

    r3 = await api_client.delete(f"/api/v1/assets/{asset_id}")
    assert r3.status_code in (200, 204)


async def test_asset_invalid_type(api_client):
    """asset_type inválido → 400."""
    r = await api_client.post(
        "/api/v1/assets/",
        json={"name": "ativo-ruim", "asset_type": "nao_existe"},
    )
    assert r.status_code in (400, 422)


# ===========================================================================
# capacity  — /api/v1/capacity
# ===========================================================================

async def test_capacity_resources_list(api_client):
    """GET /api/v1/capacity/resources → 200 lista."""
    r = await api_client.get("/api/v1/capacity/resources")
    assert r.status_code == 200
    assert isinstance(r.json(), list)


async def test_capacity_summary(api_client):
    """GET /api/v1/capacity/summary → shape com ok/warn/crit."""
    r = await api_client.get("/api/v1/capacity/summary")
    assert r.status_code == 200
    data = r.json()
    assert isinstance(data, dict)


async def test_capacity_metrics_ingest(api_client):
    """POST /api/v1/capacity/metrics → 201 ingest unitário."""
    r = await api_client.post(
        "/api/v1/capacity/metrics",
        json={
            "resource_id": f"cap-res-{uuid.uuid4().hex[:6]}",
            "metric_name": "cpu_percent",
            "value": 42.5,
            "unit": "percent",
        },
    )
    assert r.status_code == 201


# ===========================================================================
# webhooks  — /api/v1/webhooks
# ===========================================================================

async def test_webhooks_list(api_client):
    """GET /api/v1/webhooks → 200 lista."""
    r = await api_client.get("/api/v1/webhooks")
    assert r.status_code == 200
    assert isinstance(r.json(), list)


async def test_webhook_crud(api_client):
    """POST → GET → DELETE webhook endpoint."""
    r = await api_client.post(
        "/api/v1/webhooks",
        json={
            "name": f"wh-bloco7-{uuid.uuid4().hex[:6]}",
            "url": "https://example.com/webhook",
            "event_types": ["alert.created"],
        },
    )
    assert r.status_code == 201
    wh_id = r.json()["webhook_endpoint_id"]

    r2 = await api_client.get(f"/api/v1/webhooks/{wh_id}")
    assert r2.status_code == 200

    r3 = await api_client.delete(f"/api/v1/webhooks/{wh_id}")
    assert r3.status_code == 204
