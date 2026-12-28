"""Workflows — sequenced step execution with per-step approval gates."""

from __future__ import annotations

import json
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, status
from pydantic import BaseModel, Field

from shared import access
from shared.audit import record_audit_event
from shared.auth import _require_ctx, _require_operate
from shared.db import db_connection

router = APIRouter(prefix="/api/v1/workflows", tags=["workflows"])

_STEP_TYPES = {"manual", "noop", "webhook"}


# ── Models ────────────────────────────────────────────────────────────────────

class WorkflowCreate(BaseModel):
    name: str = Field(..., max_length=255)
    description: str = Field("", max_length=4096)


class WorkflowUpdate(BaseModel):
    name: Optional[str] = Field(None, max_length=255)
    description: Optional[str] = Field(None, max_length=4096)
    status: Optional[str] = Field(None, max_length=64)


class StepCreate(BaseModel):
    name: str = Field(..., max_length=255)
    description: str = Field("", max_length=4096)
    step_type: str = Field("manual", max_length=64)
    config: dict = {}
    approval_required: bool = False


class StepUpdate(BaseModel):
    name: Optional[str] = Field(None, max_length=255)
    description: Optional[str] = Field(None, max_length=4096)
    step_type: Optional[str] = Field(None, max_length=64)
    config: Optional[dict] = None
    approval_required: Optional[bool] = None


class CompleteStepBody(BaseModel):
    output: Optional[str] = Field(None, max_length=65536)


class RejectStepBody(BaseModel):
    reason: str = Field("", max_length=1024)


class CloneBody(BaseModel):
    target_tenant_id: UUID
    new_name: Optional[str] = Field(None, max_length=255)


# ── Auth helpers ──────────────────────────────────────────────────────────────

async def _require_admin_ctx(request: Request) -> tuple:
    tid, pid = await _require_operate(request)
    async with db_connection() as conn:
        perms = await access.effective_permissions(conn, pid, tid)
    if "tenant:admin" not in perms:
        raise HTTPException(status_code=403, detail="tenant:admin required")
    return tid, pid


async def _require_platform_admin(request: Request) -> str:
    ctx = getattr(request.state, "jlmirror_context", None)
    if ctx is None:
        raise HTTPException(status_code=403, detail="platform admin required")
    async with db_connection() as conn:
        ok = await access.principal_is_platform_admin(conn, ctx["principal_id"])
    if not ok:
        raise HTTPException(status_code=403, detail="platform admin required")
    return ctx["principal_id"]


# ── Workflow CRUD ─────────────────────────────────────────────────────────────

@router.get("/")
async def list_workflows(request: Request) -> list:
    tid, pid = _require_ctx(request)
    async with db_connection() as conn:
        cur = await conn.execute(
            """
            SELECT w.id, w.name, w.description, w.status, w.cloned_from,
                   w.created_at, w.updated_at,
                   COUNT(ws.id)::int AS step_count,
                   (SELECT status FROM g1.workflow_run wr
                     WHERE wr.workflow_id = w.id AND wr.tenant_id = %s
                     ORDER BY wr.created_at DESC LIMIT 1) AS last_run_status
              FROM g1.workflow w
              LEFT JOIN g1.workflow_step ws ON ws.workflow_id = w.id
             WHERE w.tenant_id = %s
             GROUP BY w.id
             ORDER BY w.created_at DESC
            """,
            (tid, tid),
        )
        cols = [d.name for d in cur.description]
        rows = [dict(zip(cols, r)) for r in await cur.fetchall()]
    return rows


@router.post("/", status_code=status.HTTP_201_CREATED)
async def create_workflow(request: Request, body: WorkflowCreate) -> dict:
    tid, pid = await _require_operate(request)
    name = body.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="name is required")
    async with db_connection() as conn:
        cur = await conn.execute(
            "INSERT INTO g1.workflow (tenant_id, name, description) VALUES (%s, %s, %s) "
            "RETURNING id, name, description, status, created_at",
            (tid, name, body.description),
        )
        cols = [d.name for d in cur.description]
        row = dict(zip(cols, await cur.fetchone()))
        await record_audit_event(
            conn, tid,
            action="workflow.created",
            actor_kind="operator",
            actor_id=pid,
            subject_type="workflow",
            subject_id=str(row["id"]),
            detail={"name": name},
        )
    row["workflow_id"] = str(row.get("id", ""))
    return row


@router.get("/runs")
async def list_all_runs(request: Request) -> list:
    tid, pid = _require_ctx(request)
    async with db_connection() as conn:
        cur = await conn.execute(
            """
            SELECT wr.id, wr.workflow_id, w.name AS workflow_name, wr.status,
                   wr.current_step_position, wr.started_at, wr.finished_at,
                   COUNT(sr.id)::int AS total_steps,
                   SUM(CASE WHEN sr.status IN ('completed','approved') THEN 1 ELSE 0 END)::int AS done_steps
              FROM g1.workflow_run wr
              JOIN g1.workflow w ON w.id = wr.workflow_id
              LEFT JOIN g1.workflow_step_run sr ON sr.run_id = wr.id
             WHERE wr.tenant_id = %s
             GROUP BY wr.id, w.name
             ORDER BY wr.created_at DESC
             LIMIT 100
            """,
            (tid,),
        )
        cols = [d.name for d in cur.description]
        rows = [dict(zip(cols, r)) for r in await cur.fetchall()]
    return rows


@router.get("/{workflow_id}")
async def get_workflow(request: Request, workflow_id: UUID) -> dict:
    tid, pid = _require_ctx(request)
    async with db_connection() as conn:
        cur = await conn.execute(
            "SELECT id, name, description, status, cloned_from, created_at, updated_at "
            "FROM g1.workflow WHERE id = %s AND tenant_id = %s",
            (workflow_id, tid),
        )
        cols = [d.name for d in cur.description]
        wf_raw = await cur.fetchone()
        if wf_raw is None:
            raise HTTPException(status_code=404, detail="workflow not found")
        wf = dict(zip(cols, wf_raw))
        cur = await conn.execute(
            "SELECT id, position, name, description, step_type, config, approval_required "
            "FROM g1.workflow_step WHERE workflow_id = %s ORDER BY position",
            (workflow_id,),
        )
        cols2 = [d.name for d in cur.description]
        steps = [dict(zip(cols2, r)) for r in await cur.fetchall()]
    wf["steps"] = steps
    return wf


@router.put("/{workflow_id}")
async def update_workflow(request: Request, workflow_id: UUID, body: WorkflowUpdate) -> dict:
    tid, pid = await _require_operate(request)
    if body.status and body.status not in ("active", "archived"):
        raise HTTPException(status_code=422, detail="status must be active or archived")
    async with db_connection() as conn:
        cur = await conn.execute(
            "SELECT id FROM g1.workflow WHERE id = %s AND tenant_id = %s",
            (workflow_id, tid),
        )
        if await cur.fetchone() is None:
            raise HTTPException(status_code=404, detail="workflow not found")
        sets, vals = [], []
        for field in ("name", "description", "status"):
            v = getattr(body, field)
            if v is not None:
                sets.append(f"{field} = %s")
                vals.append(v)
        if not sets:
            return {"id": str(workflow_id), "updated": False}
        sets.append("updated_at = now()")
        vals.extend([workflow_id, tid])
        await conn.execute(
            f"UPDATE g1.workflow SET {', '.join(sets)} WHERE id = %s AND tenant_id = %s",
            tuple(vals),
        )
        await record_audit_event(
            conn, tid,
            action="workflow.updated",
            actor_kind="operator",
            actor_id=pid,
            subject_type="workflow",
            subject_id=str(workflow_id),
        )
    return {"id": str(workflow_id), "updated": True}


@router.delete("/{workflow_id}", status_code=status.HTTP_204_NO_CONTENT, response_model=None)
async def archive_workflow(request: Request, workflow_id: UUID):
    tid, pid = await _require_operate(request)
    async with db_connection() as conn:
        cur = await conn.execute(
            "UPDATE g1.workflow SET status='archived', updated_at=now() "
            "WHERE id=%s AND tenant_id=%s RETURNING id",
            (workflow_id, tid),
        )
        if await cur.fetchone() is None:
            raise HTTPException(status_code=404, detail="workflow not found")
        await record_audit_event(
            conn, tid,
            action="workflow.archived",
            actor_kind="operator",
            actor_id=pid,
            subject_type="workflow",
            subject_id=str(workflow_id),
        )


# ── Steps ─────────────────────────────────────────────────────────────────────

@router.post("/{workflow_id}/steps", status_code=status.HTTP_201_CREATED)
async def add_step(request: Request, workflow_id: UUID, body: StepCreate) -> dict:
    tid, pid = await _require_operate(request)
    if body.step_type not in _STEP_TYPES:
        raise HTTPException(status_code=422, detail=f"step_type must be one of {sorted(_STEP_TYPES)}")
    name = body.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="name is required")
    async with db_connection() as conn:
        cur = await conn.execute(
            "SELECT id FROM g1.workflow WHERE id=%s AND tenant_id=%s",
            (workflow_id, tid),
        )
        if await cur.fetchone() is None:
            raise HTTPException(status_code=404, detail="workflow not found")
        cur = await conn.execute(
            "SELECT COALESCE(MAX(position), 0) + 1 AS next_pos FROM g1.workflow_step WHERE workflow_id=%s",
            (workflow_id,),
        )
        pos_raw = await cur.fetchone()
        next_pos = pos_raw[0]
        cur = await conn.execute(
            """
            INSERT INTO g1.workflow_step
                (workflow_id, tenant_id, position, name, description, step_type, config, approval_required)
            VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb, %s)
            RETURNING id, position, name, description, step_type, config, approval_required
            """,
            (workflow_id, tid, next_pos,
             name, body.description, body.step_type, json.dumps(body.config), body.approval_required),
        )
        cols = [d.name for d in cur.description]
        row = dict(zip(cols, await cur.fetchone()))
        await record_audit_event(
            conn, tid,
            action="workflow.step.added",
            actor_kind="operator",
            actor_id=pid,
            subject_type="workflow_step",
            subject_id=str(row["id"]),
            detail={"workflow_id": str(workflow_id), "name": name, "step_type": body.step_type},
        )
    return row


@router.put("/{workflow_id}/steps/{step_id}")
async def update_step(request: Request, workflow_id: UUID, step_id: UUID, body: StepUpdate) -> dict:
    tid, pid = await _require_operate(request)
    if body.step_type and body.step_type not in _STEP_TYPES:
        raise HTTPException(status_code=422, detail=f"step_type must be one of {sorted(_STEP_TYPES)}")
    async with db_connection() as conn:
        cur = await conn.execute(
            "SELECT id FROM g1.workflow_step WHERE id=%s AND workflow_id=%s AND tenant_id=%s",
            (step_id, workflow_id, tid),
        )
        if await cur.fetchone() is None:
            raise HTTPException(status_code=404, detail="step not found")
        sets, vals = [], []
        for field in ("name", "description", "step_type", "approval_required"):
            v = getattr(body, field)
            if v is not None:
                sets.append(f"{field} = %s")
                vals.append(v)
        if body.config is not None:
            sets.append("config = %s::jsonb")
            vals.append(json.dumps(body.config))
        if not sets:
            return {"id": str(step_id), "updated": False}
        vals.extend([step_id, workflow_id, tid])
        await conn.execute(
            f"UPDATE g1.workflow_step SET {', '.join(sets)} "
            f"WHERE id = %s AND workflow_id = %s AND tenant_id = %s",
            tuple(vals),
        )
        await record_audit_event(
            conn, tid,
            action="workflow.step.updated",
            actor_kind="operator",
            actor_id=pid,
            subject_type="workflow_step",
            subject_id=str(step_id),
            detail={"workflow_id": str(workflow_id)},
        )
    return {"id": str(step_id), "updated": True}


@router.delete("/{workflow_id}/steps/{step_id}", status_code=status.HTTP_204_NO_CONTENT, response_model=None)
async def delete_step(request: Request, workflow_id: UUID, step_id: UUID):
    tid, pid = await _require_operate(request)
    async with db_connection() as conn:
        cur = await conn.execute(
            "DELETE FROM g1.workflow_step WHERE id=%s AND workflow_id=%s AND tenant_id=%s RETURNING position",
            (step_id, workflow_id, tid),
        )
        raw = await cur.fetchone()
        if raw is None:
            raise HTTPException(status_code=404, detail="step not found")
        position = raw[0]
        await conn.execute(
            "UPDATE g1.workflow_step SET position = position - 1 WHERE workflow_id=%s AND position > %s",
            (workflow_id, position),
        )
        await record_audit_event(
            conn, tid,
            action="workflow.step.deleted",
            actor_kind="operator",
            actor_id=pid,
            subject_type="workflow_step",
            subject_id=str(step_id),
            detail={"workflow_id": str(workflow_id)},
        )


# ── Runs ──────────────────────────────────────────────────────────────────────

@router.post("/{workflow_id}/runs", status_code=status.HTTP_201_CREATED)
async def start_run(request: Request, workflow_id: UUID) -> dict:
    tid, pid = await _require_operate(request)
    async with db_connection() as conn:
        cur = await conn.execute(
            "SELECT id FROM g1.workflow WHERE id=%s AND tenant_id=%s AND status='active'",
            (workflow_id, tid),
        )
        if await cur.fetchone() is None:
            raise HTTPException(status_code=404, detail="workflow not found or archived")
        cur = await conn.execute(
            "SELECT id, position FROM g1.workflow_step WHERE workflow_id=%s ORDER BY position",
            (workflow_id,),
        )
        step_cols = [d.name for d in cur.description]
        steps = [dict(zip(step_cols, r)) for r in await cur.fetchall()]
        if not steps:
            raise HTTPException(status_code=409, detail="workflow has no steps")
        cur = await conn.execute(
            "INSERT INTO g1.workflow_run (workflow_id, tenant_id, current_step_position, triggered_by) "
            "VALUES (%s, %s, %s, %s) RETURNING id, status, current_step_position, started_at",
            (workflow_id, tid, steps[0]["position"], pid),
        )
        rcols = [d.name for d in cur.description]
        run = dict(zip(rcols, await cur.fetchone()))
        run_id = run["id"]
        for s in steps:
            st = "running" if s["position"] == steps[0]["position"] else "pending"
            await conn.execute(
                "INSERT INTO g1.workflow_step_run (run_id, step_id, tenant_id, position, status, started_at) "
                "VALUES (%s, %s, %s, %s, %s, %s)",
                (run_id, s["id"], tid, s["position"],
                 st, (run["started_at"] if st == "running" else None)),
            )
        await record_audit_event(
            conn, tid,
            action="workflow.run.started",
            actor_kind="operator",
            actor_id=pid,
            subject_type="workflow_run",
            subject_id=str(run_id),
            detail={"workflow_id": str(workflow_id)},
        )
    return run


@router.get("/{workflow_id}/runs")
async def list_runs(request: Request, workflow_id: UUID) -> list:
    tid, pid = _require_ctx(request)
    async with db_connection() as conn:
        cur = await conn.execute(
            "SELECT id FROM g1.workflow WHERE id=%s AND tenant_id=%s",
            (workflow_id, tid),
        )
        if await cur.fetchone() is None:
            raise HTTPException(status_code=404, detail="workflow not found")
        cur = await conn.execute(
            """
            SELECT wr.id, wr.workflow_id, wr.status, wr.current_step_position,
                   wr.started_at, wr.finished_at,
                   COUNT(sr.id)::int AS total_steps,
                   SUM(CASE WHEN sr.status IN ('completed','approved') THEN 1 ELSE 0 END)::int AS done_steps
              FROM g1.workflow_run wr
              LEFT JOIN g1.workflow_step_run sr ON sr.run_id = wr.id
             WHERE wr.workflow_id = %s AND wr.tenant_id = %s
             GROUP BY wr.id
             ORDER BY wr.created_at DESC
             LIMIT 50
            """,
            (workflow_id, tid),
        )
        cols = [d.name for d in cur.description]
        rows = [dict(zip(cols, r)) for r in await cur.fetchall()]
    return rows


@router.get("/runs/{run_id}")
async def get_run(request: Request, run_id: UUID) -> dict:
    tid, pid = _require_ctx(request)
    async with db_connection() as conn:
        cur = await conn.execute(
            "SELECT id, workflow_id, status, current_step_position, triggered_by, "
            "       started_at, finished_at, created_at "
            "FROM g1.workflow_run WHERE id=%s AND tenant_id=%s",
            (run_id, tid),
        )
        cols = [d.name for d in cur.description]
        raw = await cur.fetchone()
        if raw is None:
            raise HTTPException(status_code=404, detail="run not found")
        run = dict(zip(cols, raw))
        cur = await conn.execute(
            """
            SELECT sr.id, sr.step_id, sr.position, sr.status,
                   ws.name AS step_name, ws.description AS step_description,
                   ws.step_type, ws.approval_required,
                   sr.approved_by, sr.approved_at, sr.rejection_reason,
                   sr.output, sr.started_at, sr.finished_at
              FROM g1.workflow_step_run sr
              JOIN g1.workflow_step ws ON ws.id = sr.step_id
             WHERE sr.run_id = %s
             ORDER BY sr.position
            """,
            (run_id,),
        )
        cols2 = [d.name for d in cur.description]
        step_runs = [dict(zip(cols2, r)) for r in await cur.fetchall()]
    run["step_runs"] = step_runs
    return run


@router.post("/runs/{run_id}/steps/{step_run_id}/complete")
async def complete_step(request: Request, run_id: UUID, step_run_id: UUID, body: CompleteStepBody) -> dict:
    tid, pid = await _require_operate(request)
    async with db_connection() as conn:
        cur = await conn.execute(
            """
            SELECT sr.id, sr.position, sr.status, ws.approval_required
              FROM g1.workflow_step_run sr
              JOIN g1.workflow_step ws ON ws.id = sr.step_id
             WHERE sr.id=%s AND sr.run_id=%s AND sr.tenant_id=%s
            """,
            (step_run_id, run_id, tid),
        )
        cols = [d.name for d in cur.description]
        raw = await cur.fetchone()
        if raw is None:
            raise HTTPException(status_code=404, detail="step run not found")
        sr = dict(zip(cols, raw))
        if sr["status"] not in ("running", "pending"):
            raise HTTPException(status_code=409, detail=f"step is {sr['status']}, cannot complete")
        new_status = "waiting_approval" if sr["approval_required"] else "completed"
        await conn.execute(
            "UPDATE g1.workflow_step_run SET status=%s, output=%s, finished_at=now() WHERE id=%s",
            (new_status, body.output, step_run_id),
        )
        if new_status == "waiting_approval":
            await conn.execute(
                "UPDATE g1.workflow_run SET status='waiting_approval' WHERE id=%s AND tenant_id=%s",
                (run_id, tid),
            )
            await record_audit_event(
                conn, tid,
                action="workflow.step.completed",
                actor_kind="operator",
                actor_id=pid,
                subject_type="workflow_step_run",
                subject_id=str(step_run_id),
                detail={"run_id": str(run_id), "status": new_status},
            )
            return {"step_run_id": str(step_run_id), "status": new_status}
        cur = await conn.execute(
            "SELECT id, position FROM g1.workflow_step_run "
            "WHERE run_id=%s AND status='pending' ORDER BY position LIMIT 1",
            (run_id,),
        )
        cols2 = [d.name for d in cur.description]
        next_raw = await cur.fetchone()
        if next_raw:
            next_sr = dict(zip(cols2, next_raw))
            await conn.execute(
                "UPDATE g1.workflow_step_run SET status='running', started_at=now() WHERE id=%s",
                (next_sr["id"],),
            )
            await conn.execute(
                "UPDATE g1.workflow_run SET status='running', current_step_position=%s WHERE id=%s",
                (next_sr["position"], run_id),
            )
        else:
            await conn.execute(
                "UPDATE g1.workflow_run SET status='completed', finished_at=now() WHERE id=%s",
                (run_id,),
            )
        await record_audit_event(
            conn, tid,
            action="workflow.step.completed",
            actor_kind="operator",
            actor_id=pid,
            subject_type="workflow_step_run",
            subject_id=str(step_run_id),
            detail={"run_id": str(run_id), "status": new_status},
        )
    return {"step_run_id": str(step_run_id), "status": new_status}


@router.post("/runs/{run_id}/steps/{step_run_id}/approve")
async def approve_step(request: Request, run_id: UUID, step_run_id: UUID) -> dict:
    tid, pid = await _require_admin_ctx(request)
    async with db_connection() as conn:
        cur = await conn.execute(
            "SELECT id, position FROM g1.workflow_step_run "
            "WHERE id=%s AND run_id=%s AND tenant_id=%s AND status='waiting_approval'",
            (step_run_id, run_id, tid),
        )
        raw = await cur.fetchone()
        if raw is None:
            raise HTTPException(status_code=409, detail="step not found or not waiting for approval")
        await conn.execute(
            "UPDATE g1.workflow_step_run SET status='approved', approved_by=%s, approved_at=now() WHERE id=%s",
            (pid, step_run_id),
        )
        cur = await conn.execute(
            "SELECT id, position FROM g1.workflow_step_run "
            "WHERE run_id=%s AND status='pending' ORDER BY position LIMIT 1",
            (run_id,),
        )
        cols2 = [d.name for d in cur.description]
        next_raw = await cur.fetchone()
        if next_raw:
            next_sr = dict(zip(cols2, next_raw))
            await conn.execute(
                "UPDATE g1.workflow_step_run SET status='running', started_at=now() WHERE id=%s",
                (next_sr["id"],),
            )
            await conn.execute(
                "UPDATE g1.workflow_run SET status='running', current_step_position=%s WHERE id=%s",
                (next_sr["position"], run_id),
            )
        else:
            await conn.execute(
                "UPDATE g1.workflow_run SET status='completed', finished_at=now() WHERE id=%s",
                (run_id,),
            )
        await record_audit_event(
            conn, tid,
            action="workflow.step.approved",
            actor_kind="operator",
            actor_id=pid,
            subject_type="workflow_step_run",
            subject_id=str(step_run_id),
            detail={"run_id": str(run_id)},
        )
    return {"step_run_id": str(step_run_id), "status": "approved"}


@router.post("/runs/{run_id}/steps/{step_run_id}/reject")
async def reject_step(request: Request, run_id: UUID, step_run_id: UUID, body: RejectStepBody) -> dict:
    tid, pid = await _require_admin_ctx(request)
    async with db_connection() as conn:
        cur = await conn.execute(
            "SELECT id FROM g1.workflow_step_run "
            "WHERE id=%s AND run_id=%s AND tenant_id=%s AND status='waiting_approval'",
            (step_run_id, run_id, tid),
        )
        if await cur.fetchone() is None:
            raise HTTPException(status_code=409, detail="step not found or not waiting for approval")
        await conn.execute(
            "UPDATE g1.workflow_step_run SET status='rejected', rejection_reason=%s, finished_at=now() WHERE id=%s",
            (body.reason or None, step_run_id),
        )
        await conn.execute(
            "UPDATE g1.workflow_run SET status='failed', finished_at=now() WHERE id=%s",
            (run_id,),
        )
        await record_audit_event(
            conn, tid,
            action="workflow.step.rejected",
            actor_kind="operator",
            actor_id=pid,
            subject_type="workflow_step_run",
            subject_id=str(step_run_id),
            detail={"run_id": str(run_id), "reason": body.reason or None},
        )
    return {"step_run_id": str(step_run_id), "status": "rejected"}


@router.post("/runs/{run_id}/cancel")
async def cancel_run(request: Request, run_id: UUID) -> dict:
    tid, pid = await _require_operate(request)
    async with db_connection() as conn:
        cur = await conn.execute(
            "UPDATE g1.workflow_run SET status='cancelled', finished_at=now() "
            "WHERE id=%s AND tenant_id=%s AND status IN ('running','waiting_approval') RETURNING id",
            (run_id, tid),
        )
        if await cur.fetchone() is None:
            raise HTTPException(status_code=409, detail="run not found or already finished")
        await record_audit_event(
            conn, tid,
            action="workflow.run.cancelled",
            actor_kind="operator",
            actor_id=pid,
            subject_type="workflow_run",
            subject_id=str(run_id),
        )
    return {"run_id": str(run_id), "cancelled": True}


# ── Clone ─────────────────────────────────────────────────────────────────────

@router.post("/{workflow_id}/clone", status_code=status.HTTP_201_CREATED)
async def clone_workflow(request: Request, workflow_id: UUID, body: CloneBody) -> dict:
    """Clone a workflow + steps to a target tenant. Requires platform admin."""
    platform_admin_id = await _require_platform_admin(request)
    clone_ctx = getattr(request.state, "jlmirror_context", None) or {}
    platform_tenant_id = clone_ctx.get("tenant_id", "")
    target_tenant_id = body.target_tenant_id
    async with db_connection() as conn:
        cur = await conn.execute(
            "SELECT id, name, description FROM g1.workflow WHERE id=%s AND status='active'",
            (workflow_id,),
        )
        cols = [d.name for d in cur.description]
        wf_raw = await cur.fetchone()
        if wf_raw is None:
            raise HTTPException(status_code=404, detail="workflow not found or archived")
        wf = dict(zip(cols, wf_raw))
        cur = await conn.execute("SELECT id FROM g1.tenant WHERE id=%s", (target_tenant_id,))
        if await cur.fetchone() is None:
            raise HTTPException(status_code=404, detail="target tenant not found")
        new_name = (body.new_name or wf["name"]).strip()
        cur = await conn.execute(
            "INSERT INTO g1.workflow (tenant_id, name, description, cloned_from) "
            "VALUES (%s, %s, %s, %s) RETURNING id, name",
            (target_tenant_id, new_name, wf["description"], workflow_id),
        )
        new_cols = [d.name for d in cur.description]
        new_wf = dict(zip(new_cols, await cur.fetchone()))
        cur = await conn.execute(
            "SELECT position, name, description, step_type, config, approval_required "
            "FROM g1.workflow_step WHERE workflow_id=%s ORDER BY position",
            (workflow_id,),
        )
        step_cols = [d.name for d in cur.description]
        steps = [dict(zip(step_cols, r)) for r in await cur.fetchall()]
        for s in steps:
            await conn.execute(
                """
                INSERT INTO g1.workflow_step
                    (workflow_id, tenant_id, position, name, description, step_type, config, approval_required)
                VALUES (%s, %s, %s, %s, %s, %s, %s::jsonb, %s)
                """,
                (new_wf["id"], target_tenant_id, s["position"],
                 s["name"], s["description"], s["step_type"],
                 json.dumps(dict(s["config"] or {})), s["approval_required"]),
            )
        await record_audit_event(
            conn, platform_tenant_id,
            action="workflow.cloned",
            actor_kind="platform_admin",
            actor_id=platform_admin_id,
            subject_type="workflow",
            subject_id=str(new_wf["id"]),
            detail={"source_workflow_id": str(workflow_id), "target_tenant_id": str(target_tenant_id)},
        )
    return {"id": str(new_wf["id"]), "name": new_wf["name"], "target_tenant_id": str(target_tenant_id)}
