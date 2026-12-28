"""Internal API service.

Receives traffic only through the BFF, which attaches signed authority
context headers. The API verifies the HMAC signature and timestamp
freshness, then re-checks durable session/tenant currentness against
PostgreSQL before serving protected reads.

Trust model (development): shared-secret HMAC between BFF and API.
Production: workload identity (SPIFFE/SPIRE) per D3 candidates — this
module is the single seam to replace.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import os
import re
import asyncio
import time
from contextlib import asynccontextmanager
from typing import AsyncIterator, Optional

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse, Response

from shared import access, metrics as _metrics, slo as _slo
from shared.config import settings
from shared.db import check_db_ready, close_pool, db_connection, init_pool
from shared import telemetry
from api.routers import (
    account_security,
    me,
    aiops,
    stripe_webhooks,
    apm,
    client_portal,
    config_drift,
    security_audit,
    push,
    tenant_settings,
    feature_flags,
    alerting,
    alertmanager_ingest,
    api_keys,
    automation,
    bugreport,
    helpdesk,
    reports,
    billing,
    branding,
    changes,
    client_companies,
    escalation,
    executive,
    finops,
    authority,
    async_ops,
    human_ops,
    incident_response,
    infra,
    itsm,
    kb,
    layout,
    maintenance,
    monitoring,
    msp,
    noc_stream,
    notifications,
    observability,
    onboarding,
    platform,
    release,
    sla,
    status_page,
    oncall,
    synthetic,
    tenant,
    user_admin,
    logs,
    webhooks,
    contracts,
    capacity,
    backup,
    firewall,
    k8s,
    correlation,
    discovery,
    data_transfer,
    sql_console,
    chatops,
    patches,
    assets,
    workflows,
    marketplace,
    audit,
    portal_invites,
)

from shared.logging_config import configure_logging
configure_logging(level=settings.log_level, fmt=settings.log_format)
logger = logging.getLogger(__name__)

_CONTEXT_MAX_SKEW_SECONDS = 60

# ---------------------------------------------------------------------------
# SEC-08: IP-based rate limiter for unauthenticated external endpoints
# (alertmanager/ingest, alerting/notifications/callback)
# PostgreSQL-backed sliding window — cross-replica, same table as G27.
# IP keys are prefixed "ext:" so they never collide with API key digests.
# Fail-open: a DB blip allows the request rather than blocking legitimate traffic.
# ---------------------------------------------------------------------------

_EXT_RATE_LIMIT_RPM = 120    # per IP per minute (unauthenticated external callers)
_RATE_LIMIT_RPM = 60         # per API key per minute (G27)
_SESSION_RATE_LIMIT_RPM = 1200   # per tenant per minute (BFF-authenticated operators)
_DISPLAY_RATE_LIMIT_RPM = 300    # per tenant per minute (display/TV tokens)
_PORTAL_RATE_LIMIT_RPM = 120     # per tenant per minute (portal sessions)
_MAX_BODY_BYTES = 1 * 1024 * 1024  # 1 MiB — reject oversized bodies before JSON parsing
_SLOW_REQUEST_MS = 3_000           # warn when a single request exceeds this latency

# ---------------------------------------------------------------------------
# T1-4: Alertmanager ingest — optional CN verification for client certs.
# When ALERTMANAGER_CERT_CN is set (e.g. "alertmanager") and mTLS is active,
# requests to /ingest paths must present a client cert with that CN.
# The SSL layer (T1-3) already enforces cert validity; this is defence-in-depth
# — an extra check that the cert belongs to the expected Alertmanager service,
# not just any cert issued by the same CA.
#
# Peer-cert extraction: uvicorn does not expose the peer cert in the ASGI scope
# as a standard field. We reach it via the asyncio SSL transport stored on the
# running protocol object. This is implementation-specific to uvicorn; if the
# cert cannot be retrieved the check is skipped (fail-open) since the SSL layer
# already verified the cert's CA chain.
# ---------------------------------------------------------------------------

_ALERTMANAGER_CERT_CN = os.environ.get("ALERTMANAGER_CERT_CN", "").strip()


def _peer_cert_cn(scope: dict) -> str | None:
    """Return the peer-cert CN from the asyncio SSL transport, or None."""
    try:
        transport: object = scope.get("_transport") or scope.get("transport")
        if transport is None:
            return None
        ssl_obj = getattr(transport, "get_extra_info", lambda *_: None)("ssl_object")
        if ssl_obj is None:
            return None
        cert = ssl_obj.getpeercert()
        if not cert:
            return None
        for field, value in cert.get("subject", ()):
            if field == "commonName":
                return value
        return None
    except Exception:
        return None


async def _rate_window_ok(key: str, limit: int) -> bool:
    """PostgreSQL sliding-window rate limiter, cross-replica.

    Returns True when the key is within `limit` requests for the current
    minute window. Fail-open: a DB blip allows the request rather than
    blocking legitimate traffic.
    """
    window = int(time.time() // 60)
    try:
        async with db_connection() as conn:
            cur = await conn.execute(
                """
                INSERT INTO g1.api_rate_limit (key_digest, window_min, req_count)
                VALUES (%s, %s, 1)
                ON CONFLICT (key_digest, window_min)
                DO UPDATE SET req_count = g1.api_rate_limit.req_count + 1
                RETURNING req_count
                """,
                (key, window),
            )
            row = await cur.fetchone()
            count = row[0] if row else 1
            try:
                await conn.execute(
                    "DELETE FROM g1.api_rate_limit WHERE window_min < %s",
                    (window - 5,),
                )
            except Exception:
                pass
            await conn.commit()
        return count <= limit
    except Exception:
        logger.warning("rate limiter DB unavailable; allowing request (fail-open)")
        return True


async def _ext_rate_ok(ip: str) -> bool:
    return await _rate_window_ok(f"ext:{ip}", _EXT_RATE_LIMIT_RPM)

# ---------------------------------------------------------------------------
# G27 API key rate limiter — PostgreSQL-backed sliding window, cross-replica
# ---------------------------------------------------------------------------


async def _rate_ok(key_digest: str) -> bool:
    return await _rate_window_ok(key_digest, _RATE_LIMIT_RPM)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    if settings.is_production:
        await init_pool()
        if not await check_db_ready():
            raise RuntimeError("database is not ready in production mode")
    else:
        try:
            await init_pool()
        except Exception:
            logger.warning("API: database pool init failed; running without DB")
    yield
    await close_pool()


app = FastAPI(title="ReadyJLMirror API", version="0.1.0", lifespan=lifespan)


@app.middleware("http")
async def _body_size_guard(request: Request, call_next) -> Response:
    """Reject requests whose Content-Length exceeds 1 MiB before body parsing."""
    cl = request.headers.get("content-length")
    if cl:
        try:
            if int(cl) > _MAX_BODY_BYTES:
                return JSONResponse(
                    status_code=413,
                    content={"error": "request_too_large",
                             "detail": "Request body exceeds 1 MiB limit"},
                )
        except ValueError:
            pass
    return await call_next(request)


# ---------------------------------------------------------------------------
# Global exception handler — prevents internal stack traces leaking to clients
# ---------------------------------------------------------------------------

try:
    from psycopg_pool import PoolTimeout as _PoolTimeout
except ImportError:
    _PoolTimeout = None  # type: ignore[assignment,misc]

try:
    from psycopg.errors import QueryCanceled as _QueryCanceled
    from psycopg.errors import LockNotAvailable as _LockNotAvailable
except ImportError:
    _QueryCanceled = None  # type: ignore[assignment,misc]
    _LockNotAvailable = None  # type: ignore[assignment,misc]


@app.exception_handler(Exception)
async def _global_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    if _PoolTimeout is not None and isinstance(exc, _PoolTimeout):
        logger.error(
            "DB pool exhausted: %s %s", request.method, request.url.path
        )
        return JSONResponse(
            status_code=503,
            content={"error": "service_unavailable", "detail": "Database pool exhausted"},
        )
    if _QueryCanceled is not None and isinstance(exc, _QueryCanceled):
        logger.warning(
            "Statement timeout: %s %s", request.method, request.url.path
        )
        return JSONResponse(
            status_code=503,
            content={"error": "service_unavailable", "detail": "Query exceeded statement timeout"},
        )
    if _LockNotAvailable is not None and isinstance(exc, _LockNotAvailable):
        logger.warning(
            "Lock timeout: %s %s", request.method, request.url.path
        )
        return JSONResponse(
            status_code=503,
            content={"error": "service_unavailable", "detail": "Resource locked by concurrent operation"},
        )
    logger.error(
        "Unhandled exception: %s %s", request.method, request.url.path,
        exc_info=exc,
    )
    return JSONResponse(
        status_code=500,
        content={"error": "internal_server_error", "detail": "An unexpected error occurred"},
    )


# ---------------------------------------------------------------------------
# Trusted-BFF context verification
# ---------------------------------------------------------------------------


def _expected_signature(principal_id: str, tenant_id: str,
                        session_digest: str, ts: str,
                        correlation_id: str = "") -> str:
    payload = (f"{principal_id}|{tenant_id}|{session_digest}"
               f"|{ts}|{correlation_id}")
    return hmac.new(
        settings.bff_internal_secret.encode(), payload.encode(), hashlib.sha256
    ).hexdigest()


def _verify_bff_context(request: Request) -> Optional[dict]:
    """Verify signed BFF context headers. Returns context or None."""
    principal_id = request.headers.get("X-JLMirror-Principal-Id")
    session_digest = request.headers.get("X-JLMirror-Session-Digest")
    session_generation = request.headers.get("X-JLMirror-Session-Generation")
    tenant_id = request.headers.get("X-JLMirror-Tenant-Id", "")
    ts = request.headers.get("X-JLMirror-Context-Ts")
    correlation_id = request.headers.get("X-JLMirror-Correlation-Id", "")
    sig = request.headers.get("X-JLMirror-Context-Sig")

    if not all([principal_id, session_digest, session_generation, ts, sig]):
        return None
    try:
        if abs(time.time() - int(ts)) > _CONTEXT_MAX_SKEW_SECONDS:
            return None
    except ValueError:
        return None
    expected = _expected_signature(
        principal_id, tenant_id, session_digest, ts, correlation_id)
    if not hmac.compare_digest(expected, sig):
        return None
    return {
        "principal_id": principal_id,
        "session_digest": session_digest,
        "session_generation": session_generation,
        "tenant_id": tenant_id or None,
        "correlation_id": correlation_id or None,
    }


async def _api_key_context(request: Request) -> dict | None:
    """Resolve an API key from Authorization: Bearer header.

    Returns a minimal context dict or None. Key auth bypasses the BFF
    session system — it is independently attributable and revocable.
    Only active, non-expired keys are accepted.
    """
    auth = request.headers.get("Authorization", "")
    if not auth.startswith("Bearer jlm_"):
        return None
    raw = auth[len("Bearer "):]
    digest = hashlib.sha256(raw.encode()).hexdigest()

    if not await _rate_ok(digest):
        return {"_rate_limited": True}

    row = None
    try:
        async with db_connection() as conn:
            cur = await conn.execute(
                """
                SELECT ak.key_id, ak.tenant_id, ak.principal_id, ak.scopes
                  FROM g1.api_keys ak
                 WHERE ak.key_digest = %s
                   AND ak.state = 'active'
                   AND (ak.expires_at IS NULL OR ak.expires_at > now())
                """,
                (digest,),
            )
            row = await cur.fetchone()
            if row:
                # Fire-and-forget last_used update (don't block on it)
                try:
                    await conn.execute(
                        "SELECT g1.g27_record_key_use(%s)", (digest,))
                    await conn.commit()
                except Exception:
                    logger.warning("g27_record_key_use failed", exc_info=True)
    except Exception:
        return None
    if row is None:
        return None
    return {
        "principal_id": row[2],
        "tenant_id": row[1],
        "session_digest": f"apikey:{row[0]}",
        "session_generation": "apikey",
        "correlation_id": telemetry.extract_correlation_id(request.headers),
        "api_key": True,
        "scopes": row[3],
    }


async def _display_token_context(request: Request) -> dict | None:
    """Resolve an X-Display-Token into a minimal authority context.

    The device token is the credential binding (§9); currentness is
    the token's own state (unretired, unexpired) plus the principal
    being active — no browser session is involved.
    """
    token = request.headers.get("X-Display-Token")
    if not token:
        return None
    digest = hashlib.sha256(token.encode()).hexdigest()
    try:
        async with db_connection() as conn:
            cur = await conn.execute(
                """
                SELECT t.principal_id, t.tenant_id
                  FROM g1.display_tokens t
                  JOIN g1.principals p USING (principal_id)
                 WHERE t.token_digest = %s
                   AND t.retired = FALSE
                   AND (t.expires_at IS NULL OR t.expires_at > now())
                   AND p.active = TRUE
                """, (digest,))
            row = await cur.fetchone()
    except RuntimeError:
        return None
    if row is None:
        return None
    return {"principal_id": row[0], "tenant_id": row[1],
            "session_digest": "", "session_generation": "",
            "correlation_id": telemetry.extract_correlation_id(
                request.headers), "display": True}


async def _portal_session_context(request: Request) -> dict | None:
    """Resolve X-Portal-Token into a minimal read-only portal context.

    Portal sessions are tenant-scoped read-only access for external clients.
    They carry no principal_id and can only reach /api/v1/portal/* routes.
    """
    token = request.headers.get("X-Portal-Token")
    if not token or not token.startswith("jlms_"):
        return None
    digest = hashlib.sha256(token.encode()).hexdigest()
    try:
        async with db_connection() as conn:
            cur = await conn.execute(
                """
                SELECT tenant_id, email
                  FROM g1.portal_session
                 WHERE token_digest = %s
                   AND expires_at > now()
                """,
                (digest,),
            )
            row = await cur.fetchone()
            if row:
                # Update last_used_at fire-and-forget
                try:
                    await conn.execute(
                        "UPDATE g1.portal_session SET last_used_at = now()"
                        " WHERE token_digest = %s",
                        (digest,),
                    )
                    await conn.commit()
                except Exception:
                    pass
    except RuntimeError:
        return None
    if row is None:
        return None
    return {
        "tenant_id": str(row[0]),
        "portal_email": row[1],
        "is_portal": True,
        "session_digest": "",
        "session_generation": "",
        "correlation_id": telemetry.extract_correlation_id(request.headers),
    }


async def _session_current(ctx: dict) -> bool:
    """Re-check durable session currentness — signed headers alone are
    never sufficient authority for protected reads."""
    try:
        async with db_connection() as conn:
            async with conn.cursor() as cur:
                await cur.execute(
                    """
                    SELECT 1 FROM g1.browser_sessions s
                    JOIN g1.principals p USING (principal_id)
                     WHERE s.handle_digest = %s
                       AND s.session_generation = %s
                       AND s.principal_id = %s
                       AND s.retired = FALSE
                       AND s.expires_at > now()
                       AND p.active = TRUE
                    """,
                    (ctx["session_digest"], ctx["session_generation"],
                     ctx["principal_id"]),
                )
                return await cur.fetchone() is not None
    except RuntimeError:
        return False  # DB unavailable — fail closed


# Path-prefix -> permission domain. GET/HEAD = read, anything else =
# operate. Route-level vocabulary lives in shared/access.py.
_SOURCE_PATH = re.compile(r"/api/v1/monitoring/sources/([^/]+)")
_DOMAIN_PREFIXES = (
    ("/api/v1/monitoring/", "monitoring"),
    ("/api/v1/alerting/", "alerting"),
    ("/api/v1/observability/", "observability"),
)


def _required_permission(path: str, method: str) -> str | None:
    for prefix, domain in _DOMAIN_PREFIXES:
        if path.startswith(prefix):
            verb = "read" if method in ("GET", "HEAD", "OPTIONS") else "operate"
            return f"{domain}:{verb}"
    if path.startswith("/api/v1/tenant/"):
        return ("tenant:read" if method in ("GET", "HEAD", "OPTIONS")
                else "tenant:admin")
    return None


@app.middleware("http")
async def verify_context(request: Request, call_next):
    """Enforce signed+current context on all /api/v1/ routes.

    Unprotected: /health, /docs, /openapi.json and the dev sandbox
    routers (kept for local exploration only).
    """
    path = request.url.path
    if not path.startswith("/api/v1/"):
        return await call_next(request)

    # G9 provider callback boundary — external callers have no
    # session; authenticity is HMAC-verified inside the endpoint.
    # It can never gain alert/ack/responsibility mutation authority.
    if path == "/api/v1/alerting/notifications/callback":
        client_ip = request.client.host if request.client else "unknown"
        if not await _ext_rate_ok(client_ip):
            return JSONResponse({"detail": "rate limit exceeded"},
                                status_code=status.HTTP_429_TOO_MANY_REQUESTS)
        return await call_next(request)

    # G34 Alertmanager ingest — external callers (Alertmanager/Prometheus)
    # carry no session; authenticity is token-verified inside the endpoint.
    # T1-4: When ALERTMANAGER_CERT_CN is configured, also verify the client
    # cert CN to ensure the request comes from the expected Alertmanager service
    # (defense-in-depth on top of the global mTLS enforced by T1-3).
    if (path.startswith("/api/v1/sources/alertmanager/")
            and path.endswith("/ingest")):
        client_ip = request.client.host if request.client else "unknown"
        if not await _ext_rate_ok(client_ip):
            return JSONResponse({"detail": "rate limit exceeded"},
                                status_code=status.HTTP_429_TOO_MANY_REQUESTS)
        if _ALERTMANAGER_CERT_CN:
            cn = _peer_cert_cn(request.scope)
            if cn is None:
                # Could not extract cert — log but allow; SSL layer already
                # verified the cert chain (fail-open for CN check only).
                logger.warning(
                    "alertmanager ingest: ALERTMANAGER_CERT_CN=%r configured "
                    "but peer cert CN could not be extracted from transport",
                    _ALERTMANAGER_CERT_CN,
                )
            elif cn != _ALERTMANAGER_CERT_CN:
                logger.warning(
                    "alertmanager ingest: rejected — cert CN %r does not match "
                    "expected %r",
                    cn, _ALERTMANAGER_CERT_CN,
                )
                return JSONResponse({"detail": "client cert CN mismatch"},
                                    status_code=status.HTTP_403_FORBIDDEN)
        return await call_next(request)

    # Portal invite redeem — public endpoint, unauthenticated by design.
    # The invite token itself is the credential; validated inside the endpoint.
    if path == "/api/v1/portal/redeem":
        return await call_next(request)

    # G15: Stripe webhook — external caller (Stripe servers); authenticated
    # by Stripe-Signature HMAC inside the endpoint. No BFF session involved.
    if path == "/api/v1/stripe/webhook":
        client_ip = request.client.host if request.client else "unknown"
        if not await _ext_rate_ok(client_ip):
            return JSONResponse({"detail": "rate limit exceeded"},
                                status_code=status.HTTP_429_TOO_MANY_REQUESTS)
        return await call_next(request)

    # Dev sandbox routes stay open for local exploration in development
    sandbox_prefixes = (
        "/api/v1/auth/", "/api/v1/fence/", "/api/v1/monitoring/",
        "/api/v1/alerting/", "/api/v1/async/", "/api/v1/observability/",
        "/api/v1/release/", "/api/v1/aiops/", "/api/v1/finops/",
        "/api/v1/companies",
    )
    ctx = _verify_bff_context(request)
    display_ctx = False
    api_key_ctx = False
    if ctx is None:
        # G27: API key bearer token — independently attributable, revocable
        ctx = await _api_key_context(request)
        if ctx is not None:
            if ctx.get("_rate_limited"):
                return JSONResponse({"state": "rate_limited"},
                                    status_code=status.HTTP_429_TOO_MANY_REQUESTS)
            api_key_ctx = True
    if ctx is None:
        # Display/TV principals authenticate via a device token —
        # independently attributable, read-only, revocable (§9).
        ctx = await _display_token_context(request)
        display_ctx = ctx is not None
    portal_ctx = False
    if ctx is None:
        # Portal sessions — external client read-only access via X-Portal-Token.
        # Restricted to /api/v1/portal/* routes (enforced below).
        ctx = await _portal_session_context(request)
        if ctx is not None:
            if not path.startswith("/api/v1/portal/"):
                return JSONResponse(
                    {"state": "forbidden", "reason": "portal token only valid for /portal routes"},
                    status_code=status.HTTP_403_FORBIDDEN,
                )
            portal_ctx = True

    # G27-ext: Per-tenant rate limiting for session-authenticated requests.
    # API keys are rate-limited inside _api_key_context (key-level, 60/min).
    # BFF sessions, display tokens, and portal sessions get tenant-level limits
    # so a single tenant cannot monopolise the shared connection pool.
    # Fail-open: a DB blip allows the request rather than blocking traffic.
    if ctx is not None and not api_key_ctx:
        tid = (ctx.get("tenant_id") or "")
        if tid:
            if portal_ctx:
                _rk, _rl = f"portal:{tid}", _PORTAL_RATE_LIMIT_RPM
            elif display_ctx:
                _rk, _rl = f"disp:{tid}", _DISPLAY_RATE_LIMIT_RPM
            else:
                _rk, _rl = f"tid:{tid}", _SESSION_RATE_LIMIT_RPM
            if not await _rate_window_ok(_rk, _rl):
                return JSONResponse({"state": "rate_limited"},
                                    status_code=status.HTTP_429_TOO_MANY_REQUESTS)

    # Dev sandbox is open only to ANONYMOUS local exploration — a
    # presented credential (signed ctx or display token) always gets
    # gated, never upgraded to sandbox trust.
    # Requires explicit DEV_AUTH_BYPASS=true opt-in (never on in production).
    if (settings.is_development
            and settings.dev_auth_bypass
            and path.startswith(sandbox_prefixes)
            and ctx is None):
        logger.warning("sandbox passthrough: unauthenticated request allowed for %s", path)
        return await call_next(request)

    if ctx is None:
        return JSONResponse({"state": "unauthenticated"},
                            status_code=status.HTTP_401_UNAUTHORIZED)
    # API key, display token and portal session contexts are self-contained
    if not display_ctx and not api_key_ctx and not portal_ctx and not await _session_current(ctx):
        return JSONResponse({"state": "forbidden"},
                            status_code=status.HTTP_403_FORBIDDEN)

    # Deny-by-default permission gate (canonical access model):
    # domain/method -> required permission; effective authority =
    # membership role ∪ delegated grants ∪ platform capability.
    required = _required_permission(path, request.method)
    if required and ctx.get("tenant_id"):
        # API key scope gate: key scopes constrain the principal's role perms.
        if api_key_ctx:
            scopes = ctx.get("scopes") or []
            scope_ok = (required in scopes or
                        (required.endswith(":read") and "read" in scopes))
            if not scope_ok:
                return JSONResponse({"state": "forbidden", "reason": "scope"},
                                    status_code=status.HTTP_403_FORBIDDEN)
        async with db_connection() as conn:
            perms = await access.effective_permissions(
                conn, ctx["principal_id"], ctx["tenant_id"])
            # Resource-scope refinement: delegated grants may
            # restrict authority to named monitoring sources.
            source_match = _SOURCE_PATH.search(path)
            if source_match:
                allowed = await access.allowed_source_ids(
                    conn, ctx["principal_id"], ctx["tenant_id"])
                if allowed is not None and \
                        source_match.group(1) not in allowed:
                    return JSONResponse({"state": "forbidden"},
                                        status_code=status.HTTP_403_FORBIDDEN)
        if required not in perms:
            return JSONResponse({"state": "forbidden"},
                                status_code=status.HTTP_403_FORBIDDEN)

    request.state.jlmirror_context = ctx
    with telemetry.bind(
            correlation_id=ctx.get("correlation_id")
            or telemetry.new_correlation_id(),
            tenant_id=ctx.get("tenant_id"),
            principal_id=ctx.get("principal_id")):
        response = await call_next(request)
    response.headers["X-Correlation-Id"] = (
        telemetry.current_correlation_id() or "")
    return response


async def _apm_write(
    method: str, path: str, status_code: int, duration_ms: float,
    tenant_id: Optional[str], principal_id: Optional[str],
    trace_id: Optional[str] = None,
) -> None:
    try:
        async with asyncio.timeout(5.0):
            async with db_connection() as conn:
                await conn.execute(
                    "INSERT INTO g1.apm_request_log"
                    " (method, path, status_code, duration_ms, tenant_id, principal_id, trace_id)"
                    " VALUES (%s, %s, %s, %s, %s, %s, %s)",
                    (method, path, status_code, duration_ms, tenant_id, principal_id, trace_id),
                )
                await conn.commit()
    except Exception:
        pass


@app.middleware("http")
async def apm_middleware(request: Request, call_next) -> Response:
    start = time.perf_counter()
    response = await call_next(request)
    if request.url.path.startswith("/api/"):
        duration_ms = (time.perf_counter() - start) * 1000
        ctx = getattr(request.state, "jlmirror_context", None)
        if duration_ms > _SLOW_REQUEST_MS:
            logger.warning(
                "slow_request",
                extra={
                    "method": request.method,
                    "path": request.url.path,
                    "duration_ms": round(duration_ms, 2),
                    "status_code": response.status_code,
                    "tenant_id": ctx.get("tenant_id") if ctx else None,
                    "trace_id": ctx.get("correlation_id") if ctx else None,
                },
            )
        asyncio.create_task(_apm_write(
            request.method,
            request.url.path,
            response.status_code,
            round(duration_ms, 2),
            ctx.get("tenant_id") if ctx else None,
            ctx.get("principal_id") if ctx else None,
            ctx.get("correlation_id") if ctx else None,
        ))
    return response


# ---------------------------------------------------------------------------
# G1 protected endpoints
# ---------------------------------------------------------------------------


# ---------------------------------------------------------------------------
# Dev webhook sink — real HTTP delivery target for the outbox
# dispatcher (proves the wire path end-to-end; production = broker).
# Internal-only route, dev-gated.
# ---------------------------------------------------------------------------


@app.post("/dev/outbox-sink", tags=["dev"])
async def dev_outbox_sink(request: Request) -> dict:
    if not settings.is_development:
        return JSONResponse({"state": "forbidden"}, status_code=403)
    envelope = await request.json()
    async with db_connection() as conn:
        await conn.execute(
            """
            INSERT INTO g1.webhook_delivery
                (message_id, contract_name, correlation_id, envelope)
            VALUES (%s, %s, %s, %s::jsonb)
            """,
            (envelope.get("message_id", ""),
             envelope.get("contract_name", ""),
             envelope.get("correlation_id", ""),
             json.dumps(envelope)))
        await conn.commit()
    return {"received": True, "message_id": envelope.get("message_id")}


@app.get("/dev/outbox-sink", tags=["dev"])
async def dev_outbox_sink_list(limit: int = 50) -> list:
    if not settings.is_development:
        return JSONResponse({"state": "forbidden"}, status_code=403)
    async with db_connection() as conn:
        cur = await conn.execute(
            """
            SELECT delivery_id, received_at, message_id, contract_name,
                   correlation_id
              FROM g1.webhook_delivery
             ORDER BY delivery_id DESC LIMIT %s
            """, (min(limit, 200),))
        rows = await cur.fetchall()
    return [{"delivery_id": r[0], "received_at": r[1].isoformat(),
             "message_id": r[2], "contract_name": r[3],
             "correlation_id": r[4]} for r in rows]


@app.get("/api/v1/me", tags=["g1"])
async def whoami(request: Request) -> dict:
    """Current authenticated principal + bound tenant context."""
    ctx = request.state.jlmirror_context
    return {
        "principal_id": ctx["principal_id"],
        "tenant_id": ctx["tenant_id"],
        "environment": settings.environment,
    }


# ---------------------------------------------------------------------------
# Routers (dev sandbox — domain package exposure)
# ---------------------------------------------------------------------------

app.add_middleware(_slo.SloMiddleware)

app.include_router(alertmanager_ingest.router)
app.include_router(api_keys.router)
app.include_router(infra.router)
app.include_router(kb.router)
app.include_router(authority.router)
app.include_router(automation.router)
app.include_router(reports.router)
app.include_router(billing.router)
app.include_router(branding.router)
app.include_router(changes.router)
app.include_router(monitoring.router)
app.include_router(async_ops.router)
app.include_router(observability.router)
app.include_router(release.router)
app.include_router(alerting.router)
app.include_router(escalation.router)
app.include_router(human_ops.router)
app.include_router(itsm.router)
app.include_router(incident_response.router)
app.include_router(notifications.router)
app.include_router(onboarding.router)
app.include_router(platform.router)
app.include_router(tenant.router)
app.include_router(aiops.router)
app.include_router(finops.router)
app.include_router(executive.router)
app.include_router(maintenance.router)
app.include_router(sla.router)
app.include_router(status_page.router)
app.include_router(status_page._public_router)
app.include_router(noc_stream.router)
app.include_router(msp.router)
app.include_router(bugreport.router)
app.include_router(client_companies.router)
app.include_router(layout.router)
app.include_router(synthetic.router)
app.include_router(oncall.router)
app.include_router(account_security.router)
app.include_router(account_security._public_mfa_router)
app.include_router(me.router)
app.include_router(config_drift.router)
app.include_router(security_audit.router)
app.include_router(feature_flags.router)
app.include_router(tenant_settings.router)
app.include_router(apm.router)
app.include_router(push.router)
app.include_router(client_portal.router)
app.include_router(portal_invites.router)
app.include_router(helpdesk.router)
app.include_router(user_admin.router)
app.include_router(logs.router)
app.include_router(webhooks.router)
app.include_router(contracts.router)
app.include_router(capacity.router)
app.include_router(backup.router)
app.include_router(firewall.router)
app.include_router(k8s.router)
app.include_router(correlation.router)
app.include_router(discovery.router)
app.include_router(data_transfer.router)
app.include_router(sql_console.router)
app.include_router(chatops.router)
app.include_router(patches.router)
app.include_router(assets.router)
app.include_router(workflows.router)
app.include_router(marketplace.router)
app.include_router(audit.router)
app.include_router(stripe_webhooks.router)


@app.get("/metrics", tags=["health"])
async def prometheus_metrics() -> Response:
    """Prometheus-compatible scrape endpoint (internal-only — the BFF
    is the public boundary and does not proxy this path)."""
    db: dict = {}
    try:
        async with db_connection() as conn:
            cur = await conn.execute(
                "SELECT monitoring.ops_metrics()")
            row = await cur.fetchone()
            db = row[0] if row and row[0] else {}
    except Exception:
        logger.exception("metrics: ops_metrics query failed")
    return Response(content=_metrics.render(db),
                    media_type=_metrics.CONTENT_TYPE)


@app.get("/health", tags=["health"])
async def health_liveness() -> dict:
    return {"status": "ok", "environment": settings.environment}


@app.get("/", tags=["root"])
async def root() -> dict:
    """Service metadata."""
    return {
        "service": "ReadyJLMirror",
        "version": "0.1.0",
        "environment": settings.environment,
        "api_version": settings.api_version,
    }


@app.get("/health/ready", tags=["health"])
async def health_readiness() -> JSONResponse:
    """Readiness with declared failure modes (ADR-017).

    - database: authoritative -> fail closed (not_ready / 503)
    - worker pipeline: stale heartbeat -> degraded (200) — the API
      still serves reads; fresh monitoring data is what lags.
    """
    deps: dict = {}
    degraded = False

    db_ready = await check_db_ready()
    deps["database"] = {
        "state": "ok" if db_ready else "unavailable",
        "mode": "fail_closed"}
    if not db_ready:
        return JSONResponse(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            content={"status": "not_ready", "dependencies": deps,
                     "environment": settings.environment})

    worker_dep = {"state": "ok", "mode": "degraded"}
    try:
        async with db_connection() as conn:
            cur = await conn.execute(
                "SELECT worker_id, seconds_stale, alive"
                " FROM monitoring.worker_alive(%s)",
                (settings.worker_poll_interval_seconds * 4,))
            rows = await cur.fetchall()
        if not rows or not all(r[2] for r in rows):
            worker_dep["state"] = "stale"
            degraded = True
        else:
            worker_dep["seconds_stale"] = max(r[1] for r in rows)
    except Exception:
        worker_dep["state"] = "unknown"
        degraded = True
    deps["workers"] = worker_dep

    return JSONResponse(
        status_code=status.HTTP_200_OK,
        content={
            "status": "degraded" if degraded else "ready",
            "dependencies": deps,
            "environment": settings.environment,
        },
    )


def _mtls_kwargs() -> dict:
    """mTLS on the internal BFF→API boundary.

    Production: required automatically when cert paths are set. Startup
    fails if any path is missing — mTLS is not optional in production.

    Development: opt-in via API_MTLS=1 + cert paths (keeps local dev
    working without certificates). API_MTLS=0 or unset → plain HTTP.

    Callers that must present a client cert:
      - BFF (BFF_CLIENT_CERT_FILE / BFF_CLIENT_KEY_FILE)
      - Prometheus scraper (worker-cert.pem — see prometheus.yml)
      - Alertmanager webhook (alertmanager-cert.pem — T1-4)
    """
    cert = os.environ.get("API_TLS_CERT_FILE", "").strip()
    key = os.environ.get("API_TLS_KEY_FILE", "").strip()
    ca = os.environ.get("API_CA_FILE", "").strip()

    if settings.is_production:
        if not (cert and key and ca):
            raise RuntimeError(
                "mTLS is required in production. "
                "Set API_TLS_CERT_FILE, API_TLS_KEY_FILE, and API_CA_FILE."
            )
    else:
        # Dev: opt-in only
        if os.environ.get("API_MTLS", "").strip().lower() not in ("1", "true", "yes"):
            return {}
        if not (cert and key and ca):
            raise RuntimeError(
                "API_MTLS=1 requires API_TLS_CERT_FILE, API_TLS_KEY_FILE "
                "and API_CA_FILE"
            )

    return {
        "ssl_certfile": cert,
        "ssl_keyfile": key,
        "ssl_ca_certs": ca,
        "ssl_cert_reqs": 2,  # ssl.CERT_REQUIRED — no client cert = handshake fails
    }


def run() -> None:
    import uvicorn

    telemetry.configure_structured_logging(settings.log_level)
    uvicorn.run(
        "api.main:app",
        host=settings.api_host,
        port=settings.api_port,
        reload=settings.is_development,
        **_mtls_kwargs(),
    )


if __name__ == "__main__":
    run()
