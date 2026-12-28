"""Per-user preferences — timezone and date_format override.

Effective value = user pref (if set) → tenant setting → hardcoded default.
Endpoint: GET/PUT /api/v1/me/preferences
Auth: any authenticated principal (reads/writes own row only).
"""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from shared.audit import record_audit_event
from shared.db import db_tenant_connection

router = APIRouter(prefix="/api/v1/me", tags=["me"])

_DEFAULT_TIMEZONE = "America/Sao_Paulo"
_DEFAULT_DATE_FORMAT = "DD/MM/YYYY"


def _ctx(request: Request) -> dict:
    ctx = getattr(request.state, "jlmirror_context", None)
    if not ctx:
        raise HTTPException(status_code=401, detail="Unauthenticated")
    return ctx


@router.get("/preferences")
async def get_preferences(request: Request) -> dict:
    """Return effective timezone and date_format for the current user.

    Merges: user override → tenant setting → hardcoded default.
    Also returns whether each value is a user override or tenant/default.
    """
    ctx = _ctx(request)
    tenant_id = ctx["tenant_id"]
    principal_id = ctx["principal_id"]

    async with db_tenant_connection(tenant_id) as conn:
        # Tenant settings
        cur = await conn.execute(
            "SELECT timezone, date_format FROM g1.tenant_settings WHERE tenant_id = %s",
            (tenant_id,))
        ts_row = await cur.fetchone()
        tenant_tz = (ts_row[0] if ts_row else None) or _DEFAULT_TIMEZONE
        tenant_fmt = (ts_row[1] if ts_row else None) or _DEFAULT_DATE_FORMAT

        # User overrides
        cur2 = await conn.execute(
            "SELECT timezone, date_format FROM g1.user_preferences"
            " WHERE tenant_id = %s AND principal_id = %s",
            (tenant_id, principal_id))
        up_row = await cur2.fetchone()

    user_tz = up_row[0] if up_row else None
    user_fmt = up_row[1] if up_row else None

    return {
        "timezone": user_tz or tenant_tz,
        "date_format": user_fmt or tenant_fmt,
        "timezone_source": "user" if user_tz else "tenant",
        "date_format_source": "user" if user_fmt else "tenant",
        "tenant_timezone": tenant_tz,
        "tenant_date_format": tenant_fmt,
        "user_timezone": user_tz,
        "user_date_format": user_fmt,
    }


class PreferencesUpdate(BaseModel):
    timezone: str | None = Field(None, max_length=64)
    date_format: str | None = Field(None, max_length=64)


@router.put("/preferences")
async def update_preferences(request: Request, body: PreferencesUpdate) -> dict:
    """Save user-level overrides. Pass null to clear and fall back to tenant."""
    ctx = _ctx(request)
    tenant_id = ctx["tenant_id"]
    principal_id = ctx["principal_id"]

    async with db_tenant_connection(tenant_id) as conn:
        await conn.execute(
            """
            INSERT INTO g1.user_preferences (tenant_id, principal_id, timezone, date_format)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (tenant_id, principal_id) DO UPDATE
               SET timezone    = EXCLUDED.timezone,
                   date_format = EXCLUDED.date_format,
                   updated_at  = now()
            """,
            (tenant_id, principal_id, body.timezone, body.date_format))
        await record_audit_event(
            conn, tenant_id,
            action="me.preferences.updated",
            actor_kind="principal", actor_id=principal_id,
            subject_type="user_preferences", subject_id=principal_id,
            detail={"timezone": body.timezone, "date_format": body.date_format},
        )
        await conn.commit()

    return {"saved": True, "timezone": body.timezone, "date_format": body.date_format}
