"""Integration tests for Wave 1-2-3 routers.

Covers: feature_flags, config_drift, tenant_settings, apm, push,
        account_security (LGPD), executive, client_portal, portal-invites.

Requires PostgreSQL with G1 schema applied.
Tests skip gracefully when DB is unreachable.

Uses httpx.AsyncClient + ASGITransport so that setup, execution and teardown
all run in the same event loop — avoiding the psycopg_pool close error that
occurs when TestClient's anyio portal exits before the pool is collected.
"""

from __future__ import annotations

import asyncio
import os
import sys
import uuid
from unittest.mock import AsyncMock, MagicMock, patch

import psycopg
import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

# psycopg3 async requires SelectorEventLoop on Windows; set before any loop is created
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())

os.environ.setdefault("APP_ENVIRONMENT", "development")
os.environ.setdefault("DEV_AUTH_BYPASS", "true")
os.environ.setdefault("VAPID_PRIVATE_KEY", "test-vapid-private-key")
os.environ.setdefault("VAPID_PUBLIC_KEY", "test-vapid-public-key")
os.environ.setdefault("VAPID_CLAIMS_SUB", "mailto:test@test.com")

pytestmark = [pytest.mark.integration, pytest.mark.asyncio(loop_scope="module")]

_TENANT_CTX = {
    "principal_id": "principal.e2e-dev-admin",
    "session_digest": "test-digest",
    "session_generation": "gen-test",
    "tenant_id": "tenant:dev",
    "role": "admin",
    "correlation_id": None,
}

_PLATFORM_CTX = {
    "principal_id": "dev-platform-admin",
    "session_digest": "test-digest",
    "session_generation": "gen-test",
    "tenant_id": None,
    "role": "platform_admin_principal",
    "is_platform_admin": True,
    "correlation_id": None,
}


# ---------------------------------------------------------------------------
# Single module-scoped event loop — pool init/close run in the same loop
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def event_loop_policy():
    """Use SelectorEventLoop on Windows — required by psycopg3 async."""
    if sys.platform == "win32":
        return asyncio.WindowsSelectorEventLoopPolicy()
    return asyncio.DefaultEventLoopPolicy()


@pytest.fixture(scope="module")
def event_loop(event_loop_policy):
    """Module-scoped event loop shared across all async tests in this file.

    pytest-asyncio 0.23 creates a spurious function-scoped event_loop per
    test even when loop_scope="module" is set, causing teardown hangs when
    fire-and-forget tasks (apm_middleware) are still pending on the loop.
    Overriding as module-scoped here matches the fixture lifetimes and lets
    us cancel pending tasks before the loop is closed.
    """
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


# ---------------------------------------------------------------------------
# DB reachability guard (sync, module-scoped)
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def db_available():
    from shared.config import settings

    try:
        with psycopg.connect(settings.db_dsn, connect_timeout=3) as conn:
            conn.execute("SELECT 1 FROM g1.feature_flag LIMIT 1")
    except Exception:
        pytest.skip("PostgreSQL with G1 schema is not reachable")
    return True


# ---------------------------------------------------------------------------
# Pool: init once at module start, close at module end — same loop
# ---------------------------------------------------------------------------

@pytest_asyncio.fixture(scope="module")
async def pool(db_available):
    from shared.db import close_pool, init_pool

    await init_pool()
    yield
    await close_pool()


# ---------------------------------------------------------------------------
# HTTP clients (module-scoped, depend on pool being ready)
# ---------------------------------------------------------------------------

@pytest_asyncio.fixture(scope="module")
async def api_client(pool):
    import api.main

    with patch("api.main._verify_bff_context", return_value=_TENANT_CTX), \
         patch("api.main._session_current", new=AsyncMock(return_value=True)):
        async with AsyncClient(
            transport=ASGITransport(app=api.main.app),
            base_url="http://test",
        ) as client:
            yield client


@pytest_asyncio.fixture(scope="function")
async def admin_client(pool):
    """Platform-admin context for executive endpoints.

    scope=function so that its patches do not outlive the test and
    interfere with the module-scoped api_client patches.
    """
    import api.main

    with patch("api.main._verify_bff_context", return_value=_PLATFORM_CTX), \
         patch("api.main._session_current", new=AsyncMock(return_value=True)):
        async with AsyncClient(
            transport=ASGITransport(app=api.main.app),
            base_url="http://test",
        ) as client:
            yield client


# ---------------------------------------------------------------------------
# Per-test async DB connection for direct SQL cleanup
# ---------------------------------------------------------------------------

@pytest_asyncio.fixture
async def db_conn(db_available):
    from shared.config import settings

    conn = await psycopg.AsyncConnection.connect(settings.db_dsn)
    await conn.set_autocommit(False)
    try:
        yield conn
    finally:
        await conn.close()


# ===========================================================================
# feature_flags  — prefix /api/v1/feature-flags
# ===========================================================================


async def test_feature_flags_list(api_client):
    """GET /api/v1/feature-flags returns a list of flags."""
    r = await api_client.get("/api/v1/feature-flags")
    assert r.status_code == 200
    assert isinstance(r.json(), list)


async def test_feature_flags_put_upserts(api_client):
    """PUT /api/v1/feature-flags/{key} creates or updates a flag."""
    flag_key = f"test_flag_{uuid.uuid4().hex[:8]}"
    r = await api_client.put(
        f"/api/v1/feature-flags/{flag_key}",
        json={"enabled": False},
    )
    assert r.status_code == 200
    assert r.json()["enabled"] is False
    assert r.json()["flag_key"] == flag_key


async def test_feature_flags_check(api_client):
    """GET /api/v1/feature-flags/check/{key} returns enabled status."""
    r = await api_client.get("/api/v1/feature-flags/check/module_aiops")
    assert r.status_code in (200, 404)
    if r.status_code == 200:
        assert "enabled" in r.json()


# ===========================================================================
# config_drift  — prefix /api/v1/drift
# ===========================================================================


@pytest_asyncio.fixture
async def baseline_id(api_client):
    """Create a config baseline via the API, clean up after the test."""
    r = await api_client.post(
        "/api/v1/drift/baselines",
        json={
            "source_id": "src-test-001",
            "resource_ref": "device/test",
            "config_key": "ntp_server",
            "expected_value": "pool.ntp.org",
        },
    )
    assert r.status_code == 201
    bid = r.json()["baseline_id"]
    yield bid
    await api_client.delete(f"/api/v1/drift/baselines/{bid}")


async def test_drift_create_and_delete_baseline(api_client):
    """Round-trip: create a baseline then delete it."""
    r = await api_client.post(
        "/api/v1/drift/baselines",
        json={
            "source_id": "src-tmp",
            "resource_ref": "device/tmp",
            "config_key": "dns",
            "expected_value": "8.8.8.8",
        },
    )
    assert r.status_code == 201
    bid = r.json()["baseline_id"]

    dr = await api_client.delete(f"/api/v1/drift/baselines/{bid}")
    assert dr.status_code == 200
    assert dr.json()["deleted"] is True


async def test_drift_list_baselines(api_client, baseline_id):
    """GET /api/v1/drift/baselines lists existing baselines."""
    r = await api_client.get("/api/v1/drift/baselines")
    assert r.status_code == 200
    ids = [b["baseline_id"] for b in r.json()]
    assert baseline_id in ids


async def test_drift_scan_no_crash(api_client, baseline_id):
    """POST /api/v1/drift/scan returns valid response (0 drifts, no 500)."""
    r = await api_client.post("/api/v1/drift/scan")
    assert r.status_code == 200
    body = r.json()
    assert "scanned" in body
    assert "drifts_found" in body
    assert body["drifts_found"] == 0


async def test_drift_events_list(api_client):
    """GET /api/v1/drift/events returns a list."""
    r = await api_client.get("/api/v1/drift/events")
    assert r.status_code == 200
    assert isinstance(r.json(), list)


async def test_drift_summary(api_client):
    """GET /api/v1/drift/summary returns total_baselines and open_drifts."""
    r = await api_client.get("/api/v1/drift/summary")
    assert r.status_code == 200
    body = r.json()
    assert "total_baselines" in body
    assert "open_drifts" in body


async def test_drift_delete_nonexistent(api_client):
    """DELETE on a non-existent baseline returns 404."""
    r = await api_client.delete(
        "/api/v1/drift/baselines/00000000-0000-0000-0000-000000000000"
    )
    assert r.status_code == 404


# ===========================================================================
# tenant_settings  — prefix /api/v1/tenant-settings
# ===========================================================================


async def test_tenant_settings_get(api_client):
    """GET /api/v1/tenant-settings returns current settings."""
    r = await api_client.get("/api/v1/tenant-settings")
    assert r.status_code == 200


async def test_tenant_settings_put(api_client):
    """PUT /api/v1/tenant-settings persists fields."""
    r = await api_client.put(
        "/api/v1/tenant-settings",
        json={"timezone": "America/Sao_Paulo"},
    )
    assert r.status_code == 200
    assert r.json().get("timezone") == "America/Sao_Paulo"


async def test_tenant_settings_smtp_test_no_host(api_client):
    """POST /api/v1/tenant-settings/smtp/test with no SMTP configured
    returns an error response (not a 5xx crash)."""
    r = await api_client.post(
        "/api/v1/tenant-settings/smtp/test",
        json={"to": "nobody@example.com"},
    )
    assert r.status_code in (400, 422, 503)


# ===========================================================================
# apm  — prefix /api/v1/apm
# ===========================================================================


async def test_apm_overview(api_client):
    """GET /api/v1/apm/overview returns APM statistics."""
    r = await api_client.get("/api/v1/apm/overview")
    assert r.status_code == 200
    body = r.json()
    assert any(k in body for k in ("p50_ms", "total_requests", "endpoints", "summary"))


# ===========================================================================
# push  — prefix /api/v1/push
# ===========================================================================


async def test_push_vapid_key(api_client):
    """GET /api/v1/push/vapid-public-key returns the public key."""
    r = await api_client.get("/api/v1/push/vapid-public-key")
    assert r.status_code == 200
    assert "public_key" in r.json()


async def test_push_subscribe_and_list(api_client, db_conn):
    """POST /subscribe stores a subscription; GET /subscriptions lists it."""
    endpoint = f"https://fcm.test/endpoint/{uuid.uuid4().hex}"
    r = await api_client.post(
        "/api/v1/push/subscribe",
        json={
            "endpoint": endpoint,
            "keys": {"p256dh": "test-p256dh-key", "auth": "test-auth-key"},
        },
    )
    assert r.status_code == 201
    assert r.json()["ok"] is True

    lr = await api_client.get("/api/v1/push/subscriptions")
    assert lr.status_code == 200
    subs = lr.json().get("subscriptions", [])
    assert isinstance(subs, list)
    assert len(subs) >= 1

    await db_conn.execute(
        "DELETE FROM g1.push_subscription WHERE endpoint = %s",
        (endpoint,),
    )
    await db_conn.commit()


# ===========================================================================
# account_security — LGPD  — prefix /api/v1/account
# ===========================================================================


async def test_lgpd_export(api_client):
    """POST /api/v1/account/lgpd/export returns principal data."""
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {
        "username": "dev-admin",
        "email": "dev-admin@example.com",
        "enabled": True,
    }
    with patch("api.routers.account_security._admin_token", new=AsyncMock(return_value="test-token")), \
         patch("httpx.AsyncClient") as mock_cls:
        mock_client = AsyncMock()
        mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
        mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)
        mock_client.get = AsyncMock(return_value=mock_response)

        r = await api_client.post("/api/v1/account/lgpd/export")

    assert r.status_code == 200
    body = r.json()
    assert "data" in body
    assert "principal_id" in body["data"]


async def test_lgpd_deletion_request_no_confirm(api_client):
    """POST lgpd/deletion-request without confirm=true returns 400."""
    r = await api_client.post(
        "/api/v1/account/lgpd/deletion-request",
        json={"confirm": False},
    )
    assert r.status_code == 400


async def test_lgpd_deletion_request_confirmed(api_client, db_conn):
    """POST lgpd/deletion-request with confirm=true creates a pending row."""
    _pid = "principal.e2e-dev-admin"
    await db_conn.execute(
        "DELETE FROM g1.lgpd_deletion_requests WHERE principal_id = %s",
        (_pid,),
    )
    await db_conn.commit()

    r = await api_client.post(
        "/api/v1/account/lgpd/deletion-request",
        json={"confirm": True},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True
    assert body["status"] in ("pending", "processing")

    await db_conn.execute(
        "DELETE FROM g1.lgpd_deletion_requests WHERE principal_id = %s",
        (_pid,),
    )
    await db_conn.commit()


async def test_lgpd_deletion_request_idempotent(api_client, db_conn):
    """Second deletion request returns already_exists=True."""
    _pid = "principal.e2e-dev-admin"
    await db_conn.execute(
        "INSERT INTO g1.lgpd_deletion_requests (principal_id, status) "
        "VALUES (%s, 'pending')",
        (_pid,),
    )
    await db_conn.commit()

    r = await api_client.post(
        "/api/v1/account/lgpd/deletion-request",
        json={"confirm": True},
    )
    assert r.status_code == 200
    assert r.json()["already_exists"] is True

    await db_conn.execute(
        "DELETE FROM g1.lgpd_deletion_requests WHERE principal_id = %s",
        (_pid,),
    )
    await db_conn.commit()


# ===========================================================================
# account_security — MFA  — prefix /api/v1/account
# ===========================================================================


async def test_mfa_status(api_client):
    """GET /api/v1/account/mfa/status returns totp_enabled bool."""
    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = []

    with patch("api.routers.account_security._admin_token", new=AsyncMock(return_value="test-token")), \
         patch("httpx.AsyncClient") as mock_cls:
        mock_client = AsyncMock()
        mock_cls.return_value.__aenter__ = AsyncMock(return_value=mock_client)
        mock_cls.return_value.__aexit__ = AsyncMock(return_value=False)
        mock_client.get = AsyncMock(return_value=mock_response)

        r = await api_client.get("/api/v1/account/mfa/status")

    assert r.status_code == 200
    assert "totp_enabled" in r.json()


# ===========================================================================
# executive  — prefix /api/v1/executive
# ===========================================================================


async def test_executive_overview(admin_client):
    """GET /api/v1/executive/overview returns platform KPIs."""
    r = await admin_client.get("/api/v1/executive/overview")
    # Platform admin (is_platform_admin=True) is never rejected by _get_context
    assert r.status_code == 200
    body = r.json()
    assert any(k in body for k in ("total_tenants", "alerts", "incidents", "tenants"))


# ===========================================================================
# client_portal  — prefix /api/v1/portal
# ===========================================================================


async def test_client_portal_overview(api_client):
    """GET /api/v1/portal/overview returns 200, 403, or 404."""
    r = await api_client.get("/api/v1/portal/overview")
    # _require_tenant succeeds (tenant_id in ctx) → never 403
    assert r.status_code == 200
    assert isinstance(r.json(), dict)


async def test_client_portal_alerts(api_client):
    """GET /api/v1/portal/alerts returns a list or 403."""
    r = await api_client.get("/api/v1/portal/alerts")
    # _require_tenant succeeds (tenant_id in ctx) → never 403
    assert r.status_code == 200
    assert isinstance(r.json(), list)


# ===========================================================================
# portal-invites  — prefix /api/v1/portal-invites
# ===========================================================================


async def test_portal_invites_list(api_client):
    """GET /api/v1/portal-invites returns a list."""
    r = await api_client.get("/api/v1/portal-invites")
    assert r.status_code == 200
    assert isinstance(r.json(), list)


async def test_portal_invites_create_and_delete(api_client):
    """POST /api/v1/portal-invites → 201 + invite_url; DELETE → 204."""
    r = await api_client.post(
        "/api/v1/portal-invites",
        json={"email": "cliente-teste@example.com"},
    )
    assert r.status_code == 201
    body = r.json()
    assert "invite_id" in body
    assert "invite_url" in body
    assert body["invite_url"].startswith("http")
    assert "cliente-teste@example.com" in body["invite_url"] or "token=" in body["invite_url"]

    invite_id = body["invite_id"]

    # DELETE revoga o invite
    rd = await api_client.delete(f"/api/v1/portal-invites/{invite_id}")
    assert rd.status_code == 204

    # Segunda revogação → 404
    rd2 = await api_client.delete(f"/api/v1/portal-invites/{invite_id}")
    assert rd2.status_code == 404


async def test_portal_invites_create_invalid_email(api_client):
    """POST /api/v1/portal-invites rejects invalid email → 422."""
    r = await api_client.post(
        "/api/v1/portal-invites",
        json={"email": "nao-e-um-email"},
    )
    assert r.status_code == 422


async def test_portal_redeem_invalid_token(api_client):
    """POST /api/v1/portal/redeem with unknown token → 400 or 404."""
    r = await api_client.post(
        "/api/v1/portal/redeem",
        json={"token": "jlmp_000000000000000000000000000000000000000000000000000000000000000000"},
    )
    assert r.status_code in (400, 404)
