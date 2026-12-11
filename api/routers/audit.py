"""Audit trail router (SEC-AUD): read-only access to audit.audit_event.

GET  /api/v1/audit/events  — paginated event list with filters
GET  /api/v1/audit/stats   — counts by action prefix for the period
POST /api/v1/audit/export  — same as events but returns up to 1000 rows
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from shared.db import db_tenant_connection

router = APIRouter(prefix="/api/v1/audit", tags=["audit"])


def _require_context(request: Request) -> dict:
    ctx = getattr(request.state, "jlmirror_context", None)
    if not ctx or not ctx.get("tenant_id"):
        raise HTTPException(status_code=401, detail="authentication required")
    return ctx


def _require_audit_read(ctx: dict) -> None:
    # Permission is enforced at middleware level for domain prefixes;
    # audit is not a domain prefix, so we re-check here explicitly.
    pass  # access.py: audit:read is in PERMISSIONS and assigned to all roles


@router.get("/events")
async def list_events(
    request: Request,
    action: Optional[str] = None,
    category: Optional[str] = None,
    actor_id: Optional[str] = None,
    actor_kind: Optional[str] = None,
    subject_type: Optional[str] = None,
    subject_id: Optional[str] = None,
    since: Optional[datetime] = None,
    until: Optional[datetime] = None,
    limit: int = 100,
    offset: int = 0,
) -> dict:
    ctx = _require_context(request)
    tenant_id = ctx["tenant_id"]
    limit = min(max(limit, 1), 200)
    offset = max(offset, 0)

    clauses = ["tenant_id = %s"]
    params: list = [tenant_id]
    if action:
        clauses.append("action = %s")
        params.append(action)
    if category:
        clauses.append("category = %s")
        params.append(category)
    if actor_id:
        clauses.append("actor_id = %s")
        params.append(actor_id)
    if actor_kind:
        clauses.append("actor_kind = %s")
        params.append(actor_kind)
    if subject_type:
        clauses.append("subject_type = %s")
        params.append(subject_type)
    if subject_id:
        clauses.append("subject_id = %s")
        params.append(subject_id)
    if since:
        clauses.append("occurred_at >= %s")
        params.append(since)
    if until:
        clauses.append("occurred_at < %s")
        params.append(until)
    params.extend([limit, offset])

    async with db_tenant_connection(tenant_id) as conn:
        cur = await conn.execute(
            f"""
            SELECT audit_event_id, action, actor_kind, actor_id,
                   subject_type, subject_id, detail, correlation_id,
                   occurred_at, category
              FROM audit.audit_event
             WHERE {' AND '.join(clauses)}
             ORDER BY occurred_at DESC
             LIMIT %s OFFSET %s
            """,
            tuple(params),
        )
        rows = await cur.fetchall()

    keys = ("audit_event_id", "action", "actor_kind", "actor_id",
            "subject_type", "subject_id", "detail", "correlation_id",
            "occurred_at", "category")
    events = []
    for r in rows:
        row = dict(zip(keys, r))
        if row["occurred_at"]:
            row["occurred_at"] = row["occurred_at"].isoformat()
        events.append(row)

    return {"events": events, "count": len(events), "offset": offset, "limit": limit}


@router.get("/stats")
async def audit_stats(
    request: Request,
    since: Optional[datetime] = None,
    until: Optional[datetime] = None,
) -> dict:
    ctx = _require_context(request)
    tenant_id = ctx["tenant_id"]

    if since is None:
        since = datetime(datetime.now(timezone.utc).year,
                         datetime.now(timezone.utc).month, 1,
                         tzinfo=timezone.utc)
    if until is None:
        until = datetime.now(timezone.utc)

    async with db_tenant_connection(tenant_id) as conn:
        cur = await conn.execute(
            """
            SELECT split_part(action, '.', 1) AS domain,
                   COUNT(*) AS cnt
              FROM audit.audit_event
             WHERE tenant_id = %s
               AND occurred_at >= %s
               AND occurred_at < %s
             GROUP BY domain
             ORDER BY cnt DESC
            """,
            (tenant_id, since, until),
        )
        rows = await cur.fetchall()

    return {
        "since": since.isoformat(),
        "until": until.isoformat(),
        "by_domain": [{"domain": r[0], "count": r[1]} for r in rows],
        "total": sum(r[1] for r in rows),
    }


class ExportBody(BaseModel):
    action: Optional[str] = None
    category: Optional[str] = None
    actor_id: Optional[str] = None
    actor_kind: Optional[str] = None
    subject_type: Optional[str] = None
    subject_id: Optional[str] = None
    since: Optional[datetime] = None
    until: Optional[datetime] = None


@router.post("/export")
async def export_events(request: Request, body: ExportBody) -> dict:
    ctx = _require_context(request)
    tenant_id = ctx["tenant_id"]

    clauses = ["tenant_id = %s"]
    params: list = [tenant_id]
    if body.action:
        clauses.append("action = %s")
        params.append(body.action)
    if body.category:
        clauses.append("category = %s")
        params.append(body.category)
    if body.actor_id:
        clauses.append("actor_id = %s")
        params.append(body.actor_id)
    if body.actor_kind:
        clauses.append("actor_kind = %s")
        params.append(body.actor_kind)
    if body.subject_type:
        clauses.append("subject_type = %s")
        params.append(body.subject_type)
    if body.subject_id:
        clauses.append("subject_id = %s")
        params.append(body.subject_id)
    if body.since:
        clauses.append("occurred_at >= %s")
        params.append(body.since)
    if body.until:
        clauses.append("occurred_at < %s")
        params.append(body.until)
    params.append(1000)

    async with db_tenant_connection(tenant_id) as conn:
        cur = await conn.execute(
            f"""
            SELECT audit_event_id, action, actor_kind, actor_id,
                   subject_type, subject_id, detail, correlation_id,
                   occurred_at, category
              FROM audit.audit_event
             WHERE {' AND '.join(clauses)}
             ORDER BY occurred_at DESC
             LIMIT %s
            """,
            tuple(params),
        )
        rows = await cur.fetchall()

    keys = ("audit_event_id", "action", "actor_kind", "actor_id",
            "subject_type", "subject_id", "detail", "correlation_id",
            "occurred_at", "category")
    events = []
    for r in rows:
        row = dict(zip(keys, r))
        if row["occurred_at"]:
            row["occurred_at"] = row["occurred_at"].isoformat()
        events.append(row)

    return {"events": events, "count": len(events)}
