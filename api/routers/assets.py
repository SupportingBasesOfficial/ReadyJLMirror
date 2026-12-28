import json
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from shared.auth import _require_operate, _require_ctx
from shared.db import db_connection
from shared.audit import record_audit_event

router = APIRouter(prefix="/api/v1/assets", tags=["assets"])

ASSET_TYPES = ["hardware", "software", "license"]
ASSET_STATUSES = ["active", "inactive", "retired", "disposed"]


# ── Models ────────────────────────────────────────────────────────────────────

class AssetCreate(BaseModel):
    name: str = Field(..., max_length=255)
    asset_type: str = Field(..., max_length=64)
    category: Optional[str] = Field(None, max_length=64)
    status: str = Field("active", max_length=64)
    # hardware
    manufacturer: Optional[str] = Field(None, max_length=255)
    model: Optional[str] = Field(None, max_length=255)
    serial_number: Optional[str] = Field(None, max_length=255)
    location: Optional[str] = Field(None, max_length=255)
    purchase_date: Optional[str] = Field(None, max_length=64)
    warranty_expiry: Optional[str] = Field(None, max_length=64)
    # software
    version: Optional[str] = Field(None, max_length=128)
    installed_on: Optional[str] = Field(None, max_length=255)
    # license
    vendor: Optional[str] = Field(None, max_length=255)
    license_key: Optional[str] = Field(None, max_length=512)
    seats_total: Optional[int] = None
    seats_used: Optional[int] = None
    expiry_date: Optional[str] = Field(None, max_length=64)
    # common
    assigned_to: Optional[str] = Field(None, max_length=255)
    tags: list[str] = []
    notes: Optional[str] = Field(None, max_length=4096)
    metadata: dict = {}


class AssetUpdate(AssetCreate):
    name: Optional[str] = Field(None, max_length=255)
    asset_type: Optional[str] = Field(None, max_length=64)


# ── Helpers ───────────────────────────────────────────────────────────────────

def _validate_type_status(asset_type: Optional[str], status: Optional[str]):
    if asset_type and asset_type not in ASSET_TYPES:
        raise HTTPException(400, f"asset_type inválido: {asset_type}")
    if status and status not in ASSET_STATUSES:
        raise HTTPException(400, f"status inválido: {status}")


# ── Stats ─────────────────────────────────────────────────────────────────────

@router.get("/stats")
async def get_stats(request: Request):
    tid, _pid = _require_ctx(request)
    async with db_connection() as conn:
        cur = await conn.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM g1.asset WHERE tenant_id=%s) AS total,
                (SELECT COUNT(*) FROM g1.asset WHERE tenant_id=%s AND asset_type='hardware' AND status='active') AS hardware,
                (SELECT COUNT(*) FROM g1.asset WHERE tenant_id=%s AND asset_type='software' AND status='active') AS software,
                (SELECT COUNT(*) FROM g1.asset WHERE tenant_id=%s AND asset_type='license' AND status='active') AS licenses,
                (SELECT COUNT(*) FROM g1.asset WHERE tenant_id=%s AND asset_type='license'
                    AND status='active' AND expiry_date BETWEEN CURRENT_DATE AND CURRENT_DATE + 30) AS expiring_soon,
                (SELECT COUNT(*) FROM g1.asset WHERE tenant_id=%s AND asset_type='license'
                    AND status='active' AND expiry_date < CURRENT_DATE) AS expired
            """,
            (tid, tid, tid, tid, tid, tid),
        )
        raw = await cur.fetchone()
        cols = [d.name for d in cur.description]
    return dict(zip(cols, raw))


# ── List ──────────────────────────────────────────────────────────────────────

@router.get("/")
async def list_assets(
    request: Request,
    asset_type: Optional[str] = None,
    status: Optional[str] = None,
    category: Optional[str] = None,
    search: Optional[str] = None,
    limit: int = 200,
):
    tid, _pid = _require_ctx(request)
    _validate_type_status(asset_type, status)
    where = ["a.tenant_id=%s"]
    vals: list = [tid]
    if asset_type:
        where.append("a.asset_type=%s")
        vals.append(asset_type)
    if status:
        where.append("a.status=%s")
        vals.append(status)
    if category:
        where.append("a.category=%s")
        vals.append(category)
    if search:
        where.append("(a.name ILIKE %s OR a.serial_number ILIKE %s OR a.license_key ILIKE %s)")
        vals.extend([f"%{search}%", f"%{search}%", f"%{search}%"])
    vals.append(limit)
    async with db_connection() as conn:
        cur = await conn.execute(
            f"""
            SELECT a.*,
                   u.full_name AS assigned_to_name
            FROM g1.asset a
            LEFT JOIN g1.user_account u ON u.id = a.assigned_to
            WHERE {' AND '.join(where)}
            ORDER BY a.created_at DESC
            LIMIT %s
            """,
            tuple(vals),
        )
        cols = [d.name for d in cur.description]
        rows = [dict(zip(cols, r)) for r in await cur.fetchall()]
    return rows


# ── Create ────────────────────────────────────────────────────────────────────

@router.post("/", status_code=201)
async def create_asset(request: Request, body: AssetCreate):
    tid, pid = await _require_operate(request)
    actor = pid or "system"
    _validate_type_status(body.asset_type, body.status)
    assigned = UUID(body.assigned_to) if body.assigned_to else None
    async with db_connection() as conn:
        cur = await conn.execute(
            """
            INSERT INTO g1.asset (
                tenant_id, name, asset_type, category, status,
                manufacturer, model, serial_number, location,
                purchase_date, warranty_expiry,
                version, installed_on,
                vendor, license_key, seats_total, seats_used, expiry_date,
                assigned_to, tags, notes, metadata
            ) VALUES (
                %s,%s,%s,%s,%s,
                %s,%s,%s,%s,
                %s::date,%s::date,
                %s,%s,
                %s,%s,%s,%s,%s::date,
                %s,%s,%s,%s::jsonb
            ) RETURNING *
            """,
            (
                tid, body.name, body.asset_type, body.category, body.status,
                body.manufacturer, body.model, body.serial_number, body.location,
                body.purchase_date, body.warranty_expiry,
                body.version, body.installed_on,
                body.vendor, body.license_key, body.seats_total, body.seats_used, body.expiry_date,
                assigned, body.tags, body.notes, json.dumps(body.metadata),
            ),
        )
        raw = await cur.fetchone()
        cols = [d.name for d in cur.description]
        row = dict(zip(cols, raw))
        await record_audit_event(
            conn, tid,
            action="asset.create",
            actor_kind="principal",
            actor_id=actor,
            subject_type="asset",
            subject_id=str(row["id"]),
            detail={"name": body.name, "type": body.asset_type},
        )
    row["asset_id"] = str(row["id"])
    return row


# ── Get ───────────────────────────────────────────────────────────────────────

@router.get("/{asset_id}")
async def get_asset(request: Request, asset_id: UUID):
    tid, _pid = _require_ctx(request)
    async with db_connection() as conn:
        cur = await conn.execute(
            """
            SELECT a.*, u.full_name AS assigned_to_name
            FROM g1.asset a
            LEFT JOIN g1.user_account u ON u.id = a.assigned_to
            WHERE a.id=%s AND a.tenant_id=%s
            """,
            (asset_id, tid),
        )
        raw = await cur.fetchone()
        cols = [d.name for d in cur.description]
    if not raw:
        raise HTTPException(404, "ativo não encontrado")
    return dict(zip(cols, raw))


# ── Update ────────────────────────────────────────────────────────────────────

@router.put("/{asset_id}")
async def update_asset(request: Request, asset_id: UUID, body: AssetUpdate):
    tid, pid = await _require_operate(request)
    actor = pid or "system"
    _validate_type_status(body.asset_type, body.status)
    assigned = UUID(body.assigned_to) if body.assigned_to else None
    async with db_connection() as conn:
        cur = await conn.execute(
            """
            UPDATE g1.asset SET
                name            = COALESCE(%s, name),
                asset_type      = COALESCE(%s, asset_type),
                category        = %s,
                status          = COALESCE(%s, status),
                manufacturer    = %s,
                model           = %s,
                serial_number   = %s,
                location        = %s,
                purchase_date   = %s::date,
                warranty_expiry = %s::date,
                version         = %s,
                installed_on    = %s,
                vendor          = %s,
                license_key     = %s,
                seats_total     = %s,
                seats_used      = %s,
                expiry_date     = %s::date,
                assigned_to     = %s,
                tags            = %s,
                notes           = %s,
                metadata        = %s::jsonb,
                updated_at      = NOW()
            WHERE id=%s AND tenant_id=%s
            RETURNING *
            """,
            (
                body.name, body.asset_type, body.category, body.status,
                body.manufacturer, body.model, body.serial_number, body.location,
                body.purchase_date, body.warranty_expiry,
                body.version, body.installed_on,
                body.vendor, body.license_key, body.seats_total, body.seats_used, body.expiry_date,
                assigned, body.tags, body.notes, json.dumps(body.metadata),
                asset_id, tid,
            ),
        )
        raw = await cur.fetchone()
        if not raw:
            raise HTTPException(404, "ativo não encontrado")
        cols = [d.name for d in cur.description]
        row = dict(zip(cols, raw))
        await record_audit_event(
            conn, tid,
            action="asset.update",
            actor_kind="principal",
            actor_id=actor,
            subject_type="asset",
            subject_id=str(asset_id),
            detail={"name": body.name},
        )
    return row


# ── Delete ────────────────────────────────────────────────────────────────────

@router.delete("/{asset_id}", status_code=204, response_model=None)
async def delete_asset(request: Request, asset_id: UUID):
    tid, pid = await _require_operate(request)
    actor = pid or "system"
    async with db_connection() as conn:
        cur = await conn.execute(
            "DELETE FROM g1.asset WHERE id=%s AND tenant_id=%s",
            (asset_id, tid),
        )
        if cur.rowcount == 0:
            raise HTTPException(404, "ativo não encontrado")
        await record_audit_event(
            conn, tid,
            action="asset.delete",
            actor_kind="principal",
            actor_id=actor,
            subject_type="asset",
            subject_id=str(asset_id),
            detail={},
        )
