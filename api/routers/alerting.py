"""Alerting router — canonical G7 alert policy + lifecycle.

Policy mutations (create version, set effective) require
`alerting:operate`; reads require `alerting:read`. Alert
occurrences are created/resolved ONLY by the evaluation engine
(shared/alerting_eval.py) after accepted resyncs — there is no
operator write path to alert lifecycle (the wave4 manual
transition endpoint is superseded).
"""

from __future__ import annotations

import hashlib
import json
from typing import Annotated

from fastapi import APIRouter, Header, HTTPException, Query, Request, status
from pydantic import BaseModel, Field

from api.routers.monitoring import _authoritative_tenant
from shared.audit import record_audit_event
from shared.db import db_tenant_connection

router = APIRouter(prefix="/api/v1/alerting", tags=["alerting"])

_SOURCE_KINDS = ("monitoring_problem", "monitoring_health_projection")
_SEVERITIES = ("unknown", "informational", "warning",
               "degraded", "critical")
_HEALTH_CLASSES = ("unknown", "healthy", "degraded", "unhealthy")


def _content_hash(body: dict) -> str:
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode()).hexdigest()


def _ser(row) -> dict:
    out = dict(row)
    for k, v in out.items():
        if hasattr(v, "isoformat"):
            out[k] = v.isoformat()
    return out


# ---------------------------------------------------------------------------
# Policy administration (tenant:admin of alerting — alerting:operate)
# ---------------------------------------------------------------------------


class PolicyVersionCreate(BaseModel):
    policy_id: str = Field(..., max_length=255)
    source_kind: str = Field(..., max_length=64)  # monitoring_problem | monitoring_health_projection
    problem_min_severity: str | None = Field(None, max_length=64)
    health_classes: list[str] = []
    monitoring_source_id: str | None = Field(None, max_length=255)
    monitoring_resource_id: str | None = Field(None, max_length=255)
    make_effective: bool = True


@router.get("/policies")
async def list_policies(request: Request,
                        tenant_id: str | None = None,
                        limit: int = Query(default=200, ge=1, le=1000),
                        offset: int = Query(default=0, ge=0)) -> list[dict]:
    tenant = _authoritative_tenant(request, tenant_id)
    async with db_tenant_connection(tenant) as conn:
        cur = await conn.execute(
            """
            SELECT pv.policy_id, pv.policy_version, pv.source_kind,
                   pv.problem_min_severity, pv.health_classes,
                   pv.monitoring_source_id, pv.monitoring_resource_id,
                   pv.superseded_at IS NOT NULL AS superseded,
                   ev.enabled AS effective_enabled,
                   ev.policy_version = pv.policy_version
                       AND ev.enabled AS is_effective,
                   pv.created_at
              FROM alerting.alert_policy_version pv
              LEFT JOIN alerting.alert_policy_effective_version ev
                ON ev.tenant_id = pv.tenant_id
               AND ev.policy_id = pv.policy_id
             WHERE pv.tenant_id = %s
             ORDER BY pv.policy_id, pv.policy_version
             LIMIT %s OFFSET %s
            """, (tenant, limit, offset))
        cols = [d.name for d in cur.description]
        return [_ser(dict(zip(cols, r))) for r in await cur.fetchall()]


@router.post("/policies", status_code=status.HTTP_201_CREATED)
async def create_policy_version(request: Request,
                                body: PolicyVersionCreate,
                                tenant_id: str | None = None) -> dict:
    """Create the next immutable policy version. Optionally makes it
    the current effective ENABLED version (superseding the prior)."""
    tenant = _authoritative_tenant(request, tenant_id)
    if body.source_kind not in _SOURCE_KINDS:
        raise HTTPException(status_code=422, detail="bad source_kind")
    if body.source_kind == "monitoring_problem":
        if body.problem_min_severity not in _SEVERITIES:
            raise HTTPException(
                status_code=422,
                detail=f"problem_min_severity must be one of "
                       f"{_SEVERITIES}")
        if body.health_classes:
            raise HTTPException(
                status_code=422,
                detail="health_classes not allowed for "
                       "monitoring_problem")
    else:
        bad = [c for c in body.health_classes
               if c not in _HEALTH_CLASSES]
        if bad or not body.health_classes:
            raise HTTPException(
                status_code=422,
                detail=f"health_classes must be a non-empty subset "
                       f"of {_HEALTH_CLASSES}")

    content = {
        "source_kind": body.source_kind,
        "problem_min_severity": body.problem_min_severity,
        "health_classes": sorted(body.health_classes),
        "monitoring_source_id": body.monitoring_source_id,
        "monitoring_resource_id": body.monitoring_resource_id,
    }
    chash = _content_hash(content)

    async with db_tenant_connection(tenant) as conn:
        await conn.execute(
            "INSERT INTO alerting.alert_policy (tenant_id, policy_id) "
            "VALUES (%s, %s) ON CONFLICT DO NOTHING",
            (tenant, body.policy_id))
        # Lock the policy row to serialize concurrent version creation —
        # prevents two requests from reading the same MAX and inserting
        # duplicate policy_version values.
        await conn.execute(
            "SELECT 1 FROM alerting.alert_policy "
            "WHERE tenant_id = %s AND policy_id = %s FOR UPDATE",
            (tenant, body.policy_id))
        cur = await conn.execute(
            """
            SELECT COALESCE(MAX(policy_version), 0) + 1
              FROM alerting.alert_policy_version
             WHERE tenant_id = %s AND policy_id = %s
            """, (tenant, body.policy_id))
        version = (await cur.fetchone())[0]
        await conn.execute(
            """
            INSERT INTO alerting.alert_policy_version
                (tenant_id, policy_id, policy_version, source_kind,
                 problem_min_severity, health_classes,
                 monitoring_source_id, monitoring_resource_id,
                 content_hash)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
            """,
            (tenant, body.policy_id, version, body.source_kind,
             body.problem_min_severity, body.health_classes or [],
             body.monitoring_source_id, body.monitoring_resource_id,
             chash))

        if body.make_effective:
            # Supersede prior effective version, point to this one.
            cur = await conn.execute(
                """
                SELECT policy_version
                  FROM alerting.alert_policy_effective_version
                 WHERE tenant_id = %s AND policy_id = %s
                """, (tenant, body.policy_id))
            prior = await cur.fetchone()
            if prior:
                await conn.execute(
                    """
                    UPDATE alerting.alert_policy_version
                       SET superseded_at = transaction_timestamp()
                     WHERE tenant_id=%s AND policy_id=%s
                       AND policy_version=%s
                    """, (tenant, body.policy_id, prior[0]))
            await conn.execute(
                """
                INSERT INTO alerting.alert_policy_effective_version
                    (tenant_id, policy_id, policy_version, enabled)
                VALUES (%s, %s, %s, TRUE)
                ON CONFLICT (tenant_id, policy_id) DO UPDATE
                SET policy_version = EXCLUDED.policy_version,
                    enabled = TRUE,
                    effective_at = transaction_timestamp()
                """, (tenant, body.policy_id, version))

        await record_audit_event(
            conn, tenant,
            action="alerting.policy_version.created",
            actor_kind="principal",
            actor_id=(getattr(request.state, "jlmirror_context", None)
                      or {}).get("principal_id", "unknown"),
            subject_type="alert_policy", subject_id=body.policy_id,
            detail={"policy_version": version,
                    "source_kind": body.source_kind,
                    "effective": body.make_effective})
        await conn.commit()
    return {"policy_id": body.policy_id, "policy_version": version,
            "content_hash": chash,
            "effective": body.make_effective}


class EffectiveSet(BaseModel):
    policy_version: int
    enabled: bool = True


@router.post("/policies/{policy_id}/effective")
async def set_effective_version(request: Request, policy_id: str,
                                body: EffectiveSet,
                                tenant_id: str | None = None) -> dict:
    """Select the effective version (or disable the policy). A
    superseded version can never be re-selected."""
    tenant = _authoritative_tenant(request, tenant_id)
    async with db_tenant_connection(tenant) as conn:
        cur = await conn.execute(
            """
            SELECT superseded_at FROM alerting.alert_policy_version
             WHERE tenant_id = %s AND policy_id = %s
               AND policy_version = %s
            """, (tenant, policy_id, body.policy_version))
        row = await cur.fetchone()
        if row is None:
            raise HTTPException(status_code=404,
                                detail="policy version not found")
        if row[0] is not None:
            raise HTTPException(
                status_code=409,
                detail="superseded version cannot regain authority")
        await conn.execute(
            """
            UPDATE alerting.alert_policy_version
               SET superseded_at = transaction_timestamp()
             WHERE tenant_id=%s AND policy_id=%s
               AND policy_version <> %s AND superseded_at IS NULL
            """, (tenant, policy_id, body.policy_version))
        await conn.execute(
            """
            INSERT INTO alerting.alert_policy_effective_version
                (tenant_id, policy_id, policy_version, enabled)
            VALUES (%s, %s, %s, %s)
            ON CONFLICT (tenant_id, policy_id) DO UPDATE
            SET policy_version = EXCLUDED.policy_version,
                enabled = EXCLUDED.enabled,
                effective_at = transaction_timestamp()
            """, (tenant, policy_id, body.policy_version,
                  body.enabled))
        await record_audit_event(
            conn, tenant,
            action="alerting.policy_version.effective_set",
            actor_kind="principal",
            actor_id=(getattr(request.state, "jlmirror_context", None)
                      or {}).get("principal_id", "unknown"),
            subject_type="alert_policy", subject_id=policy_id,
            detail={"policy_version": body.policy_version,
                    "enabled": body.enabled})
        await conn.commit()
    return {"policy_id": policy_id,
            "policy_version": body.policy_version,
            "enabled": body.enabled}


# ---------------------------------------------------------------------------
# Alert reads (bounded, tenant-scoped)
# ---------------------------------------------------------------------------


@router.get("/alerts")
async def list_alerts(request: Request,
                      tenant_id: str | None = None,
                      lifecycle_state: str | None = None,
                      source_id: str | None = None,
                      severity: str | None = None,
                      policy_id: str | None = None,
                      resource_id: str | None = None,
                      q: str | None = None,
                      limit: int = 50) -> list[dict]:
    tenant = _authoritative_tenant(request, tenant_id)
    q_pattern = f"%{q}%" if q else None
    async with db_tenant_connection(tenant) as conn:
        cur = await conn.execute(
            """
            SELECT a.alert_id, a.policy_id, a.policy_version, a.source_kind,
                   a.source_subject_id, a.monitoring_source_id,
                   a.monitoring_resource_id, a.lifecycle_state,
                   a.source_occurrence_revision,
                   a.current_source_revision,
                   a.source_evidence_summary, a.opened_at, a.resolved_at,
                   (SELECT s.expires_at
                      FROM alerting.alert_snooze s
                     WHERE s.alert_id     = a.alert_id
                       AND s.tenant_id    = a.tenant_id
                       AND s.cancelled_at IS NULL
                       AND s.expires_at   > now()
                     ORDER BY s.expires_at DESC LIMIT 1) AS snoozed_until
              FROM alerting.alert a
             WHERE a.tenant_id = %s
               AND (%s::text IS NULL OR a.lifecycle_state = %s)
               AND (%s::text IS NULL OR a.monitoring_source_id = %s)
               AND (%s::text IS NULL OR a.source_evidence_summary->>'severity' = %s)
               AND (%s::text IS NULL OR a.policy_id = %s)
               AND (%s::text IS NULL OR a.monitoring_resource_id = %s)
               AND (%s::text IS NULL OR a.source_subject_id ILIKE %s
                    OR a.source_evidence_summary::text ILIKE %s)
             ORDER BY (a.lifecycle_state = 'resolved'),
                      a.opened_at DESC LIMIT %s
            """, (tenant, lifecycle_state, lifecycle_state,
                  source_id, source_id,
                  severity, severity,
                  policy_id, policy_id,
                  resource_id, resource_id,
                  q_pattern, q_pattern, q_pattern, min(limit, 200)))
        cols = [d.name for d in cur.description]
        return [_ser(dict(zip(cols, r))) for r in await cur.fetchall()]


@router.get("/alerts/{alert_id}")
async def get_alert(alert_id: str, request: Request,
                    tenant_id: str | None = None) -> dict:
    tenant = _authoritative_tenant(request, tenant_id)
    async with db_tenant_connection(tenant) as conn:
        cur = await conn.execute(
            """
            SELECT alert_id, policy_id, policy_version, source_kind,
                   source_subject_id, monitoring_source_id,
                   monitoring_resource_id, lifecycle_state,
                   source_occurrence_revision,
                   current_source_revision, source_evidence_summary,
                   opened_at, resolved_at
              FROM alerting.alert
             WHERE alert_id = %s AND tenant_id = %s
            """, (alert_id, tenant))
        row = await cur.fetchone()
        if row is None:
            raise HTTPException(status_code=404,
                                detail="alert not found")
        cols = [d.name for d in cur.description]
        alert = _ser(dict(zip(cols, row)))
        # Flatten selected fields from source_evidence_summary JSONB
        evidence = alert.get("source_evidence_summary") or {}
        alert["description"] = evidence.get("description")
        alert["problem_event_ids"] = evidence.get("problem_event_ids")
        ack_by = evidence.get("acknowledged_by")
        alert["ack_history"] = (
            [{"acknowledged_by": ack_by,
              "acknowledged_at": evidence.get("acknowledged_at"),
              "reason": evidence.get("acknowledge_reason")}]
            if ack_by else []
        )
        cur = await conn.execute(
            """
            SELECT alert_transition_id, from_lifecycle_state,
                   to_lifecycle_state, source_revision, occurred_at
              FROM alerting.alert_transition
             WHERE alert_id = %s AND tenant_id = %s ORDER BY occurred_at
            """, (alert_id, tenant))
        cols = [d.name for d in cur.description]
        transitions = [_ser(dict(zip(cols, r)))
                       for r in await cur.fetchall()]
    return {"alert": alert, "transitions": transitions}


@router.get("/inbox")
async def list_inbox(request: Request,
                     tenant_id: str | None = None,
                     state: str | None = None,
                     limit: int = 100) -> list[dict]:
    """G6 consumer diagnostics — transport receipts (NOT alerts)."""
    tenant = _authoritative_tenant(request, tenant_id)
    async with db_tenant_connection(tenant) as conn:
        cur = await conn.execute(
            """
            SELECT message_id, contract_name, correlation_id,
                   causation_id, state, resync_result_class,
                   source_revision_current, last_error_class,
                   received_at, completed_at
              FROM alerting.inbox_receipt
             WHERE tenant_id = %s
               AND (%s::text IS NULL OR state = %s)
             ORDER BY received_at DESC LIMIT %s
            """, (tenant, state, state, min(limit, 200)))
        cols = [d.name for d in cur.description]
        return [_ser(dict(zip(cols, r))) for r in await cur.fetchall()]


# ---------------------------------------------------------------------------
# G21 Alert Snooze — per-alert notification suppression overlay
# ---------------------------------------------------------------------------

_SNOOZE_ROLE = "jlmirror_g21_snooze_app_invoker"


class SnoozeBody(BaseModel):
    duration_minutes: int
    reason: str | None = Field(None, max_length=1024)


def _snooze_actor(request: Request,
                  x_principal_id: str | None) -> str:
    ctx = getattr(request.state, "jlmirror_context", {}) or {}
    return ctx.get("principal_id") or x_principal_id or "anonymous"


@router.post("/alerts/{alert_id}/snooze", status_code=status.HTTP_200_OK)
async def snooze_alert(
    alert_id: str,
    request: Request,
    body: SnoozeBody,
    tenant_id: str | None = None,
    x_principal_id: Annotated[str | None, Header()] = None,
):
    tenant = _authoritative_tenant(request, tenant_id)
    actor = _snooze_actor(request, x_principal_id)
    async with db_tenant_connection(tenant) as conn:
        try:
            async with conn.transaction():
                await conn.execute(f"SET LOCAL ROLE {_SNOOZE_ROLE}")
                cur = await conn.execute(
                    "SELECT alerting.g21_snooze_alert(%s,%s,%s,%s,%s)",
                    (tenant, alert_id, body.duration_minutes, actor,
                     body.reason))
                row = await cur.fetchone()
        except Exception as exc:
            msg = str(exc)
            if "g21.invalid_duration" in msg:
                raise HTTPException(status_code=422,
                                    detail="duration_minutes must be > 0")
            if "g21.duration_too_long" in msg:
                raise HTTPException(status_code=422,
                                    detail="duration_minutes max is 10080 (7 days)")
            raise
        await conn.commit()
    return row[0] if row else {}


@router.post("/alerts/{alert_id}/unsnooze", status_code=status.HTTP_200_OK)
async def unsnooze_alert(
    alert_id: str,
    request: Request,
    tenant_id: str | None = None,
    x_principal_id: Annotated[str | None, Header()] = None,
):
    tenant = _authoritative_tenant(request, tenant_id)
    actor = _snooze_actor(request, x_principal_id)
    async with db_tenant_connection(tenant) as conn:
        try:
            async with conn.transaction():
                await conn.execute(f"SET LOCAL ROLE {_SNOOZE_ROLE}")
                cur = await conn.execute(
                    "SELECT alerting.g21_unsnooze_alert(%s,%s,%s)",
                    (tenant, alert_id, actor))
                row = await cur.fetchone()
        except Exception as exc:
            if "g21.snooze_not_found" in str(exc):
                raise HTTPException(status_code=404,
                                    detail="no active snooze for this alert")
            raise
        await conn.commit()
    return row[0] if row else {}


# ---------------------------------------------------------------------------
# Alert acknowledgment — human-operator annotation (monitoring:operate)
# ---------------------------------------------------------------------------


class AcknowledgeBody(BaseModel):
    reason: str | None = Field(None, max_length=1024)


@router.post("/alerts/{alert_id}/acknowledge", status_code=status.HTTP_200_OK)
async def acknowledge_alert(
    alert_id: str,
    request: Request,
    body: AcknowledgeBody,
    tenant_id: str | None = None,
    x_principal_id: Annotated[str | None, Header()] = None,
):
    """Record human acknowledgment of an alert.

    The acknowledgment is merged into source_evidence_summary (the only
    mutable per-alert JSONB store) and written to the immutable audit
    trail.  Alert lifecycle_state (active / resolved) is NOT changed.
    Protected by the same actor-resolution pattern as snooze/unsnooze.
    """
    tenant = _authoritative_tenant(request, tenant_id)
    actor = _snooze_actor(request, x_principal_id)
    async with db_tenant_connection(tenant) as conn:
        # Verify the alert exists in this tenant.
        cur = await conn.execute(
            "SELECT 1 FROM alerting.alert WHERE alert_id = %s AND tenant_id = %s",
            (alert_id, tenant))
        if await cur.fetchone() is None:
            raise HTTPException(status_code=404, detail="alert not found")

        # Merge acknowledgment fields into the existing JSONB evidence
        # object.  The || operator on two jsonb objects keeps all original
        # keys and adds / overwrites the three ack keys.  The CHECK
        # constraint (jsonb_typeof = 'object') stays satisfied.
        cur2 = await conn.execute(
            """
            UPDATE alerting.alert
               SET source_evidence_summary = source_evidence_summary ||
                   jsonb_build_object(
                       'acknowledged_by',    %s::text,
                       'acknowledged_at',    transaction_timestamp()::text,
                       'acknowledge_reason', %s::text
                   ),
                   updated_at = transaction_timestamp()
             WHERE alert_id = %s AND tenant_id = %s
             RETURNING alert_id, policy_id, policy_version, source_kind,
                       source_subject_id, monitoring_source_id,
                       monitoring_resource_id, lifecycle_state,
                       source_occurrence_revision, current_source_revision,
                       source_evidence_summary, opened_at, resolved_at
            """,
            (actor, body.reason, alert_id, tenant))
        row = await cur2.fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="alert not found")
        cols = [d.name for d in cur2.description]
        alert = _ser(dict(zip(cols, row)))

        await record_audit_event(
            conn, tenant,
            action="alert.acknowledged",
            actor_kind="principal",
            actor_id=actor,
            subject_type="alert", subject_id=alert_id,
            detail={"lifecycle_state": alert["lifecycle_state"],
                    "reason": body.reason})
        await conn.commit()
    return alert
