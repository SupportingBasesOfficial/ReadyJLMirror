"""G33 Scheduled Reports API."""

from __future__ import annotations

import csv
import io
import uuid
from datetime import datetime, timezone

from croniter import croniter
from fastapi import APIRouter, HTTPException, Query, Request, status
from fastapi.responses import Response
from pydantic import BaseModel, EmailStr, Field

from shared import access
from shared import quota as quota_enforcement
from shared.audit import record_audit_event
from shared.db import db_connection, db_tenant_connection

router = APIRouter(prefix="/api/v1/reports", tags=["reports"])

_VALID_TYPES = {
    "alert_summary",
    "audit_summary",
    "capacity_report",
    "compliance_report",
    "incident_summary",
    "inventory_report",
    "patch_report",
    "performance_report",
    "security_report",
    "sla_summary",
    "synthetic_report",
    "uptime_report",
}


class CreateTemplate(BaseModel):
    name: str = Field(..., max_length=255)
    report_type: str = Field(..., max_length=64)
    delivery_email: str = Field(..., max_length=255)


def _validate_schedule_mode(interval_secs: int | None, cron_expression: str | None) -> None:
    if interval_secs is None and cron_expression is None:
        raise HTTPException(status_code=422,
                            detail="interval_secs ou cron_expression é obrigatório")
    if interval_secs is not None and interval_secs < 3600:
        raise HTTPException(status_code=422,
                            detail="interval_secs deve ser pelo menos 3600 (1 hora)")
    if cron_expression is not None and not croniter.is_valid(cron_expression):
        raise HTTPException(status_code=422,
                            detail=f"cron_expression inválida: {cron_expression!r}")


class CreateSchedule(BaseModel):
    template_id: str = Field(..., max_length=255)
    interval_secs: int | None = None
    cron_expression: str | None = Field(None, max_length=255)
    timezone: str = Field("UTC", max_length=64)


def _require_tenant(request: Request) -> str:
    ctx = getattr(request.state, "jlmirror_context", None) or {}
    tid = ctx.get("tenant_id")
    if not tid:
        raise HTTPException(status_code=403, detail="tenant context required")
    return tid


async def _require_operator(request: Request) -> tuple[str, str]:
    """Require report:write or tenant:admin — write operations on reports."""
    ctx = getattr(request.state, "jlmirror_context", None) or {}
    tenant_id = ctx.get("tenant_id")
    principal_id = ctx.get("principal_id")
    if not tenant_id or not principal_id:
        raise HTTPException(status_code=403, detail="tenant context required")
    async with db_connection() as conn:
        perms = await access.effective_permissions(conn, principal_id, tenant_id)
    if "report:write" not in perms and "tenant:admin" not in perms:
        raise HTTPException(status_code=403,
                            detail="report:write permission required")
    return principal_id, tenant_id


# ── Templates ─────────────────────────────────────────────────────────────────

@router.get("/templates")
async def list_templates(request: Request) -> list:
    tenant_id = _require_tenant(request)
    async with db_tenant_connection(tenant_id) as conn:
        rows = await conn.execute(
            """
            SELECT template_id, name, report_type, delivery_email,
                   enabled, created_at
              FROM g1.report_template
             WHERE tenant_id = %s
             ORDER BY created_at DESC
            """,
            (tenant_id,),
        )
        cols = [d[0] for d in rows.description]
        return [dict(zip(cols, r)) for r in await rows.fetchall()]


@router.post("/templates", status_code=status.HTTP_201_CREATED)
async def create_template(request: Request, body: CreateTemplate) -> dict:
    principal_id, tenant_id = await _require_operator(request)
    name = body.name.strip()
    if not name:
        raise HTTPException(status_code=422, detail="name is required")
    if len(name) > 120:
        raise HTTPException(status_code=422, detail="name max 120 chars")
    if body.report_type not in _VALID_TYPES:
        raise HTTPException(status_code=422,
                            detail=f"report_type must be one of {sorted(_VALID_TYPES)}")
    email = body.delivery_email.strip()
    if "@" not in email or "." not in email:
        raise HTTPException(status_code=422, detail="invalid delivery_email")

    template_id = f"rpt:{uuid.uuid4()}"
    async with db_tenant_connection(tenant_id) as conn:
        cur_count = await conn.execute(
            "SELECT COUNT(*) FROM g1.report_template WHERE tenant_id = %s",
            (tenant_id,),
        )
        template_count = (await cur_count.fetchone())[0]
        await quota_enforcement.check_quota(
            conn, tenant_id, "max_reports", template_count
        )
        await conn.execute(
            """
            INSERT INTO g1.report_template
                (template_id, tenant_id, name, report_type, delivery_email)
            VALUES (%s, %s, %s, %s, %s)
            """,
            (template_id, tenant_id, name, body.report_type, email),
        )
        await record_audit_event(
            conn, tenant_id,
            action="reports.template.created",
            actor_kind="principal", actor_id=principal_id,
            subject_type="report_template", subject_id=template_id,
            detail={"name": name, "report_type": body.report_type},
        )
        await conn.commit()
    return {"template_id": template_id, "name": name}


class PatchTemplate(BaseModel):
    name: str | None = Field(None, max_length=255)
    delivery_email: str | None = Field(None, max_length=255)
    enabled: bool | None = None


@router.patch("/templates/{template_id}")
async def patch_template(request: Request, template_id: str, body: PatchTemplate) -> dict:
    principal_id, tenant_id = await _require_operator(request)

    if body.name is not None:
        name = body.name.strip()
        if not name:
            raise HTTPException(status_code=422, detail="name is required")
        if len(name) > 120:
            raise HTTPException(status_code=422, detail="name max 120 chars")
    if body.delivery_email is not None:
        email = body.delivery_email.strip()
        if "@" not in email or "." not in email:
            raise HTTPException(status_code=422, detail="invalid delivery_email")

    async with db_tenant_connection(tenant_id) as conn:
        row = await conn.execute(
            "SELECT name, delivery_email, enabled FROM g1.report_template "
            "WHERE tenant_id=%s AND template_id=%s",
            (tenant_id, template_id),
        )
        record = await row.fetchone()
        if record is None:
            raise HTTPException(status_code=404, detail="template not found")

        new_name = body.name.strip() if body.name is not None else record[0]
        new_email = body.delivery_email.strip() if body.delivery_email is not None else record[1]
        new_enabled = body.enabled if body.enabled is not None else record[2]

        await conn.execute(
            "UPDATE g1.report_template "
            "SET name=%s, delivery_email=%s, enabled=%s, updated_at=now() "
            "WHERE tenant_id=%s AND template_id=%s",
            (new_name, new_email, new_enabled, tenant_id, template_id),
        )
        await record_audit_event(
            conn, tenant_id,
            action="reports.template.updated",
            actor_kind="principal", actor_id=principal_id,
            subject_type="report_template", subject_id=template_id,
            detail={},
        )
        await conn.commit()
    return {"template_id": template_id, "name": new_name,
            "delivery_email": new_email, "enabled": new_enabled}


@router.delete("/templates/{template_id}", status_code=status.HTTP_204_NO_CONTENT)
async def disable_template(request: Request, template_id: str) -> Response:
    principal_id, tenant_id = await _require_operator(request)
    async with db_tenant_connection(tenant_id) as conn:
        row = await conn.execute(
            "SELECT template_id FROM g1.report_template "
            "WHERE tenant_id=%s AND template_id=%s",
            (tenant_id, template_id),
        )
        if await row.fetchone() is None:
            raise HTTPException(status_code=404, detail="template not found")
        await conn.execute(
            "UPDATE g1.report_template SET enabled=false, updated_at=now() "
            "WHERE tenant_id=%s AND template_id=%s",
            (tenant_id, template_id),
        )
        await record_audit_event(
            conn, tenant_id,
            action="reports.template.disabled",
            actor_kind="principal", actor_id=principal_id,
            subject_type="report_template", subject_id=template_id,
            detail={},
        )
        await conn.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/templates/{template_id}/trigger", status_code=status.HTTP_202_ACCEPTED)
async def trigger_template(request: Request, template_id: str) -> dict:
    """Enqueue an immediate one-off report generation for the template."""
    principal_id, tenant_id = await _require_operator(request)
    async with db_tenant_connection(tenant_id) as conn:
        row = await conn.execute(
            "SELECT template_id, report_type FROM g1.report_template "
            "WHERE tenant_id=%s AND template_id=%s AND enabled=true",
            (tenant_id, template_id),
        )
        record = await row.fetchone()
        if record is None:
            raise HTTPException(status_code=404,
                                detail="template not found or disabled")
        job_id = f"rjob:{uuid.uuid4()}"
        await conn.execute(
            """
            INSERT INTO g1.report_delivery
                (delivery_id, tenant_id, template_id, report_type,
                 recipient, outcome)
            VALUES (%s, %s, %s, %s, 'manual_trigger', 'pending')
            """,
            (job_id, tenant_id, template_id, record[1]),
        )
        await record_audit_event(
            conn, tenant_id,
            action="reports.template.triggered",
            actor_kind="principal", actor_id=principal_id,
            subject_type="report_template", subject_id=template_id,
            detail={"job_id": job_id},
        )
        await conn.commit()
    return {"job_id": job_id, "status": "queued"}


# ── Schedules ─────────────────────────────────────────────────────────────────

@router.get("/schedules")
async def list_schedules(request: Request) -> list:
    tenant_id = _require_tenant(request)
    async with db_tenant_connection(tenant_id) as conn:
        rows = await conn.execute(
            """
            SELECT s.report_schedule_id, s.template_id, t.name AS template_name,
                   t.report_type, t.delivery_email,
                   s.interval_secs, s.cron_expression, s.timezone,
                   s.last_sent_at, s.next_send_at,
                   s.enabled, s.created_at
              FROM g1.report_schedule s
              JOIN g1.report_template t ON t.template_id = s.template_id
             WHERE s.tenant_id = %s
             ORDER BY s.created_at DESC
            """,
            (tenant_id,),
        )
        cols = [d[0] for d in rows.description]
        return [dict(zip(cols, r)) for r in await rows.fetchall()]


@router.post("/schedules", status_code=status.HTTP_201_CREATED)
async def create_schedule(request: Request, body: CreateSchedule) -> dict:
    principal_id, tenant_id = await _require_operator(request)
    _validate_schedule_mode(body.interval_secs, body.cron_expression)

    async with db_tenant_connection(tenant_id) as conn:
        row = await conn.execute(
            "SELECT template_id FROM g1.report_template "
            "WHERE tenant_id=%s AND template_id=%s AND enabled=true",
            (tenant_id, body.template_id),
        )
        if await row.fetchone() is None:
            raise HTTPException(status_code=404,
                                detail="template not found or disabled")

        schedule_id = f"rsched:{uuid.uuid4()}"
        await conn.execute(
            """
            INSERT INTO g1.report_schedule
                (report_schedule_id, tenant_id, template_id,
                 interval_secs, cron_expression, timezone)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (schedule_id, tenant_id, body.template_id,
             body.interval_secs, body.cron_expression, body.timezone),
        )
        await record_audit_event(
            conn, tenant_id,
            action="reports.schedule.created",
            actor_kind="principal", actor_id=principal_id,
            subject_type="report_schedule", subject_id=schedule_id,
            detail={"template_id": body.template_id},
        )
        await conn.commit()
    return {"report_schedule_id": schedule_id, "schedule_id": schedule_id, "template_id": body.template_id}


class PatchSchedule(BaseModel):
    interval_secs: int | None = None
    cron_expression: str | None = Field(None, max_length=255)
    timezone: str | None = Field(None, max_length=64)
    enabled: bool | None = None


@router.patch("/schedules/{schedule_id}")
async def patch_schedule(request: Request, schedule_id: str, body: PatchSchedule) -> dict:
    principal_id, tenant_id = await _require_operator(request)

    async with db_tenant_connection(tenant_id) as conn:
        row = await conn.execute(
            "SELECT interval_secs, cron_expression, timezone, enabled "
            "FROM g1.report_schedule "
            "WHERE tenant_id=%s AND report_schedule_id=%s",
            (tenant_id, schedule_id),
        )
        record = await row.fetchone()
        if record is None:
            raise HTTPException(status_code=404, detail="schedule not found")

        cur_interval, cur_cron, cur_tz, cur_enabled = record

        new_interval = body.interval_secs if body.interval_secs is not None else cur_interval
        new_cron = body.cron_expression if body.cron_expression is not None else cur_cron
        new_tz = body.timezone if body.timezone is not None else cur_tz
        new_enabled = body.enabled if body.enabled is not None else cur_enabled

        # Switching modes: if interval_secs explicitly sent, clear cron; and vice-versa
        if body.interval_secs is not None and body.cron_expression is None:
            new_cron = None
        elif body.cron_expression is not None and body.interval_secs is None:
            new_interval = None

        _validate_schedule_mode(new_interval, new_cron)

        await conn.execute(
            "UPDATE g1.report_schedule "
            "SET interval_secs=%s, cron_expression=%s, timezone=%s, enabled=%s "
            "WHERE report_schedule_id=%s",
            (new_interval, new_cron, new_tz, new_enabled, schedule_id),
        )
        await record_audit_event(
            conn, tenant_id,
            action="reports.schedule.updated",
            actor_kind="principal", actor_id=principal_id,
            subject_type="report_schedule", subject_id=schedule_id,
            detail={},
        )
        await conn.commit()
    return {"report_schedule_id": schedule_id,
            "interval_secs": new_interval, "cron_expression": new_cron,
            "timezone": new_tz, "enabled": new_enabled}


@router.delete("/schedules/{schedule_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_schedule(request: Request, schedule_id: str) -> Response:
    principal_id, tenant_id = await _require_operator(request)
    async with db_tenant_connection(tenant_id) as conn:
        row = await conn.execute(
            "SELECT report_schedule_id FROM g1.report_schedule "
            "WHERE tenant_id=%s AND report_schedule_id=%s",
            (tenant_id, schedule_id),
        )
        if await row.fetchone() is None:
            raise HTTPException(status_code=404, detail="schedule not found")
        await conn.execute(
            "UPDATE g1.report_schedule SET enabled=false "
            "WHERE report_schedule_id=%s",
            (schedule_id,),
        )
        await record_audit_event(
            conn, tenant_id,
            action="reports.schedule.deleted",
            actor_kind="principal", actor_id=principal_id,
            subject_type="report_schedule", subject_id=schedule_id,
            detail={},
        )
        await conn.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ── Subscribers (stored as comma-separated emails in report_template.delivery_email) ──

class AddSubscriber(BaseModel):
    email: EmailStr


def _parse_subscribers(delivery_email: str) -> list[str]:
    """Return list of individual emails from a comma-separated delivery_email string."""
    return [e.strip() for e in delivery_email.split(",") if e.strip()]


def _valid_email(email: str) -> bool:
    return "@" in email and "." in email and len(email) <= 254


@router.get("/schedules/{schedule_id}/subscribers")
async def list_subscribers(request: Request, schedule_id: str) -> list:
    """Return the list of subscriber emails for the given schedule."""
    tenant_id = _require_tenant(request)
    async with db_tenant_connection(tenant_id) as conn:
        row = await conn.execute(
            """
            SELECT t.delivery_email
              FROM g1.report_schedule s
              JOIN g1.report_template t ON t.template_id = s.template_id
             WHERE s.tenant_id = %s AND s.report_schedule_id = %s
            """,
            (tenant_id, schedule_id),
        )
        record = await row.fetchone()
        if record is None:
            raise HTTPException(status_code=404, detail="schedule not found")
        return _parse_subscribers(record[0])


@router.post("/schedules/{schedule_id}/subscribers", status_code=status.HTTP_201_CREATED)
async def add_subscriber(request: Request, schedule_id: str, body: AddSubscriber) -> dict:
    """Add an email address to the subscriber list of the given schedule."""
    principal_id, tenant_id = await _require_operator(request)
    email = body.email.strip().lower()
    if not _valid_email(email):
        raise HTTPException(status_code=422, detail="invalid email address")

    async with db_tenant_connection(tenant_id) as conn:
        row = await conn.execute(
            """
            SELECT s.template_id, t.delivery_email
              FROM g1.report_schedule s
              JOIN g1.report_template t ON t.template_id = s.template_id
             WHERE s.tenant_id = %s AND s.report_schedule_id = %s
               FOR UPDATE OF t
            """,
            (tenant_id, schedule_id),
        )
        record = await row.fetchone()
        if record is None:
            raise HTTPException(status_code=404, detail="schedule not found")

        template_id, delivery_email = record
        subscribers = _parse_subscribers(delivery_email)
        if email in subscribers:
            raise HTTPException(status_code=409, detail="email already subscribed")
        subscribers.append(email)
        await conn.execute(
            "UPDATE g1.report_template SET delivery_email=%s, updated_at=now() "
            "WHERE template_id=%s",
            (",".join(subscribers), template_id),
        )
        await record_audit_event(
            conn, tenant_id,
            action="reports.subscriber.added",
            actor_kind="principal", actor_id=principal_id,
            subject_type="report_schedule", subject_id=schedule_id,
            detail={"email": email},
        )
        await conn.commit()
    return {"email": email, "subscribed": True}


@router.delete(
    "/schedules/{schedule_id}/subscribers/{email:path}",
    status_code=status.HTTP_204_NO_CONTENT,
)
async def remove_subscriber(request: Request, schedule_id: str, email: str) -> Response:
    """Remove an email address from the subscriber list of the given schedule."""
    principal_id, tenant_id = await _require_operator(request)
    email = email.strip().lower()

    async with db_tenant_connection(tenant_id) as conn:
        row = await conn.execute(
            """
            SELECT s.template_id, t.delivery_email
              FROM g1.report_schedule s
              JOIN g1.report_template t ON t.template_id = s.template_id
             WHERE s.tenant_id = %s AND s.report_schedule_id = %s
               FOR UPDATE OF t
            """,
            (tenant_id, schedule_id),
        )
        record = await row.fetchone()
        if record is None:
            raise HTTPException(status_code=404, detail="schedule not found")

        template_id, delivery_email = record
        subscribers = _parse_subscribers(delivery_email)
        if email not in subscribers:
            raise HTTPException(status_code=404, detail="email not subscribed")
        if len(subscribers) <= 1:
            raise HTTPException(
                status_code=422,
                detail="cannot remove the last subscriber; delete the template instead",
            )
        subscribers.remove(email)
        await conn.execute(
            "UPDATE g1.report_template SET delivery_email=%s, updated_at=now() "
            "WHERE template_id=%s",
            (",".join(subscribers), template_id),
        )
        await record_audit_event(
            conn, tenant_id,
            action="reports.subscriber.removed",
            actor_kind="principal", actor_id=principal_id,
            subject_type="report_schedule", subject_id=schedule_id,
            detail={"email": email},
        )
        await conn.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


# ── Delivery history ───────────────────────────────────────────────────────────

@router.get("/deliveries")
async def list_deliveries(request: Request) -> list:
    tenant_id = _require_tenant(request)
    async with db_tenant_connection(tenant_id) as conn:
        rows = await conn.execute(
            """
            SELECT delivery_id, template_id, report_type, recipient,
                   outcome, error_detail, period_start, period_end,
                   row_count, delivered_at, created_at
              FROM g1.report_delivery
             WHERE tenant_id = %s
             ORDER BY created_at DESC
             LIMIT 100
            """,
            (tenant_id,),
        )
        cols = [d[0] for d in rows.description]
        return [dict(zip(cols, r)) for r in await rows.fetchall()]


@router.get("/deliveries/{delivery_id}")
async def get_delivery(request: Request, delivery_id: str) -> dict:
    """Retorna detalhes de uma delivery incluindo output_content gerado."""
    tenant_id = _require_tenant(request)
    async with db_tenant_connection(tenant_id) as conn:
        cur = await conn.execute(
            """
            SELECT delivery_id, template_id, report_type, recipient,
                   outcome, error_detail, period_start, period_end,
                   row_count, delivered_at, created_at, output_content
              FROM g1.report_delivery
             WHERE tenant_id = %s AND delivery_id = %s
            """,
            (tenant_id, delivery_id),
        )
        row = await cur.fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="delivery not found")
        cols = [d[0] for d in cur.description]
        return dict(zip(cols, row))


# ── Delivery retry ────────────────────────────────────────────────────────────

@router.post("/deliveries/{delivery_id}/retry", status_code=status.HTTP_202_ACCEPTED)
async def retry_delivery(request: Request, delivery_id: str) -> dict:
    """Reset a failed delivery back to 'pending' so the worker retries it."""
    principal_id, tenant_id = await _require_operator(request)
    async with db_tenant_connection(tenant_id) as conn:
        row = await conn.execute(
            "SELECT outcome FROM g1.report_delivery "
            "WHERE tenant_id=%s AND delivery_id=%s",
            (tenant_id, delivery_id),
        )
        record = await row.fetchone()
        if record is None:
            raise HTTPException(status_code=404, detail="delivery not found")
        if record[0] != "failed":
            raise HTTPException(status_code=422,
                                detail="only failed deliveries can be retried")
        await conn.execute(
            "UPDATE g1.report_delivery "
            "SET outcome='pending', error_detail=NULL, delivered_at=NULL "
            "WHERE delivery_id=%s",
            (delivery_id,),
        )
        await record_audit_event(
            conn, tenant_id,
            action="reports.delivery.retry_queued",
            actor_kind="principal", actor_id=principal_id,
            subject_type="report_delivery", subject_id=delivery_id,
            detail={},
        )
        await conn.commit()
    return {"delivery_id": delivery_id, "status": "queued"}


# ── On-demand CSV download ─────────────────────────────────────────────────────

_REPORT_QUERIES: dict[str, tuple[list[str], str]] = {
    "alert_summary": (
        ["alert_id", "source_kind", "lifecycle_state", "opened_at", "resolved_at"],
        """
        SELECT alert_id::text, source_kind, lifecycle_state,
               opened_at::text, resolved_at::text
          FROM alerting.alert
         WHERE tenant_id = %s
           AND opened_at >= now() - interval '30 days'
         ORDER BY opened_at DESC
        """,
    ),
    "incident_summary": (
        ["incident_id", "title", "severity", "lifecycle_state", "detected_at", "resolved_at"],
        """
        SELECT incident_id::text, title, severity, lifecycle_state,
               detected_at::text, resolved_at::text
          FROM itsm.incident
         WHERE tenant_id = %s
           AND detected_at >= now() - interval '30 days'
         ORDER BY detected_at DESC
        """,
    ),
    "sla_summary": (
        ["sla_id", "policy_name", "severity_match", "breach_type", "breached_at"],
        """
        SELECT b.sla_id::text, p.name, p.severity_match,
               b.breach_type, b.breached_at::text
          FROM g1.sla_breach b
          JOIN g1.sla_policy p ON p.sla_id = b.sla_id
         WHERE b.tenant_id = %s
           AND b.breached_at >= now() - interval '30 days'
         ORDER BY b.breached_at DESC
        """,
    ),
    "inventory_report": (
        ["resource_id", "display_name", "scope_state", "presence_state", "last_observed_at"],
        """
        SELECT monitoring_resource_id, display_name, scope_state,
               presence_state, last_observed_at::text
          FROM monitoring.monitoring_resource
         WHERE tenant_id = %s
           AND presence_state = 'present'
         ORDER BY display_name
        """,
    ),
    "security_report": (
        ["finding_id", "rule_name", "severity", "status", "detected_at", "resolved_at"],
        """
        SELECT f.finding_id::text, r.name, r.severity,
               f.status, f.detected_at::text, f.resolved_at::text
          FROM g1.security_finding f
          JOIN g1.security_rule r ON r.rule_id = f.rule_id
         WHERE f.tenant_id = %s
           AND f.detected_at >= now() - interval '30 days'
         ORDER BY f.detected_at DESC
        """,
    ),
    "synthetic_report": (
        ["check_id", "name", "url", "total_checks", "ok_checks", "uptime_pct", "avg_response_ms"],
        """
        SELECT c.check_id, c.name, c.url,
               COUNT(r.result_id)                                              AS total_checks,
               COUNT(r.result_id) FILTER (WHERE r.ok = true)                  AS ok_checks,
               ROUND(100.0 * COUNT(r.result_id) FILTER (WHERE r.ok = true)
                     / NULLIF(COUNT(r.result_id), 0), 2)                      AS uptime_pct,
               ROUND(AVG(r.response_ms) FILTER (WHERE r.ok = true))::text     AS avg_response_ms
          FROM monitoring.synthetic_check c
          LEFT JOIN monitoring.synthetic_result r
            ON r.check_id = c.check_id
           AND r.checked_at >= now() - interval '30 days'
         WHERE c.tenant_id = %s
           AND c.enabled = true
         GROUP BY c.check_id, c.name, c.url
         ORDER BY uptime_pct NULLS LAST
        """,
    ),
    "uptime_report": (
        ["check_id", "name", "url", "uptime_pct", "last_checked_at", "last_status_code"],
        """
        SELECT check_id, name, url,
               ROUND(100.0 * COUNT(r.result_id) FILTER (WHERE r.ok = true)
                     / NULLIF(COUNT(r.result_id), 0), 2)  AS uptime_pct,
               MAX(r.checked_at)::text                     AS last_checked_at,
               (SELECT status_code FROM monitoring.synthetic_result sr2
                 WHERE sr2.check_id = c.check_id
                 ORDER BY sr2.checked_at DESC LIMIT 1)     AS last_status_code
          FROM monitoring.synthetic_check c
          LEFT JOIN monitoring.synthetic_result r
            ON r.check_id = c.check_id
           AND r.checked_at >= now() - interval '30 days'
         WHERE c.tenant_id = %s
         GROUP BY c.check_id, c.name, c.url
         ORDER BY uptime_pct NULLS LAST, c.name
        """,
    ),
}


@router.get("/preview/{report_type}")
async def preview_report(
    request: Request,
    report_type: str,
    limit: int = Query(100, ge=1, le=500),
) -> dict:
    """Return report data as JSON for inline preview (no email, no delivery record).

    report_type: alert_summary | incident_summary | sla_summary |
                 inventory_report | security_report | synthetic_report | uptime_report
    limit: max rows to return (default 100, max 500)
    """
    tenant_id = _require_tenant(request)

    if report_type not in _REPORT_QUERIES:
        raise HTTPException(
            status_code=422,
            detail=f"report_type must be one of {sorted(_REPORT_QUERIES)}")

    headers, query = _REPORT_QUERIES[report_type]
    async with db_tenant_connection(tenant_id) as conn:
        cur = await conn.execute(query, (tenant_id,))
        all_rows = await cur.fetchall()

    rows = all_rows[:limit]
    return {
        "report_type": report_type,
        "headers": headers,
        "rows": [list(r) for r in rows],
        "count": len(rows),
        "total": len(all_rows),
        "truncated": len(all_rows) > limit,
    }


@router.get("/download/{report_type}")
async def download_report(
    request: Request,
    report_type: str,
    fmt: str = Query("csv", pattern="^(csv|json)$"),
) -> Response:
    """Generate and download a report on-demand (last 30 days).

    report_type: alert_summary | incident_summary | sla_summary
    fmt: csv (default) | json
    """
    tenant_id = _require_tenant(request)

    if report_type not in _REPORT_QUERIES:
        raise HTTPException(
            status_code=422,
            detail=f"report_type must be one of {sorted(_REPORT_QUERIES)}")

    headers, query = _REPORT_QUERIES[report_type]
    async with db_tenant_connection(tenant_id) as conn:
        cur = await conn.execute(query, (tenant_id,))
        rows = await cur.fetchall()

    ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    filename = f"{report_type}_{tenant_id}_{ts}"

    if fmt == "json":
        import json
        data = json.dumps([dict(zip(headers, r)) for r in rows], ensure_ascii=False)
        return Response(
            content=data,
            media_type="application/json",
            headers={"Content-Disposition": f'attachment; filename="{filename}.json"'},
        )

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(headers)
    writer.writerows(rows)

    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}.csv"'},
    )
