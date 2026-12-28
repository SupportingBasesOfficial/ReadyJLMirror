"""Tenant Settings — SMTP, notification preferences, timezone.

Branding (logo, colors) is managed separately via /api/v1/platform/branding.
Requires tenant:admin.
"""

from __future__ import annotations

import smtplib
import email.mime.text
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, EmailStr, Field

from shared import access
from shared.audit import record_audit_event
from shared.db import db_connection, db_tenant_connection
from shared.smtp_crypto import decrypt_password, encrypt_password
from shared.ssrf import validate_outbound_url_async

router = APIRouter(prefix="/api/v1/tenant-settings", tags=["tenant-settings"])

_DEFAULTS: dict[str, Any] = {
    "smtp_host": None,
    "smtp_port": 587,
    "smtp_user": None,
    "smtp_password": None,
    "smtp_from_name": None,
    "smtp_from_email": None,
    "smtp_tls": True,
    "notify_on_alert_critical": True,
    "notify_on_incident_open": True,
    "notify_on_sla_breach": True,
    "timezone": "America/Sao_Paulo",
    "date_format": "DD/MM/YYYY",
}


async def _require_admin(request: Request) -> tuple[str, str]:
    ctx = getattr(request.state, "jlmirror_context", None) or {}
    principal_id = ctx.get("principal_id")
    tenant_id = ctx.get("tenant_id")
    if not principal_id or not tenant_id:
        raise HTTPException(status_code=403, detail="tenant context required")
    async with db_connection() as conn:
        perms = await access.effective_permissions(conn, principal_id, tenant_id)
    if "tenant:admin" not in perms:
        raise HTTPException(status_code=403, detail="tenant:admin required")
    return tenant_id, principal_id


def _mask(row: dict) -> dict:
    if row.get("smtp_password"):
        row["smtp_password"] = "••••••"
    return row


@router.get("")
async def get_settings(request: Request) -> dict:
    tenant, _ = await _require_admin(request)
    async with db_tenant_connection(tenant) as conn:
        cur = await conn.execute(
            "SELECT * FROM g1.tenant_settings WHERE tenant_id = %s",
            (tenant,),
        )
        row = await cur.fetchone()
    if row is None:
        return {**_DEFAULTS, "tenant_id": tenant}
    cols = [d[0] for d in cur.description]
    return _mask(dict(zip(cols, row)))


class SettingsUpdate(BaseModel):
    smtp_host: str | None = Field(None, max_length=255)
    smtp_port: int | None = None
    smtp_user: str | None = Field(None, max_length=255)
    smtp_password: str | None = Field(None, max_length=512)
    smtp_from_name: str | None = Field(None, max_length=255)
    smtp_from_email: str | None = Field(None, max_length=255)
    smtp_tls: bool | None = None
    notify_on_alert_critical: bool | None = None
    notify_on_incident_open: bool | None = None
    notify_on_sla_breach: bool | None = None
    timezone: str | None = Field(None, max_length=64)
    date_format: str | None = Field(None, max_length=64)


@router.put("")
async def update_settings(request: Request, body: SettingsUpdate) -> dict:
    tenant, actor = await _require_admin(request)
    data = body.model_dump(exclude_none=True)
    if not data:
        raise HTTPException(status_code=400, detail="no fields to update")

    if "smtp_password" in data:
        stored, was_enc = encrypt_password(data["smtp_password"])
        data["smtp_password"] = stored
        data["smtp_password_encrypted"] = was_enc

    set_clause = ", ".join(f"{k} = %s" for k in data)

    async with db_tenant_connection(tenant) as conn:
        await conn.execute(
            f"""
            INSERT INTO g1.tenant_settings (tenant_id, {", ".join(data)}, updated_by)
            VALUES (%s, {", ".join(["%s"] * len(data))}, %s)
            ON CONFLICT (tenant_id) DO UPDATE SET
              {set_clause},
              updated_at = NOW(),
              updated_by = %s
            """,
            [tenant] + list(data.values()) + [actor] + list(data.values()) + [actor],
        )
        await record_audit_event(conn, "platform",
            action="tenant.settings.updated",
            actor_kind="principal", actor_id=actor,
            subject_type="tenant_settings", subject_id=tenant,
            detail={"fields": list(data.keys())})
        await conn.commit()

    return await get_settings(request)


@router.get("/usage")
async def get_usage(request: Request) -> dict:
    tenant, _ = await _require_admin(request)
    async with db_tenant_connection(tenant) as conn:
        cur = await conn.execute(
            "SELECT COUNT(*) FROM monitoring.monitoring_source WHERE tenant_id = %s",
            (tenant,),
        )
        devices = (await cur.fetchone())[0]

        cur = await conn.execute(
            """
            SELECT COUNT(*) FROM g1.principals p
              JOIN g1.tenant_memberships tm ON tm.principal_id = p.principal_id
             WHERE tm.tenant_id = %s AND p.active = TRUE
            """,
            (tenant,),
        )
        users = (await cur.fetchone())[0]

        cur = await conn.execute(
            """
            SELECT COUNT(*) FROM g1.automation_run
             WHERE tenant_id = %s AND started_at >= now() - interval '30 days'
            """,
            (tenant,),
        )
        runs_30d = (await cur.fetchone())[0]

        cur = await conn.execute(
            "SELECT COUNT(*) FROM g1.client_companies WHERE tenant_id = %s",
            (tenant,),
        )
        companies = (await cur.fetchone())[0]

        cur = await conn.execute(
            """
            SELECT pq.quota_key, pq.quota_value
              FROM g1.tenants t
              JOIN g1.commercial_accounts ca ON ca.organization_id = t.organization_id
              JOIN g1.contracts c ON c.account_id = ca.account_id AND c.state = 'active'
              JOIN g1.plan_quotas pq ON pq.plan_id = c.plan_ref
             WHERE t.tenant_id = %s
               AND pq.quota_key IN ('max_devices', 'max_users')
            """,
            (tenant,),
        )
        quotas = {r[0]: r[1] for r in await cur.fetchall()}

    return {
        "devices":          {"current": devices,   "limit": quotas.get("max_devices", -1)},
        "users":            {"current": users,     "limit": quotas.get("max_users",   -1)},
        "automation_runs_30d": {"current": runs_30d, "limit": -1},
        "client_companies": {"current": companies, "limit": -1},
    }


class SmtpTestBody(BaseModel):
    to_email: EmailStr


@router.post("/smtp/test")
async def test_smtp(request: Request, body: SmtpTestBody) -> dict:
    tenant, _ = await _require_admin(request)
    async with db_tenant_connection(tenant) as conn:
        cur = await conn.execute(
            "SELECT smtp_host, smtp_port, smtp_user, smtp_password, "
            "smtp_from_name, smtp_from_email, smtp_tls, smtp_password_encrypted "
            "FROM g1.tenant_settings WHERE tenant_id = %s",
            (tenant,),
        )
        row = await cur.fetchone()

    if row is None or not row[0]:
        raise HTTPException(status_code=400, detail="SMTP not configured")

    host, port, user, pwd_stored, from_name, from_email, use_tls, pwd_enc = row
    ssrf_err = await validate_outbound_url_async(f"https://{host}/")
    if ssrf_err:
        raise HTTPException(status_code=422, detail=f"smtp_host blocked: {ssrf_err}")
    try:
        password = decrypt_password(pwd_stored or "", bool(pwd_enc))
    except ValueError as exc:
        raise HTTPException(status_code=500, detail=f"SMTP password decryption error: {exc}") from exc
    try:
        msg = email.mime.text.MIMEText("Este é um email de teste do JLMirror.")
        msg["Subject"] = "Teste SMTP — JLMirror"
        msg["From"] = f"{from_name or 'JLMirror'} <{from_email}>"
        msg["To"] = body.to_email

        if use_tls:
            server = smtplib.SMTP_SSL(host, port, timeout=10)
        else:
            server = smtplib.SMTP(host, port, timeout=10)
            server.starttls()

        if user and password:
            server.login(user, password)
        server.sendmail(from_email, [body.to_email], msg.as_string())
        server.quit()
        return {"success": True}
    except Exception as exc:
        return {"success": False, "error": str(exc)}
