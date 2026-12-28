"""G28 White-label Branding — per-tenant visual identity.

Operators configure brand_name, brand_color, and logo_url via PUT.
The shell fetches GET on login and applies CSS variables.
"""

from __future__ import annotations

import re

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, Field

from api.routers.monitoring import _authoritative_tenant
from shared import access
from shared.audit import record_audit_event
from shared.db import db_connection, db_tenant_connection

router = APIRouter(prefix="/api/v1/platform", tags=["branding"])

_HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


class BrandingConfig(BaseModel):
    brand_name: str | None = Field(None, max_length=255)
    brand_color: str | None = Field(None, max_length=16)
    logo_url: str | None = Field(None, max_length=2048)


@router.get("/branding")
async def get_branding(request: Request, tenant_id: str | None = None) -> dict:
    tenant = _authoritative_tenant(request, tenant_id)
    async with db_tenant_connection(tenant) as conn:
        cur = await conn.execute(
            """
            SELECT brand_name, brand_color, logo_url, updated_at
              FROM g1.tenant_branding
             WHERE tenant_id = %s
            """,
            (tenant,),
        )
        row = await cur.fetchone()
    if row is None:
        return {"configured": False}
    return {
        "configured": True,
        "brand_name": row[0],
        "brand_color": row[1],
        "logo_url": row[2],
        "updated_at": row[3].isoformat(),
    }


async def _require_admin(request: Request, tenant: str) -> None:
    ctx = getattr(request.state, "jlmirror_context", None) or {}
    principal_id = ctx.get("principal_id")
    if not principal_id:
        raise HTTPException(status_code=403, detail="authentication required")
    async with db_connection() as conn:
        perms = await access.effective_permissions(conn, principal_id, tenant)
    if "tenant:admin" not in perms:
        raise HTTPException(status_code=403, detail="tenant:admin permission required")


@router.put("/branding", status_code=status.HTTP_200_OK)
async def upsert_branding(
    request: Request,
    body: BrandingConfig,
    tenant_id: str | None = None,
) -> dict:
    tenant = _authoritative_tenant(request, tenant_id)
    await _require_admin(request, tenant)
    principal_id = (getattr(request.state, "jlmirror_context", None) or {}).get("principal_id", "")

    if body.brand_color is not None and not _HEX_RE.match(body.brand_color):
        raise HTTPException(
            status_code=422,
            detail="brand_color must be a 6-digit hex color (e.g. #6366f1)",
        )
    if body.brand_name is not None and len(body.brand_name.strip()) > 80:
        raise HTTPException(status_code=422, detail="brand_name too long (max 80)")
    if body.logo_url is not None and len(body.logo_url) > 2048:
        raise HTTPException(status_code=422, detail="logo_url too long (max 2048)")

    name = body.brand_name.strip() if body.brand_name else None
    async with db_tenant_connection(tenant) as conn:
        await conn.execute(
            """
            INSERT INTO g1.tenant_branding
                (tenant_id, brand_name, brand_color, logo_url, updated_at)
            VALUES (%s, %s, %s, %s, now())
            ON CONFLICT (tenant_id) DO UPDATE
            SET brand_name  = EXCLUDED.brand_name,
                brand_color = EXCLUDED.brand_color,
                logo_url    = EXCLUDED.logo_url,
                updated_at  = now()
            """,
            (tenant, name, body.brand_color, body.logo_url),
        )
        await record_audit_event(
            conn, tenant,
            action="branding.config.updated",
            actor_kind="principal", actor_id=principal_id,
            subject_type="tenant_branding", subject_id=tenant,
            detail={"brand_name": name, "brand_color": body.brand_color},
        )
        await conn.commit()
    return {
        "configured": True,
        "brand_name": name,
        "brand_color": body.brand_color,
        "logo_url": body.logo_url,
    }
