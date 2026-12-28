from fastapi import APIRouter, Request, HTTPException
from pydantic import BaseModel, Field
from typing import Optional
from uuid import UUID
import json

from shared.auth import _require_operate, _require_ctx
from shared.db import db_connection
from shared.audit import record_audit_event

router = APIRouter(prefix="/api/v1/data-transfer", tags=["data-transfer"])

ENTITY_TYPES = [
    "devices", "users", "alerts", "monitors", "services",
    "vulnerabilities", "assets", "patches", "discovery_results",
]

FORMATS = ["csv", "xlsx", "json"]


# ── Pydantic models ──────────────────────────────────────────────────────────

class TemplateCreate(BaseModel):
    name: str = Field(..., max_length=255)
    entity_type: str = Field(..., max_length=64)
    columns: list = []
    filters: dict = {}
    format: str = Field("csv", max_length=32)


class ExportCreate(BaseModel):
    entity_type: str = Field(..., max_length=64)
    format: str = Field("csv", max_length=32)
    columns: list = []
    filters: dict = {}
    template_id: Optional[str] = Field(None, max_length=255)


class ExportWorkerUpdate(BaseModel):
    status: str = Field(..., max_length=64)
    row_count: Optional[int] = None
    file_size_bytes: Optional[int] = None
    file_key: Optional[str] = Field(None, max_length=255)
    error_message: Optional[str] = Field(None, max_length=4096)


class ImportCreate(BaseModel):
    entity_type: str = Field(..., max_length=64)
    format: str = Field("csv", max_length=32)
    file_name: str = Field(..., max_length=255)
    file_size_bytes: Optional[int] = None
    file_key: Optional[str] = Field(None, max_length=255)
    mapping: dict = {}


class ImportWorkerUpdate(BaseModel):
    status: str = Field(..., max_length=64)
    row_count: Optional[int] = None
    imported_count: Optional[int] = None
    error_count: Optional[int] = None
    errors: list = []
    error_message: Optional[str] = Field(None, max_length=4096)


# ── Templates ─────────────────────────────────────────────────────────────────

@router.get("/templates")
async def list_templates(request: Request):
    tid, pid = _require_ctx(request)
    async with db_connection() as conn:
        cur = await conn.execute(
            """
            SELECT t.*, u.full_name AS created_by_name
            FROM g1.export_template t
            LEFT JOIN g1.user_account u ON u.id = t.created_by
            WHERE t.tenant_id = %s
            ORDER BY t.name
            """,
            (tid,),
        )
        cols = [d.name for d in cur.description]
        return [dict(zip(cols, r)) for r in await cur.fetchall()]


@router.post("/templates", status_code=201)
async def create_template(request: Request, body: TemplateCreate):
    tid, pid = await _require_operate(request)
    actor = pid
    if body.entity_type not in ENTITY_TYPES:
        raise HTTPException(400, f"entity_type inválido: {body.entity_type}")
    if body.format not in FORMATS:
        raise HTTPException(400, f"format inválido: {body.format}")
    async with db_connection() as conn:
        cur = await conn.execute(
            """
            INSERT INTO g1.export_template
                (tenant_id, name, entity_type, columns, filters, format, created_by)
            VALUES (%s,%s,%s,%s::jsonb,%s::jsonb,%s,%s)
            RETURNING *
            """,
            (tid, body.name, body.entity_type,
             json.dumps(body.columns), json.dumps(body.filters),
             body.format, actor),
        )
        cols = [d.name for d in cur.description]
        row = dict(zip(cols, await cur.fetchone()))
        await record_audit_event(
            conn, tid,
            action="export_template.create",
            actor_kind="principal",
            actor_id=actor,
            subject_type="export_template",
            subject_id=str(row["id"]),
            detail={"name": body.name},
        )
    return row


@router.get("/templates/{template_id}")
async def get_template(request: Request, template_id: UUID):
    tid, pid = _require_ctx(request)
    async with db_connection() as conn:
        cur = await conn.execute(
            "SELECT * FROM g1.export_template WHERE id=%s AND tenant_id=%s",
            (template_id, tid),
        )
        cols = [d.name for d in cur.description]
        raw = await cur.fetchone()
    if not raw:
        raise HTTPException(404, "template não encontrado")
    return dict(zip(cols, raw))


@router.put("/templates/{template_id}")
async def update_template(request: Request, template_id: UUID, body: TemplateCreate):
    tid, pid = await _require_operate(request)
    actor = pid
    async with db_connection() as conn:
        cur = await conn.execute(
            """
            UPDATE g1.export_template
            SET name=%s, entity_type=%s, columns=%s::jsonb, filters=%s::jsonb, format=%s, updated_at=NOW()
            WHERE id=%s AND tenant_id=%s
            RETURNING *
            """,
            (body.name, body.entity_type,
             json.dumps(body.columns), json.dumps(body.filters), body.format,
             template_id, tid),
        )
        cols = [d.name for d in cur.description]
        raw = await cur.fetchone()
        if not raw:
            raise HTTPException(404, "template não encontrado")
        row = dict(zip(cols, raw))
        await record_audit_event(
            conn, tid,
            action="data_transfer.template.updated",
            actor_kind="principal",
            actor_id=actor,
            subject_type="export_template",
            subject_id=str(template_id),
        )
    return row


@router.delete("/templates/{template_id}", status_code=204, response_model=None)
async def delete_template(request: Request, template_id: UUID):
    tid, pid = await _require_operate(request)
    actor = pid
    async with db_connection() as conn:
        cur = await conn.execute(
            "DELETE FROM g1.export_template WHERE id=%s AND tenant_id=%s",
            (template_id, tid),
        )
        if cur.rowcount == 0:
            raise HTTPException(404, "template não encontrado")
        await record_audit_event(
            conn, tid,
            action="data_transfer.template.deleted",
            actor_kind="principal",
            actor_id=actor,
            subject_type="export_template",
            subject_id=str(template_id),
        )


# ── Export jobs ───────────────────────────────────────────────────────────────

@router.get("/exports")
async def list_exports(
    request: Request,
    status: Optional[str] = None,
    entity_type: Optional[str] = None,
    limit: int = 50,
):
    tid, pid = _require_ctx(request)
    where = ["j.tenant_id=%s"]
    vals: list = [tid]
    if status:
        where.append("j.status=%s")
        vals.append(status)
    if entity_type:
        where.append("j.entity_type=%s")
        vals.append(entity_type)
    vals.append(limit)
    async with db_connection() as conn:
        cur = await conn.execute(
            f"""
            SELECT j.*, t.name AS template_name, u.full_name AS created_by_name
            FROM g1.export_job j
            LEFT JOIN g1.export_template t ON t.id = j.template_id
            LEFT JOIN g1.user_account u ON u.id = j.created_by
            WHERE {' AND '.join(where)}
            ORDER BY j.created_at DESC
            LIMIT %s
            """,
            tuple(vals),
        )
        cols = [d.name for d in cur.description]
        return [dict(zip(cols, r)) for r in await cur.fetchall()]


@router.post("/exports", status_code=201)
async def create_export(request: Request, body: ExportCreate):
    tid, pid = await _require_operate(request)
    actor = pid
    if body.entity_type not in ENTITY_TYPES:
        raise HTTPException(400, f"entity_type inválido: {body.entity_type}")
    if body.format not in FORMATS:
        raise HTTPException(400, f"format inválido: {body.format}")

    columns = body.columns
    filters = body.filters
    template_id = None

    if body.template_id:
        async with db_connection() as conn:
            cur = await conn.execute(
                "SELECT * FROM g1.export_template WHERE id=%s AND tenant_id=%s",
                (body.template_id, tid),
            )
            cols_t = [d.name for d in cur.description]
            raw_t = await cur.fetchone()
            if not raw_t:
                raise HTTPException(404, "template não encontrado")
            tmpl = dict(zip(cols_t, raw_t))
            template_id = tmpl["id"]
            if not columns:
                columns = tmpl["columns"]
            if not filters:
                filters = tmpl["filters"]

    async with db_connection() as conn:
        cur = await conn.execute(
            """
            INSERT INTO g1.export_job
                (tenant_id, template_id, entity_type, format, filters, columns, status, created_by)
            VALUES (%s,%s,%s,%s,%s::jsonb,%s::jsonb,'pending',%s)
            RETURNING *
            """,
            (tid, template_id, body.entity_type, body.format,
             json.dumps(filters), json.dumps(columns), actor),
        )
        cols = [d.name for d in cur.description]
        row = dict(zip(cols, await cur.fetchone()))
        await record_audit_event(
            conn, tid,
            action="export_job.create",
            actor_kind="principal",
            actor_id=actor,
            subject_type="export_job",
            subject_id=str(row["id"]),
            detail={"entity_type": body.entity_type, "format": body.format},
        )
    return row


@router.get("/exports/{job_id}")
async def get_export(request: Request, job_id: UUID):
    tid, pid = _require_ctx(request)
    async with db_connection() as conn:
        cur = await conn.execute(
            """
            SELECT j.*, t.name AS template_name, u.full_name AS created_by_name
            FROM g1.export_job j
            LEFT JOIN g1.export_template t ON t.id = j.template_id
            LEFT JOIN g1.user_account u ON u.id = j.created_by
            WHERE j.id=%s AND j.tenant_id=%s
            """,
            (job_id, tid),
        )
        cols = [d.name for d in cur.description]
        raw = await cur.fetchone()
    if not raw:
        raise HTTPException(404, "export não encontrado")
    return dict(zip(cols, raw))


@router.put("/exports/{job_id}")
async def update_export(request: Request, job_id: UUID, body: ExportWorkerUpdate):
    """Worker: atualiza status do export job."""
    tid, pid = await _require_operate(request)
    valid = {"running", "completed", "failed"}
    if body.status not in valid:
        raise HTTPException(400, f"status inválido: {body.status}")
    async with db_connection() as conn:
        cur = await conn.execute(
            """
            UPDATE g1.export_job SET
                status=%s,
                row_count=COALESCE(%s, row_count),
                file_size_bytes=COALESCE(%s, file_size_bytes),
                file_key=COALESCE(%s, file_key),
                error_message=COALESCE(%s, error_message),
                started_at=CASE WHEN %s='running' AND started_at IS NULL THEN NOW() ELSE started_at END,
                completed_at=CASE WHEN %s IN ('completed','failed') THEN NOW() ELSE completed_at END
            WHERE id=%s AND tenant_id=%s
            RETURNING *
            """,
            (body.status,
             body.row_count, body.file_size_bytes, body.file_key, body.error_message,
             body.status, body.status,
             job_id, tid),
        )
        cols = [d.name for d in cur.description]
        raw = await cur.fetchone()
    if not raw:
        raise HTTPException(404, "export não encontrado")
    return dict(zip(cols, raw))


# ── Import jobs ───────────────────────────────────────────────────────────────

@router.get("/imports")
async def list_imports(
    request: Request,
    status: Optional[str] = None,
    entity_type: Optional[str] = None,
    limit: int = 50,
):
    tid, pid = _require_ctx(request)
    where = ["j.tenant_id=%s"]
    vals: list = [tid]
    if status:
        where.append("j.status=%s")
        vals.append(status)
    if entity_type:
        where.append("j.entity_type=%s")
        vals.append(entity_type)
    vals.append(limit)
    async with db_connection() as conn:
        cur = await conn.execute(
            f"""
            SELECT j.*, u.full_name AS created_by_name
            FROM g1.import_job j
            LEFT JOIN g1.user_account u ON u.id = j.created_by
            WHERE {' AND '.join(where)}
            ORDER BY j.created_at DESC
            LIMIT %s
            """,
            tuple(vals),
        )
        cols = [d.name for d in cur.description]
        return [dict(zip(cols, r)) for r in await cur.fetchall()]


@router.post("/imports", status_code=201)
async def create_import(request: Request, body: ImportCreate):
    tid, pid = await _require_operate(request)
    actor = pid
    if body.entity_type not in ENTITY_TYPES:
        raise HTTPException(400, f"entity_type inválido: {body.entity_type}")
    if body.format not in FORMATS:
        raise HTTPException(400, f"format inválido: {body.format}")
    async with db_connection() as conn:
        cur = await conn.execute(
            """
            INSERT INTO g1.import_job
                (tenant_id, entity_type, format, file_name, file_size_bytes,
                 file_key, mapping, status, created_by)
            VALUES (%s,%s,%s,%s,%s,%s,%s::jsonb,'pending',%s)
            RETURNING *
            """,
            (tid, body.entity_type, body.format, body.file_name,
             body.file_size_bytes, body.file_key,
             json.dumps(body.mapping), actor),
        )
        cols = [d.name for d in cur.description]
        row = dict(zip(cols, await cur.fetchone()))
        await record_audit_event(
            conn, tid,
            action="import_job.create",
            actor_kind="principal",
            actor_id=actor,
            subject_type="import_job",
            subject_id=str(row["id"]),
            detail={"entity_type": body.entity_type, "file_name": body.file_name},
        )
    return row


@router.get("/imports/{job_id}")
async def get_import(request: Request, job_id: UUID):
    tid, pid = _require_ctx(request)
    async with db_connection() as conn:
        cur = await conn.execute(
            """
            SELECT j.*, u.full_name AS created_by_name
            FROM g1.import_job j
            LEFT JOIN g1.user_account u ON u.id = j.created_by
            WHERE j.id=%s AND j.tenant_id=%s
            """,
            (job_id, tid),
        )
        cols = [d.name for d in cur.description]
        raw = await cur.fetchone()
    if not raw:
        raise HTTPException(404, "import não encontrado")
    return dict(zip(cols, raw))


@router.put("/imports/{job_id}")
async def update_import(request: Request, job_id: UUID, body: ImportWorkerUpdate):
    """Worker: atualiza status do import job."""
    tid, pid = await _require_operate(request)
    valid = {"validating", "importing", "completed", "failed", "cancelled"}
    if body.status not in valid:
        raise HTTPException(400, f"status inválido: {body.status}")
    async with db_connection() as conn:
        cur = await conn.execute(
            """
            UPDATE g1.import_job SET
                status=%s,
                row_count=COALESCE(%s, row_count),
                imported_count=COALESCE(%s, imported_count),
                error_count=COALESCE(%s, error_count),
                errors=COALESCE(%s::jsonb, errors),
                error_message=COALESCE(%s, error_message),
                started_at=CASE WHEN %s='validating' AND started_at IS NULL THEN NOW() ELSE started_at END,
                completed_at=CASE WHEN %s IN ('completed','failed','cancelled') THEN NOW() ELSE completed_at END
            WHERE id=%s AND tenant_id=%s
            RETURNING *
            """,
            (body.status,
             body.row_count, body.imported_count, body.error_count,
             json.dumps(body.errors) if body.errors else None,
             body.error_message,
             body.status, body.status,
             job_id, tid),
        )
        cols = [d.name for d in cur.description]
        raw = await cur.fetchone()
    if not raw:
        raise HTTPException(404, "import não encontrado")
    return dict(zip(cols, raw))


@router.post("/imports/{job_id}/confirm", status_code=200)
async def confirm_import(request: Request, job_id: UUID):
    """Move import de 'validating' → 'importing'."""
    tid, pid = await _require_operate(request)
    actor = pid
    async with db_connection() as conn:
        cur = await conn.execute(
            """
            UPDATE g1.import_job SET status='importing'
            WHERE id=%s AND tenant_id=%s AND status='validating'
            RETURNING *
            """,
            (job_id, tid),
        )
        cols = [d.name for d in cur.description]
        raw = await cur.fetchone()
        if not raw:
            raise HTTPException(409, "import não está no estado 'validating'")
        row = dict(zip(cols, raw))
        await record_audit_event(
            conn, tid,
            action="import_job.confirm",
            actor_kind="principal",
            actor_id=actor,
            subject_type="import_job",
            subject_id=str(job_id),
        )
    return row


@router.post("/imports/{job_id}/cancel", status_code=200)
async def cancel_import(request: Request, job_id: UUID):
    tid, pid = await _require_operate(request)
    actor = pid
    async with db_connection() as conn:
        cur = await conn.execute(
            """
            UPDATE g1.import_job SET status='cancelled', completed_at=NOW()
            WHERE id=%s AND tenant_id=%s AND status IN ('pending','validating')
            RETURNING *
            """,
            (job_id, tid),
        )
        cols = [d.name for d in cur.description]
        raw = await cur.fetchone()
        if not raw:
            raise HTTPException(409, "import não pode ser cancelado neste estado")
        row = dict(zip(cols, raw))
        await record_audit_event(
            conn, tid,
            action="import_job.cancel",
            actor_kind="principal",
            actor_id=actor,
            subject_type="import_job",
            subject_id=str(job_id),
        )
    return row


# ── Stats ─────────────────────────────────────────────────────────────────────

@router.get("/stats")
async def get_stats(request: Request):
    tid, pid = _require_ctx(request)
    async with db_connection() as conn:
        cur = await conn.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM g1.export_job WHERE tenant_id=%s AND status='pending') AS pending_exports,
                (SELECT COUNT(*) FROM g1.export_job WHERE tenant_id=%s AND status='running') AS running_exports,
                (SELECT COUNT(*) FROM g1.export_job WHERE tenant_id=%s AND status='completed') AS completed_exports,
                (SELECT COUNT(*) FROM g1.export_job WHERE tenant_id=%s AND status='failed') AS failed_exports,
                (SELECT COUNT(*) FROM g1.import_job WHERE tenant_id=%s AND status IN ('pending','validating','importing')) AS active_imports,
                (SELECT COUNT(*) FROM g1.export_template WHERE tenant_id=%s) AS total_templates
            """,
            (tid, tid, tid, tid, tid, tid),
        )
        cols = [d.name for d in cur.description]
        return dict(zip(cols, await cur.fetchone()))
