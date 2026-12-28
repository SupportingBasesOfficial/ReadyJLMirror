"""G35 Infrastructure Governance API — certificates and assets."""

from __future__ import annotations

import uuid
from typing import Optional

from fastapi import APIRouter, HTTPException, Request, status
from fastapi.responses import Response
from pydantic import BaseModel, Field

from shared.audit import record_audit_event
from shared.db import db_tenant_connection

router = APIRouter(prefix="/api/v1/infra", tags=["infra"])

_VALID_ASSET_TYPES = {
    "server", "vm", "container", "network",
    "storage", "database", "service", "other",
}
_VALID_STATUSES = {"active", "inactive", "decommissioned", "maintenance"}


def _require_tenant(request: Request) -> str:
    tid = (getattr(request.state, "jlmirror_context", None) or {}).get("tenant_id")
    if not tid:
        raise HTTPException(status_code=403, detail="tenant context required")
    return tid


def _require_principal(request: Request) -> str:
    return (getattr(request.state, "jlmirror_context", None) or {}).get("principal_id", "")


# ── Certificate tracker ────────────────────────────────────────────────────


class CreateCert(BaseModel):
    domain: str = Field(..., max_length=255)
    port: int = 443
    alert_days: int = 30


@router.get("/certs")
async def list_certs(request: Request) -> list:
    tenant_id = _require_tenant(request)
    async with db_tenant_connection(tenant_id) as conn:
        rows = await conn.execute(
            """
            SELECT cert_id, domain, port, expires_at, issuer,
                   fingerprint_sha256, last_checked_at, state,
                   error_detail, alert_days, check_enabled, created_at
              FROM g1.cert_tracker
             WHERE tenant_id = %s
             ORDER BY domain, port
            """,
            (tenant_id,),
        )
        cols = [d[0] for d in rows.description]
        return [dict(zip(cols, r)) for r in await rows.fetchall()]


@router.post("/certs", status_code=status.HTTP_201_CREATED)
async def create_cert(request: Request, body: CreateCert) -> dict:
    tenant_id = _require_tenant(request)
    principal_id = _require_principal(request)
    domain = body.domain.strip().lower()
    if not domain:
        raise HTTPException(status_code=422, detail="domain is required")
    if not (1 <= body.port <= 65535):
        raise HTTPException(status_code=422, detail="port must be 1-65535")
    if not (1 <= body.alert_days <= 365):
        raise HTTPException(status_code=422, detail="alert_days must be 1-365")

    cert_id = f"cert:{uuid.uuid4()}"
    async with db_tenant_connection(tenant_id) as conn:
        try:
            await conn.execute(
                """
                INSERT INTO g1.cert_tracker
                    (cert_id, tenant_id, domain, port, alert_days)
                VALUES (%s, %s, %s, %s, %s)
                """,
                (cert_id, tenant_id, domain, body.port, body.alert_days),
            )
            await record_audit_event(
                conn, tenant_id,
                action="infra.cert.created",
                actor_kind="principal", actor_id=principal_id,
                subject_type="cert_tracker", subject_id=cert_id,
                detail={"domain": domain, "port": body.port},
            )
            await conn.commit()
        except Exception as exc:
            await conn.rollback()
            if "unique" in str(exc).lower():
                raise HTTPException(
                    status_code=409,
                    detail=f"{domain}:{body.port} already tracked",
                )
            raise
    return {"cert_id": cert_id, "domain": domain, "port": body.port}


@router.post("/certs/{cert_id}/recheck", status_code=status.HTTP_202_ACCEPTED)
async def recheck_cert(request: Request, cert_id: str) -> dict:
    """Mark the certificate for an immediate re-check on the next worker cycle."""
    tenant_id = _require_tenant(request)
    principal_id = _require_principal(request)
    async with db_tenant_connection(tenant_id) as conn:
        row = await conn.execute(
            "SELECT cert_id FROM g1.cert_tracker "
            "WHERE tenant_id=%s AND cert_id=%s AND check_enabled=true",
            (tenant_id, cert_id),
        )
        if await row.fetchone() is None:
            raise HTTPException(status_code=404,
                                detail="cert not found or check disabled")
        await conn.execute(
            "UPDATE g1.cert_tracker SET last_checked_at=NULL, updated_at=now() "
            "WHERE cert_id=%s",
            (cert_id,),
        )
        await record_audit_event(
            conn, tenant_id,
            action="infra.cert.recheck_queued",
            actor_kind="principal", actor_id=principal_id,
            subject_type="cert_tracker", subject_id=cert_id,
            detail={},
        )
        await conn.commit()
    return {"cert_id": cert_id, "status": "recheck_queued"}


@router.delete("/certs/{cert_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_cert(request: Request, cert_id: str) -> Response:
    tenant_id = _require_tenant(request)
    principal_id = _require_principal(request)
    async with db_tenant_connection(tenant_id) as conn:
        row = await conn.execute(
            "SELECT cert_id FROM g1.cert_tracker "
            "WHERE tenant_id=%s AND cert_id=%s",
            (tenant_id, cert_id),
        )
        if await row.fetchone() is None:
            raise HTTPException(status_code=404, detail="cert not found")
        await conn.execute(
            "UPDATE g1.cert_tracker SET check_enabled=false, updated_at=now() "
            "WHERE cert_id=%s",
            (cert_id,),
        )
        await record_audit_event(
            conn, tenant_id,
            action="infra.cert.disabled",
            actor_kind="principal", actor_id=principal_id,
            subject_type="cert_tracker", subject_id=cert_id,
            detail={},
        )
        await conn.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ── Asset inventory ────────────────────────────────────────────────────────


class CreateAsset(BaseModel):
    name: str = Field(..., max_length=255)
    asset_type: str = Field("other", max_length=64)
    status: str = Field("active", max_length=64)
    ip_address: Optional[str] = Field(None, max_length=64)
    location: Optional[str] = Field(None, max_length=255)
    owner: Optional[str] = Field(None, max_length=255)


class UpdateAsset(BaseModel):
    name: Optional[str] = Field(None, max_length=255)
    asset_type: Optional[str] = Field(None, max_length=64)
    status: Optional[str] = Field(None, max_length=64)
    ip_address: Optional[str] = Field(None, max_length=64)
    location: Optional[str] = Field(None, max_length=255)
    owner: Optional[str] = Field(None, max_length=255)


@router.get("/assets")
async def list_assets(request: Request) -> list:
    tenant_id = _require_tenant(request)
    async with db_tenant_connection(tenant_id) as conn:
        rows = await conn.execute(
            """
            SELECT asset_id, name, asset_type, status, ip_address,
                   location, owner, tags, metadata, created_at, updated_at
              FROM g1.infra_asset
             WHERE tenant_id = %s
             ORDER BY asset_type, name
            """,
            (tenant_id,),
        )
        cols = [d[0] for d in rows.description]
        return [dict(zip(cols, r)) for r in await rows.fetchall()]


@router.post("/assets", status_code=status.HTTP_201_CREATED)
async def create_asset(request: Request, body: CreateAsset) -> dict:
    tenant_id = _require_tenant(request)
    principal_id = _require_principal(request)
    name = body.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="name is required")
    if len(name) > 200:
        raise HTTPException(status_code=422, detail="name max 200 chars")
    if body.asset_type not in _VALID_ASSET_TYPES:
        raise HTTPException(
            status_code=422,
            detail=f"asset_type must be one of {sorted(_VALID_ASSET_TYPES)}",
        )
    if body.status not in _VALID_STATUSES:
        raise HTTPException(
            status_code=422,
            detail=f"status must be one of {sorted(_VALID_STATUSES)}",
        )

    asset_id = f"asset:{uuid.uuid4()}"
    async with db_tenant_connection(tenant_id) as conn:
        await conn.execute(
            """
            INSERT INTO g1.infra_asset
                (asset_id, tenant_id, name, asset_type, status,
                 ip_address, location, owner)
            VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
            """,
            (
                asset_id, tenant_id, name, body.asset_type, body.status,
                body.ip_address, body.location, body.owner,
            ),
        )
        await record_audit_event(
            conn, tenant_id,
            action="infra.asset.created",
            actor_kind="principal", actor_id=principal_id,
            subject_type="infra_asset", subject_id=asset_id,
            detail={"name": name, "asset_type": body.asset_type},
        )
        await conn.commit()
    return {"asset_id": asset_id, "name": name}


@router.put("/assets/{asset_id}")
async def update_asset(
    request: Request, asset_id: str, body: UpdateAsset
) -> dict:
    tenant_id = _require_tenant(request)
    principal_id = _require_principal(request)
    if body.asset_type and body.asset_type not in _VALID_ASSET_TYPES:
        raise HTTPException(status_code=422, detail="invalid asset_type")
    if body.status and body.status not in _VALID_STATUSES:
        raise HTTPException(status_code=422, detail="invalid status")

    async with db_tenant_connection(tenant_id) as conn:
        row = await conn.execute(
            "SELECT asset_id FROM g1.infra_asset "
            "WHERE tenant_id=%s AND asset_id=%s",
            (tenant_id, asset_id),
        )
        if await row.fetchone() is None:
            raise HTTPException(status_code=404, detail="asset not found")

        fields: list[str] = []
        values: list = []
        for col in ("name", "asset_type", "status", "ip_address", "location", "owner"):
            val = getattr(body, col)
            if val is not None:
                fields.append(f"{col} = %s")
                values.append(val)

        if fields:
            fields.append("updated_at = now()")
            values.append(asset_id)
            await conn.execute(
                f"UPDATE g1.infra_asset SET {', '.join(fields)} "
                "WHERE asset_id = %s",
                values,
            )
            await record_audit_event(
                conn, tenant_id,
                action="infra.asset.updated",
                actor_kind="principal", actor_id=principal_id,
                subject_type="infra_asset", subject_id=asset_id,
                detail={},
            )
            await conn.commit()

    return {"asset_id": asset_id, "updated": True}


@router.delete("/assets/{asset_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_asset(request: Request, asset_id: str) -> Response:
    tenant_id = _require_tenant(request)
    principal_id = _require_principal(request)
    async with db_tenant_connection(tenant_id) as conn:
        row = await conn.execute(
            "SELECT asset_id FROM g1.infra_asset "
            "WHERE tenant_id=%s AND asset_id=%s",
            (tenant_id, asset_id),
        )
        if await row.fetchone() is None:
            raise HTTPException(status_code=404, detail="asset not found")
        await conn.execute(
            "DELETE FROM g1.infra_asset WHERE asset_id=%s", (asset_id,)
        )
        await record_audit_event(
            conn, tenant_id,
            action="infra.asset.deleted",
            actor_kind="principal", actor_id=principal_id,
            subject_type="infra_asset", subject_id=asset_id,
            detail={},
        )
        await conn.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
