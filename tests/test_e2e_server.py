"""End-to-end tests against the live JLMirror production server.

Tests all user personas through the real Keycloak OIDC flow.
Requires the server to be reachable at E2E_BASE_URL.

Run:
    pytest tests/test_e2e_server.py -m e2e -v
    # or directly:
    python tests/test_e2e_server.py

Environment:
    E2E_BASE_URL   default: https://argos.jlinformatica.com.br
    E2E_KC_URL     default: https://auth.jlinformatica.com.br
    E2E_PASSWORD   default: ArgosE2E@2026!
"""
from __future__ import annotations

import os
import re
import sys
import time
from dataclasses import dataclass, field
from typing import Optional
from urllib.parse import urljoin

import httpx
import pytest

BASE_URL = os.environ.get("E2E_BASE_URL", "https://argos.jlinformatica.com.br")
KC_URL   = os.environ.get("E2E_KC_URL",  "https://auth.jlinformatica.com.br")
KC_REALM = "jlmirror"
E2E_PASS = os.environ.get("E2E_PASSWORD", "ArgosE2E@2026!")

pytestmark = pytest.mark.e2e

# ---------------------------------------------------------------------------
# Login helper — drives the OIDC Authorization Code + PKCE flow headlessly
# ---------------------------------------------------------------------------

def _extract_form_action(html: str) -> Optional[str]:
    """Extract Keycloak login form action URL."""
    m = re.search(r'<form[^>]+action=["\']([^"\']+)["\']', html, re.IGNORECASE)
    return m.group(1) if m else None


def login(username: str, password: str = E2E_PASS) -> httpx.Client:
    """Return an httpx.Client with a valid BFF session cookie.

    Drives the full OIDC Authorization Code + PKCE flow:
      1. GET /auth/login → redirect to Keycloak login page
      2. POST credentials to Keycloak form
      3. Keycloak redirects back to BFF /auth/callback
      4. BFF sets jl_session cookie
    """
    client = httpx.Client(
        base_url=BASE_URL,
        follow_redirects=True,
        timeout=20,
    )

    # Step 1: start OIDC flow — BFF redirects to Keycloak
    resp = client.get("/auth/login")
    # We should land on the Keycloak login page
    if resp.status_code not in (200,):
        raise RuntimeError(
            f"[{username}] /auth/login ended at {resp.url} HTTP {resp.status_code}"
        )

    # Step 2: parse and submit the Keycloak login form
    action = _extract_form_action(resp.text)
    if not action:
        raise RuntimeError(
            f"[{username}] Could not find login form in Keycloak page "
            f"(url={resp.url}, len={len(resp.text)})"
        )

    login_resp = client.post(
        action,
        data={"username": username, "password": password, "credentialId": ""},
        follow_redirects=True,
    )

    # After Keycloak redirects back through /auth/callback, we should land
    # on the BFF root (/) with the jl_session cookie set.
    if "jl_session" not in client.cookies:
        raise RuntimeError(
            f"[{username}] No jl_session cookie after login "
            f"(ended at {login_resp.url} HTTP {login_resp.status_code})"
        )

    return client


# ---------------------------------------------------------------------------
# Result tracking
# ---------------------------------------------------------------------------

@dataclass
class Result:
    persona: str
    test: str
    ok: bool
    detail: str = ""
    status: int = 0


_results: list[Result] = []


def _check(persona: str, test: str, resp: httpx.Response,
           expected_statuses: tuple[int, ...] = (200,),
           forbidden_for_non_platform: bool = False) -> Result:
    ok = resp.status_code in expected_statuses
    r = Result(persona, test, ok, detail=str(resp.status_code), status=resp.status_code)
    _results.append(r)
    return r


# ---------------------------------------------------------------------------
# Per-persona test suites
# ---------------------------------------------------------------------------

PERSONAS = [
    ("test-msp-admin",     "MSP Admin",     True,  False),
    ("test-msp-operator",  "MSP Operator",  False, False),
    ("test-tenant-admin",  "Tenant Admin",  False, False),
    ("test-operator",      "Operator",      False, False),
    ("test-viewer",        "Viewer",        False, False),
    ("test-client-admin",  "Client Admin",  False, False),
]
# (username, label, is_msp, is_platform_admin)


def _test_persona(username: str, label: str, is_msp: bool, is_platform_admin: bool) -> list[Result]:
    local: list[Result] = []

    # --- login ---
    try:
        client = login(username)
        local.append(Result(label, "login", True, "session acquired"))
    except Exception as exc:
        local.append(Result(label, "login", False, str(exc)))
        _results.extend(local)
        return local  # can't test further without a session

    def get(path: str, label_: str, expected: tuple[int, ...] = (200,)) -> Result:
        try:
            resp = client.get(urljoin(BASE_URL + "/", path.lstrip("/")))
            r = Result(label, label_, resp.status_code in expected,
                       detail=f"HTTP {resp.status_code}", status=resp.status_code)
        except Exception as exc:
            r = Result(label, label_, False, detail=str(exc))
        local.append(r)
        return r

    # --- authenticated health ---
    r = get("/api/v1/health", "health authenticated")
    if r.ok:
        try:
            body = client.get(urljoin(BASE_URL + "/", "api/v1/health")).json()
            if body.get("state") != "authenticated":
                local[-1].ok = False
                local[-1].detail = f"state={body.get('state')}"
        except Exception:
            pass

    # --- tenant-scoped endpoints (should work for all logged-in users) ---
    get("/api/v1/tenant/members",         "tenant members",    (200, 403))
    get("/api/v1/tenant/roles",           "tenant roles",      (200, 403))
    get("/api/v1/tenant/permissions",     "tenant permissions",(200, 403))
    get("/api/v1/alerting/alerts",        "alerting alerts",   (200, 403))
    get("/api/v1/alerting/inbox",         "alerting inbox",    (200, 403))
    get("/api/v1/monitoring/sources",     "monitoring sources",(200, 403))
    get("/api/v1/audit/events",           "audit events",      (200, 403))
    get("/api/v1/admin/users",            "admin users",       (200, 403))

    # --- MSP-only endpoints ---
    msp_r = get("/api/v1/msp/overview",   "msp overview",      (200, 403))
    msp_clients = get("/api/v1/msp/clients", "msp clients",    (200, 403))
    if is_msp and not msp_r.ok:
        msp_r.detail += " [UNEXPECTED: MSP Admin should have access]"
    if not is_msp and msp_r.status == 200:
        msp_r.ok = False
        msp_r.detail += " [UNEXPECTED: non-MSP got 200 on MSP endpoint]"

    # --- platform endpoints (only platform_admin should get 200) ---
    platform_r = get("/api/v1/platform/organizations", "platform orgs",
                     (200, 403) if is_platform_admin else (403,))
    if not is_platform_admin and platform_r.status == 200:
        platform_r.ok = False
        platform_r.detail = "RLS VIOLATION: non-platform-admin can see platform orgs!"

    _results.extend(local)
    return local


# ---------------------------------------------------------------------------
# pytest-compatible test functions
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def server_up():
    try:
        r = httpx.get(f"{BASE_URL}/health", timeout=5)
        if r.status_code != 200:
            pytest.skip(f"Server not healthy: HTTP {r.status_code}")
    except Exception as exc:
        pytest.skip(f"Server unreachable: {exc}")


@pytest.mark.parametrize("username,label,is_msp,is_plat", PERSONAS)
def test_persona(server_up, username: str, label: str, is_msp: bool, is_plat: bool):
    results = _test_persona(username, label, is_msp, is_plat)
    failures = [r for r in results if not r.ok]
    assert not failures, "\n".join(f"  FAIL [{r.test}]: {r.detail}" for r in failures)


# ---------------------------------------------------------------------------
# Standalone runner (python tests/test_e2e_server.py)
# ---------------------------------------------------------------------------

def _run_standalone() -> int:
    print(f"\n{'='*60}")
    print(f"  JLMirror E2E — {BASE_URL}")
    print(f"{'='*60}\n")

    # Preflight
    try:
        r = httpx.get(f"{BASE_URL}/health", timeout=5)
        print(f"[preflight] BFF /health → HTTP {r.status_code}  {r.json()}")
    except Exception as exc:
        print(f"[preflight] UNREACHABLE: {exc}")
        return 1

    all_pass = True
    for username, label, is_msp, is_plat in PERSONAS:
        print(f"\n── {label} ({username}) ──────────────────────────")
        t0 = time.monotonic()
        results = _test_persona(username, label, is_msp, is_plat)
        elapsed = time.monotonic() - t0
        for r in results:
            icon = "✓" if r.ok else "✗"
            print(f"  {icon}  {r.test:<35} {r.detail}")
            if not r.ok:
                all_pass = False
        print(f"  ({elapsed:.1f}s)")

    print(f"\n{'='*60}")
    total  = len(_results)
    passed = sum(1 for r in _results if r.ok)
    failed = total - passed
    print(f"  {passed}/{total} passed", end="")
    if failed:
        print(f"  — {failed} FAILED")
    else:
        print("  — ALL PASS ✓")
    print(f"{'='*60}\n")
    return 0 if all_pass else 1


if __name__ == "__main__":
    sys.exit(_run_standalone())
