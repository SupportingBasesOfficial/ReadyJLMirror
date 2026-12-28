import datetime
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from shared.auth import _require_operate, _require_ctx
from shared.db import db_connection
from shared.audit import record_audit_event

router = APIRouter(prefix="/api/v1/patches", tags=["patches"])


def _jsonify(row: dict) -> dict:
    """Convert UUID/datetime fields to JSON-safe types."""
    out = {}
    for k, v in row.items():
        if isinstance(v, UUID):
            out[k] = str(v)
        elif isinstance(v, (datetime.datetime, datetime.date)):
            out[k] = v.isoformat()
        elif isinstance(v, list):
            out[k] = [str(i) if isinstance(i, UUID) else i for i in v]
        else:
            out[k] = v
    return out

SEVERITIES = ["critical", "high", "medium", "low", "info"]
PATCH_STATUSES = ["available", "approved", "rejected", "installing", "installed", "failed", "skipped"]
JOB_STATUSES = ["pending", "running", "completed", "failed", "cancelled"]


# ── Models ────────────────────────────────────────────────────────────────────

class ScanCreate(BaseModel):
    target_host: str = Field(..., max_length=255)
    target_type: str = Field("host", max_length=64)


class ScanWorkerUpdate(BaseModel):
    status: str = Field(..., max_length=64)
    patch_count: Optional[int] = None
    critical_count: Optional[int] = None
    error_message: Optional[str] = Field(None, max_length=4096)


class PatchIngest(BaseModel):
    package_name: str = Field(..., max_length=255)
    current_version: Optional[str] = Field(None, max_length=128)
    available_version: str = Field(..., max_length=128)
    severity: str = Field("medium", max_length=64)
    category: Optional[str] = Field(None, max_length=64)
    cve_ids: list[str] = []
    description: Optional[str] = Field(None, max_length=4096)
    requires_reboot: bool = False


class BulkIngest(BaseModel):
    scan_id: str = Field(..., max_length=255)
    target_host: str = Field(..., max_length=255)
    patches: list[PatchIngest]


class BulkApprove(BaseModel):
    patch_ids: list[str]


class JobCreate(BaseModel):
    target_host: str = Field(..., max_length=255)
    patch_ids: list[str]
    allow_reboot: bool = False
    scheduled_at: Optional[str] = Field(None, max_length=64)


class JobWorkerUpdate(BaseModel):
    status: str = Field(..., max_length=64)
    output: Optional[str] = Field(None, max_length=16384)
    error_message: Optional[str] = Field(None, max_length=4096)
    installed_count: Optional[int] = None
    failed_count: Optional[int] = None


# ── Scans ─────────────────────────────────────────────────────────────────────

@router.get("/scans")
async def list_scans(request: Request, limit: int = 100):
    tid, _pid = _require_ctx(request)
    async with db_connection() as conn:
        cur = await conn.execute(
            """
            SELECT s.*,
                   u.full_name AS initiated_by_name
            FROM g1.patch_scan s
            LEFT JOIN g1.user_account u ON u.id = s.initiated_by
            WHERE s.tenant_id = %s
            ORDER BY s.created_at DESC
            LIMIT %s
            """,
            (tid, limit),
        )
        cols = [d.name for d in cur.description]
        rows = [_jsonify({**dict(zip(cols, r)), "patch_scan_id": str(r[cols.index("id")])}) for r in await cur.fetchall()]
    return rows


@router.post("/scans", status_code=201)
async def create_scan(request: Request, body: ScanCreate):
    tid, pid = await _require_operate(request)
    actor = pid or "system"
    if body.target_type not in ("host", "device_group", "all"):
        raise HTTPException(400, "target_type inválido")
    async with db_connection() as conn:
        cur = await conn.execute(
            """
            INSERT INTO g1.patch_scan
                (tenant_id, target_host, target_type, initiated_by)
            VALUES (%s,%s,%s,%s)
            RETURNING *
            """,
            (tid, body.target_host, body.target_type, actor),
        )
        raw = await cur.fetchone()
        cols = [d.name for d in cur.description]
        row = dict(zip(cols, raw))
        await record_audit_event(
            conn, tid,
            action="patch_scan.create",
            actor_kind="principal",
            actor_id=actor,
            subject_type="patch_scan",
            subject_id=str(row["id"]),
            detail={"host": body.target_host},
        )
    result = _jsonify(row)
    result["patch_scan_id"] = result["id"]
    return result


@router.get("/scans/{scan_id}")
async def get_scan(request: Request, scan_id: UUID):
    tid, _pid = _require_ctx(request)
    async with db_connection() as conn:
        cur = await conn.execute(
            "SELECT * FROM g1.patch_scan WHERE id=%s AND tenant_id=%s",
            (scan_id, tid),
        )
        raw = await cur.fetchone()
        cols = [d.name for d in cur.description]
    if not raw:
        raise HTTPException(404, "scan não encontrado")
    return dict(zip(cols, raw))


@router.put("/scans/{scan_id}")
async def update_scan_worker(request: Request, scan_id: UUID, body: ScanWorkerUpdate):
    tid, _pid = await _require_operate(request)
    if body.status not in ("running", "completed", "failed"):
        raise HTTPException(400, "status inválido")
    async with db_connection() as conn:
        cur = await conn.execute(
            """
            UPDATE g1.patch_scan SET
                status        = %s,
                patch_count   = COALESCE(%s, patch_count),
                critical_count= COALESCE(%s, critical_count),
                error_message = COALESCE(%s, error_message),
                started_at    = CASE WHEN %s='running'   AND started_at IS NULL THEN NOW() ELSE started_at END,
                completed_at  = CASE WHEN %s IN ('completed','failed') THEN NOW() ELSE completed_at END
            WHERE id=%s AND tenant_id=%s
            RETURNING *
            """,
            (
                body.status, body.patch_count, body.critical_count, body.error_message,
                body.status, body.status,
                scan_id, tid,
            ),
        )
        raw = await cur.fetchone()
        cols = [d.name for d in cur.description]
    if not raw:
        raise HTTPException(404, "scan não encontrado")
    return dict(zip(cols, raw))


# ── Patches ───────────────────────────────────────────────────────────────────

@router.get("/")
async def list_patches(
    request: Request,
    host: Optional[str] = None,
    severity: Optional[str] = None,
    status: Optional[str] = None,
    requires_reboot: Optional[bool] = None,
    limit: int = 200,
):
    tid, _pid = _require_ctx(request)
    where = ["p.tenant_id=%s"]
    vals: list = [tid]
    if host:
        where.append("p.target_host=%s")
        vals.append(host)
    if severity:
        where.append("p.severity=%s")
        vals.append(severity)
    if status:
        where.append("p.status=%s")
        vals.append(status)
    if requires_reboot is not None:
        where.append("p.requires_reboot=%s")
        vals.append(requires_reboot)
    vals.append(limit)
    async with db_connection() as conn:
        cur = await conn.execute(
            f"""
            SELECT p.*,
                   u.full_name AS approved_by_name
            FROM g1.patch p
            LEFT JOIN g1.user_account u ON u.id = p.approved_by
            WHERE {' AND '.join(where)}
            ORDER BY
                CASE p.severity
                    WHEN 'critical' THEN 1 WHEN 'high' THEN 2
                    WHEN 'medium' THEN 3 WHEN 'low' THEN 4 ELSE 5
                END,
                p.created_at DESC
            LIMIT %s
            """,
            tuple(vals),
        )
        cols = [d.name for d in cur.description]
        rows = [dict(zip(cols, r)) for r in await cur.fetchall()]
    return rows


@router.post("/bulk-ingest", status_code=201)
async def bulk_ingest(request: Request, body: BulkIngest):
    """Worker ingests patches found during a scan."""
    tid, _pid = await _require_operate(request)
    inserted = 0
    async with db_connection() as conn:
        cur = await conn.execute(
            "SELECT id FROM g1.patch_scan WHERE id=%s AND tenant_id=%s",
            (body.scan_id, tid),
        )
        if not await cur.fetchone():
            raise HTTPException(404, "scan não encontrado")
        for p in body.patches:
            if p.severity not in SEVERITIES:
                continue
            await conn.execute(
                """
                INSERT INTO g1.patch
                    (tenant_id, scan_id, target_host, package_name,
                     current_version, available_version, severity, category,
                     cve_ids, description, requires_reboot)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT DO NOTHING
                """,
                (
                    tid, body.scan_id, body.target_host, p.package_name,
                    p.current_version, p.available_version, p.severity, p.category,
                    p.cve_ids, p.description, p.requires_reboot,
                ),
            )
            inserted += 1
    return {"inserted": inserted}


@router.post("/bulk-approve")
async def bulk_approve(request: Request, body: BulkApprove):
    tid, pid = await _require_operate(request)
    actor = pid or "system"
    if not body.patch_ids:
        raise HTTPException(400, "patch_ids obrigatório")
    ids = [UUID(p) for p in body.patch_ids]
    async with db_connection() as conn:
        cur = await conn.execute(
            """
            UPDATE g1.patch SET
                status      = 'approved',
                approved_by = %s,
                approved_at = NOW(),
                updated_at  = NOW()
            WHERE tenant_id=%s AND id = ANY(%s) AND status='available'
            """,
            (actor, tid, ids),
        )
        count = cur.rowcount
        await record_audit_event(
            conn, tid,
            action="patch.bulk_approve",
            actor_kind="principal",
            actor_id=actor,
            subject_type="patch",
            subject_id="bulk",
            detail={"count": count, "ids": body.patch_ids},
        )
    return {"approved": count}


# ── Jobs ──────────────────────────────────────────────────────────────────────

@router.get("/jobs")
async def list_jobs(request: Request, limit: int = 100):
    tid, _pid = _require_ctx(request)
    async with db_connection() as conn:
        cur = await conn.execute(
            """
            SELECT j.*,
                   u.full_name AS created_by_name
            FROM g1.patch_job j
            LEFT JOIN g1.user_account u ON u.id = j.created_by
            WHERE j.tenant_id = %s
            ORDER BY j.created_at DESC
            LIMIT %s
            """,
            (tid, limit),
        )
        cols = [d.name for d in cur.description]
        rows = [_jsonify(dict(zip(cols, r))) for r in await cur.fetchall()]
    return rows


@router.post("/jobs", status_code=201)
async def create_job(request: Request, body: JobCreate):
    tid, pid = await _require_operate(request)
    actor = pid or "system"
    if not body.patch_ids:
        raise HTTPException(400, "patch_ids obrigatório")
    ids = [UUID(p) for p in body.patch_ids]
    async with db_connection() as conn:
        cur = await conn.execute(
            "SELECT COUNT(*) FROM g1.patch WHERE tenant_id=%s AND id=ANY(%s) AND status='approved'",
            (tid, ids),
        )
        raw = await cur.fetchone()
        approved = raw[0] if raw else 0
        if approved != len(ids):
            raise HTTPException(400, "todos os patches precisam estar com status approved")
        cur = await conn.execute(
            """
            INSERT INTO g1.patch_job
                (tenant_id, target_host, patch_ids, allow_reboot, scheduled_at, created_by)
            VALUES (%s,%s,%s,%s,%s::timestamptz,%s)
            RETURNING *
            """,
            (tid, body.target_host, ids, body.allow_reboot, body.scheduled_at, actor),
        )
        raw = await cur.fetchone()
        cols = [d.name for d in cur.description]
        row = dict(zip(cols, raw))
        await conn.execute(
            "UPDATE g1.patch SET status='installing', updated_at=NOW() WHERE tenant_id=%s AND id=ANY(%s)",
            (tid, ids),
        )
        await record_audit_event(
            conn, tid,
            action="patch_job.create",
            actor_kind="principal",
            actor_id=actor,
            subject_type="patch_job",
            subject_id=str(row["id"]),
            detail={"host": body.target_host, "count": len(ids)},
        )
    return row


@router.get("/jobs/{job_id}")
async def get_job(request: Request, job_id: UUID):
    tid, _pid = _require_ctx(request)
    async with db_connection() as conn:
        cur = await conn.execute(
            "SELECT * FROM g1.patch_job WHERE id=%s AND tenant_id=%s",
            (job_id, tid),
        )
        raw = await cur.fetchone()
        cols = [d.name for d in cur.description]
    if not raw:
        raise HTTPException(404, "job não encontrado")
    return dict(zip(cols, raw))


@router.put("/jobs/{job_id}")
async def update_job_worker(request: Request, job_id: UUID, body: JobWorkerUpdate):
    tid, _pid = await _require_operate(request)
    if body.status not in JOB_STATUSES:
        raise HTTPException(400, "status inválido")
    async with db_connection() as conn:
        cur = await conn.execute(
            "SELECT patch_ids FROM g1.patch_job WHERE id=%s AND tenant_id=%s",
            (job_id, tid),
        )
        raw = await cur.fetchone()
        if not raw:
            raise HTTPException(404, "job não encontrado")
        job_cols = [d.name for d in cur.description]
        job = dict(zip(job_cols, raw))
        cur = await conn.execute(
            """
            UPDATE g1.patch_job SET
                status          = %s,
                output          = COALESCE(%s, output),
                error_message   = COALESCE(%s, error_message),
                installed_count = COALESCE(%s, installed_count),
                failed_count    = COALESCE(%s, failed_count),
                started_at      = CASE WHEN %s='running' AND started_at IS NULL THEN NOW() ELSE started_at END,
                completed_at    = CASE WHEN %s IN ('completed','failed','cancelled') THEN NOW() ELSE completed_at END
            WHERE id=%s AND tenant_id=%s
            RETURNING *
            """,
            (
                body.status, body.output, body.error_message,
                body.installed_count, body.failed_count,
                body.status, body.status,
                job_id, tid,
            ),
        )
        raw = await cur.fetchone()
        cols = [d.name for d in cur.description]
        row = dict(zip(cols, raw))
        if body.status == "completed":
            await conn.execute(
                "UPDATE g1.patch SET status='installed', updated_at=NOW() WHERE tenant_id=%s AND id=ANY(%s)",
                (tid, job["patch_ids"]),
            )
        elif body.status == "failed":
            await conn.execute(
                "UPDATE g1.patch SET status='failed', updated_at=NOW() WHERE tenant_id=%s AND id=ANY(%s)",
                (tid, job["patch_ids"]),
            )
    return row


@router.post("/jobs/{job_id}/cancel", status_code=204, response_model=None)
async def cancel_job(request: Request, job_id: UUID):
    tid, pid = await _require_operate(request)
    actor = pid or "system"
    async with db_connection() as conn:
        cur = await conn.execute(
            "SELECT patch_ids FROM g1.patch_job WHERE id=%s AND tenant_id=%s AND status IN ('pending','running')",
            (job_id, tid),
        )
        raw = await cur.fetchone()
        if not raw:
            raise HTTPException(404, "job não encontrado ou não pode ser cancelado")
        job_cols = [d.name for d in cur.description]
        job = dict(zip(job_cols, raw))
        await conn.execute(
            "UPDATE g1.patch_job SET status='cancelled', completed_at=NOW() WHERE id=%s",
            (job_id,),
        )
        await conn.execute(
            "UPDATE g1.patch SET status='approved', updated_at=NOW() WHERE tenant_id=%s AND id=ANY(%s) AND status='installing'",
            (tid, job["patch_ids"]),
        )
        await record_audit_event(
            conn, tid,
            action="patch_job.cancel",
            actor_kind="principal",
            actor_id=actor,
            subject_type="patch_job",
            subject_id=str(job_id),
            detail={},
        )


# ── Stats ─────────────────────────────────────────────────────────────────────

@router.get("/stats")
async def get_stats(request: Request):
    tid, _pid = _require_ctx(request)
    async with db_connection() as conn:
        cur = await conn.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM g1.patch WHERE tenant_id=%s AND status='available') AS available_count,
                (SELECT COUNT(*) FROM g1.patch WHERE tenant_id=%s AND severity='critical' AND status='available') AS critical_available,
                (SELECT COUNT(*) FROM g1.patch WHERE tenant_id=%s AND status='approved') AS approved_count,
                (SELECT COUNT(*) FROM g1.patch WHERE tenant_id=%s AND status='installed') AS installed_count,
                (SELECT COUNT(*) FROM g1.patch_scan WHERE tenant_id=%s) AS total_scans,
                (SELECT COUNT(*) FROM g1.patch_job WHERE tenant_id=%s AND status IN ('pending','running')) AS active_jobs
            """,
            (tid, tid, tid, tid, tid, tid),
        )
        raw = await cur.fetchone()
        cols = [d.name for d in cur.description]
    return dict(zip(cols, raw))


# ── Individual patch access (must come after /jobs, /stats, /bulk-* fixed paths) ──

@router.get("/{patch_id}")
async def get_patch(request: Request, patch_id: UUID):
    tid, _pid = _require_ctx(request)
    async with db_connection() as conn:
        cur = await conn.execute(
            "SELECT * FROM g1.patch WHERE id=%s AND tenant_id=%s",
            (patch_id, tid),
        )
        raw = await cur.fetchone()
        cols = [d.name for d in cur.description]
    if not raw:
        raise HTTPException(404, "patch não encontrado")
    return dict(zip(cols, raw))


@router.post("/{patch_id}/approve")
async def approve_patch(request: Request, patch_id: UUID):
    tid, pid = await _require_operate(request)
    actor = pid or "system"
    async with db_connection() as conn:
        cur = await conn.execute(
            """
            UPDATE g1.patch SET
                status      = 'approved',
                approved_by = %s,
                approved_at = NOW(),
                updated_at  = NOW()
            WHERE id=%s AND tenant_id=%s AND status='available'
            RETURNING *
            """,
            (actor, patch_id, tid),
        )
        raw = await cur.fetchone()
        if not raw:
            raise HTTPException(404, "patch não encontrado ou não está disponível")
        cols = [d.name for d in cur.description]
        row = dict(zip(cols, raw))
        await record_audit_event(
            conn, tid,
            action="patch.approve",
            actor_kind="principal",
            actor_id=actor,
            subject_type="patch",
            subject_id=str(patch_id),
            detail={},
        )
    return row


@router.post("/{patch_id}/reject")
async def reject_patch(request: Request, patch_id: UUID):
    tid, pid = await _require_operate(request)
    actor = pid or "system"
    async with db_connection() as conn:
        cur = await conn.execute(
            """
            UPDATE g1.patch SET
                status     = 'rejected',
                updated_at = NOW()
            WHERE id=%s AND tenant_id=%s AND status IN ('available', 'approved')
            RETURNING *
            """,
            (patch_id, tid),
        )
        raw = await cur.fetchone()
        if not raw:
            raise HTTPException(404, "patch não encontrado")
        cols = [d.name for d in cur.description]
        row = dict(zip(cols, raw))
        await record_audit_event(
            conn, tid,
            action="patch.reject",
            actor_kind="principal",
            actor_id=actor,
            subject_type="patch",
            subject_id=str(patch_id),
            detail={},
        )
    return row
