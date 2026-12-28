from fastapi import APIRouter, Request, HTTPException
from pydantic import BaseModel, Field, field_validator
from typing import Optional
from datetime import datetime
import uuid
import json

from shared.auth import _require_operate, _require_ctx
from shared.db import db_connection
from shared.audit import record_audit_event

router = APIRouter(prefix="/api/v1", tags=["firewall"])

VALID_BACKENDS = {"iptables", "nftables", "ufw"}
VALID_ACTIONS = {"ACCEPT", "DROP", "REJECT", "LOG"}
VALID_DIRECTIONS = {"INPUT", "OUTPUT", "FORWARD"}
VALID_DEPLOY_STATUSES = {"pending", "running", "success", "failed", "cancelled"}


def _ser(v):
    if isinstance(v, datetime):
        return v.isoformat()
    return v


def _rule_to_dict(r: dict) -> dict:
    return {
        "rule_id": str(r["rule_id"]),
        "ruleset_id": str(r["ruleset_id"]),
        "position": r["position"],
        "action": r["action"],
        "direction": r["direction"],
        "protocol": r["protocol"],
        "src_ip": r["src_ip"],
        "dst_ip": r["dst_ip"],
        "src_port": r["src_port"],
        "dst_port": r["dst_port"],
        "comment": r["comment"],
        "enabled": r["enabled"],
        "created_at": _ser(r["created_at"]),
    }


class RulesetCreate(BaseModel):
    name: str = Field(..., max_length=255)
    description: Optional[str] = Field(None, max_length=4096)
    device_id: Optional[str] = Field(None, max_length=255)
    target_host: str = Field(..., max_length=255)
    target_port: int = 22
    target_user: str = Field("root", max_length=64)
    backend: str = Field("iptables", max_length=64)
    credential_ref: Optional[str] = Field(None, max_length=255)
    enabled: bool = True

    @field_validator("name")
    @classmethod
    def name_not_empty(cls, v):
        if not v.strip():
            raise ValueError("name cannot be empty")
        return v.strip()

    @field_validator("target_host")
    @classmethod
    def host_not_empty(cls, v):
        if not v.strip():
            raise ValueError("target_host cannot be empty")
        return v.strip()

    @field_validator("backend")
    @classmethod
    def valid_backend(cls, v):
        if v not in VALID_BACKENDS:
            raise ValueError(f"backend must be one of {sorted(VALID_BACKENDS)}")
        return v


class RulesetUpdate(BaseModel):
    name: Optional[str] = Field(None, max_length=255)
    description: Optional[str] = Field(None, max_length=4096)
    device_id: Optional[str] = Field(None, max_length=255)
    target_host: Optional[str] = Field(None, max_length=255)
    target_port: Optional[int] = None
    target_user: Optional[str] = Field(None, max_length=64)
    backend: Optional[str] = Field(None, max_length=64)
    credential_ref: Optional[str] = Field(None, max_length=255)
    enabled: Optional[bool] = None

    @field_validator("backend")
    @classmethod
    def valid_backend(cls, v):
        if v is not None and v not in VALID_BACKENDS:
            raise ValueError(f"backend must be one of {sorted(VALID_BACKENDS)}")
        return v


class RuleCreate(BaseModel):
    position: int = 100
    action: str = Field("ACCEPT", max_length=64)
    direction: str = Field("INPUT", max_length=64)
    protocol: Optional[str] = Field(None, max_length=32)
    src_ip: Optional[str] = Field(None, max_length=64)
    dst_ip: Optional[str] = Field(None, max_length=64)
    src_port: Optional[str] = Field(None, max_length=32)
    dst_port: Optional[str] = Field(None, max_length=32)
    comment: Optional[str] = Field(None, max_length=4096)
    enabled: bool = True

    @field_validator("action")
    @classmethod
    def valid_action(cls, v):
        if v not in VALID_ACTIONS:
            raise ValueError(f"action must be one of {sorted(VALID_ACTIONS)}")
        return v

    @field_validator("direction")
    @classmethod
    def valid_direction(cls, v):
        if v not in VALID_DIRECTIONS:
            raise ValueError(f"direction must be one of {sorted(VALID_DIRECTIONS)}")
        return v


class RuleUpdate(BaseModel):
    position: Optional[int] = None
    action: Optional[str] = Field(None, max_length=64)
    direction: Optional[str] = Field(None, max_length=64)
    protocol: Optional[str] = Field(None, max_length=32)
    src_ip: Optional[str] = Field(None, max_length=64)
    dst_ip: Optional[str] = Field(None, max_length=64)
    src_port: Optional[str] = Field(None, max_length=32)
    dst_port: Optional[str] = Field(None, max_length=32)
    comment: Optional[str] = Field(None, max_length=4096)
    enabled: Optional[bool] = None

    @field_validator("action")
    @classmethod
    def valid_action(cls, v):
        if v is not None and v not in VALID_ACTIONS:
            raise ValueError(f"action must be one of {sorted(VALID_ACTIONS)}")
        return v


class DeploymentUpdate(BaseModel):
    status: str = Field(..., max_length=64)
    output: Optional[str] = Field(None, max_length=16384)
    error_message: Optional[str] = Field(None, max_length=4096)
    started_at: Optional[str] = Field(None, max_length=64)
    finished_at: Optional[str] = Field(None, max_length=64)

    @field_validator("status")
    @classmethod
    def valid_status(cls, v):
        if v not in VALID_DEPLOY_STATUSES:
            raise ValueError(f"status must be one of {sorted(VALID_DEPLOY_STATUSES)}")
        return v


# ── Rulesets ─────────────────────────────────────────────────────────────────

@router.get("/firewall/rulesets")
async def list_rulesets(request: Request):
    tid, pid = _require_ctx(request)
    async with db_connection() as conn:
        cur = await conn.execute("""
            SELECT
                rs.ruleset_id, rs.name, rs.description, rs.device_id,
                rs.target_host, rs.target_port, rs.target_user, rs.backend,
                rs.credential_ref, rs.enabled, rs.created_at,
                (SELECT COUNT(*) FROM g1.firewall_rule r WHERE r.ruleset_id = rs.ruleset_id AND r.enabled) AS rule_count,
                d.deployment_id AS last_deploy_id,
                d.status AS last_deploy_status,
                d.created_at AS last_deploy_at,
                d.finished_at AS last_deploy_finished_at
            FROM g1.firewall_ruleset rs
            LEFT JOIN LATERAL (
                SELECT deployment_id, status, created_at, finished_at
                FROM g1.firewall_deployment
                WHERE ruleset_id = rs.ruleset_id
                ORDER BY created_at DESC LIMIT 1
            ) d ON TRUE
            WHERE rs.tenant_id = %s
            ORDER BY rs.name
        """, (tid,))
        cols = [d.name for d in cur.description]
        rows = [dict(zip(cols, r)) for r in await cur.fetchall()]
        return [
            {
                "ruleset_id": str(r["ruleset_id"]),
                "name": r["name"],
                "description": r["description"],
                "device_id": r["device_id"],
                "target_host": r["target_host"],
                "target_port": r["target_port"],
                "target_user": r["target_user"],
                "backend": r["backend"],
                "credential_ref": r["credential_ref"],
                "enabled": r["enabled"],
                "created_at": _ser(r["created_at"]),
                "rule_count": r["rule_count"],
                "last_deployment": {
                    "deployment_id": str(r["last_deploy_id"]),
                    "status": r["last_deploy_status"],
                    "created_at": _ser(r["last_deploy_at"]),
                    "finished_at": _ser(r["last_deploy_finished_at"]),
                } if r["last_deploy_id"] else None,
            }
            for r in rows
        ]


@router.post("/firewall/rulesets", status_code=201)
async def create_ruleset(request: Request, body: RulesetCreate):
    tid, pid = await _require_operate(request)
    actor = pid or "system"
    async with db_connection() as conn:
        cur = await conn.execute("""
            INSERT INTO g1.firewall_ruleset
                (tenant_id, name, description, device_id, target_host, target_port,
                 target_user, backend, credential_ref, enabled, created_by)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            RETURNING ruleset_id, name, description, target_host, target_port,
                      target_user, backend, enabled, created_at
        """, (tid, body.name, body.description, body.device_id,
              body.target_host, body.target_port, body.target_user,
              body.backend, body.credential_ref, body.enabled, actor))
        cols = [d.name for d in cur.description]
        row = dict(zip(cols, await cur.fetchone()))
        await record_audit_event(
            conn, tid,
            action="firewall_ruleset.create",
            actor_kind="principal",
            actor_id=actor,
            subject_type="firewall_ruleset",
            subject_id=str(row["ruleset_id"]),
        )
        row["ruleset_id"] = str(row["ruleset_id"])
        row["created_at"] = _ser(row["created_at"])
        return row


@router.get("/firewall/rulesets/{ruleset_id}")
async def get_ruleset(request: Request, ruleset_id: str):
    tid, pid = _require_ctx(request)
    async with db_connection() as conn:
        cur = await conn.execute(
            "SELECT * FROM g1.firewall_ruleset WHERE ruleset_id=%s AND tenant_id=%s",
            (uuid.UUID(ruleset_id), tid)
        )
        cols_rs = [d.name for d in cur.description]
        raw = await cur.fetchone()
        if not raw:
            raise HTTPException(404, "ruleset not found")
        rs = dict(zip(cols_rs, raw))
        cur = await conn.execute(
            "SELECT * FROM g1.firewall_rule WHERE ruleset_id=%s ORDER BY position, created_at",
            (uuid.UUID(ruleset_id),)
        )
        cols_r = [d.name for d in cur.description]
        rules = [dict(zip(cols_r, r)) for r in await cur.fetchall()]
        rs["ruleset_id"] = str(rs["ruleset_id"])
        rs["created_at"] = _ser(rs["created_at"])
        rs["rules"] = [_rule_to_dict(r) for r in rules]
        return rs


@router.put("/firewall/rulesets/{ruleset_id}")
async def update_ruleset(request: Request, ruleset_id: str, body: RulesetUpdate):
    tid, pid = await _require_operate(request)
    actor = pid or "system"
    async with db_connection() as conn:
        cur = await conn.execute(
            "SELECT ruleset_id FROM g1.firewall_ruleset WHERE ruleset_id=%s AND tenant_id=%s",
            (uuid.UUID(ruleset_id), tid)
        )
        if not await cur.fetchone():
            raise HTTPException(404, "ruleset not found")
        updates = {k: v for k, v in body.model_dump(exclude_none=True).items()}
        if not updates:
            raise HTTPException(400, "no fields to update")
        set_clauses = []
        vals = []
        for k, v in updates.items():
            set_clauses.append(f"{k} = %s")
            vals.append(v)
        vals.extend([uuid.UUID(ruleset_id), tid])
        await conn.execute(
            f"UPDATE g1.firewall_ruleset SET {', '.join(set_clauses)} WHERE ruleset_id=%s AND tenant_id=%s",
            tuple(vals)
        )
        await record_audit_event(
            conn, tid,
            action="firewall_ruleset.update",
            actor_kind="principal",
            actor_id=actor,
            subject_type="firewall_ruleset",
            subject_id=ruleset_id,
            detail=updates,
        )
        return {"ok": True}


@router.delete("/firewall/rulesets/{ruleset_id}", status_code=204, response_model=None)
async def delete_ruleset(request: Request, ruleset_id: str):
    tid, pid = await _require_operate(request)
    actor = pid or "system"
    async with db_connection() as conn:
        cur = await conn.execute(
            "DELETE FROM g1.firewall_ruleset WHERE ruleset_id=%s AND tenant_id=%s",
            (uuid.UUID(ruleset_id), tid)
        )
        if cur.rowcount == 0:
            raise HTTPException(404, "ruleset not found")
        await record_audit_event(
            conn, tid,
            action="firewall_ruleset.delete",
            actor_kind="principal",
            actor_id=actor,
            subject_type="firewall_ruleset",
            subject_id=ruleset_id,
        )


# ── Rules ─────────────────────────────────────────────────────────────────────

@router.get("/firewall/rulesets/{ruleset_id}/rules")
async def list_rules(request: Request, ruleset_id: str):
    tid, pid = _require_ctx(request)
    async with db_connection() as conn:
        cur = await conn.execute(
            "SELECT ruleset_id FROM g1.firewall_ruleset WHERE ruleset_id=%s AND tenant_id=%s",
            (uuid.UUID(ruleset_id), tid)
        )
        if not await cur.fetchone():
            raise HTTPException(404, "ruleset not found")
        cur = await conn.execute(
            "SELECT * FROM g1.firewall_rule WHERE ruleset_id=%s ORDER BY position, created_at",
            (uuid.UUID(ruleset_id),)
        )
        cols = [d.name for d in cur.description]
        rules = [dict(zip(cols, r)) for r in await cur.fetchall()]
        return [_rule_to_dict(r) for r in rules]


@router.post("/firewall/rulesets/{ruleset_id}/rules", status_code=201)
async def add_rule(request: Request, ruleset_id: str, body: RuleCreate):
    tid, pid = await _require_operate(request)
    actor = pid or "system"
    async with db_connection() as conn:
        cur = await conn.execute(
            "SELECT ruleset_id FROM g1.firewall_ruleset WHERE ruleset_id=%s AND tenant_id=%s",
            (uuid.UUID(ruleset_id), tid)
        )
        if not await cur.fetchone():
            raise HTTPException(404, "ruleset not found")
        cur = await conn.execute("""
            INSERT INTO g1.firewall_rule
                (ruleset_id, tenant_id, position, action, direction, protocol,
                 src_ip, dst_ip, src_port, dst_port, comment, enabled)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            RETURNING *
        """, (uuid.UUID(ruleset_id), tid, body.position, body.action, body.direction,
              body.protocol, body.src_ip, body.dst_ip, body.src_port, body.dst_port,
              body.comment, body.enabled))
        cols = [d.name for d in cur.description]
        row = dict(zip(cols, await cur.fetchone()))
        await record_audit_event(
            conn, tid,
            action="firewall_rule.create",
            actor_kind="principal",
            actor_id=actor,
            subject_type="firewall_rule",
            subject_id=str(row["rule_id"]),
            detail={"ruleset_id": ruleset_id},
        )
        return _rule_to_dict(row)


@router.put("/firewall/rules/{rule_id}")
async def update_rule(request: Request, rule_id: str, body: RuleUpdate):
    tid, pid = await _require_operate(request)
    actor = pid or "system"
    async with db_connection() as conn:
        cur = await conn.execute(
            "SELECT rule_id FROM g1.firewall_rule WHERE rule_id=%s AND tenant_id=%s",
            (uuid.UUID(rule_id), tid)
        )
        if not await cur.fetchone():
            raise HTTPException(404, "rule not found")
        updates = {k: v for k, v in body.model_dump(exclude_none=True).items()}
        if not updates:
            raise HTTPException(400, "no fields to update")
        set_clauses = []
        vals = []
        for k, v in updates.items():
            set_clauses.append(f"{k} = %s")
            vals.append(v)
        vals.extend([uuid.UUID(rule_id), tid])
        await conn.execute(
            f"UPDATE g1.firewall_rule SET {', '.join(set_clauses)} WHERE rule_id=%s AND tenant_id=%s",
            tuple(vals)
        )
        await record_audit_event(
            conn, tid,
            action="firewall_rule.update",
            actor_kind="principal",
            actor_id=actor,
            subject_type="firewall_rule",
            subject_id=rule_id,
            detail=updates,
        )
        return {"ok": True}


@router.delete("/firewall/rules/{rule_id}", status_code=204, response_model=None)
async def delete_rule(request: Request, rule_id: str):
    tid, pid = await _require_operate(request)
    actor = pid or "system"
    async with db_connection() as conn:
        cur = await conn.execute(
            "DELETE FROM g1.firewall_rule WHERE rule_id=%s AND tenant_id=%s",
            (uuid.UUID(rule_id), tid)
        )
        if cur.rowcount == 0:
            raise HTTPException(404, "rule not found")
        await record_audit_event(
            conn, tid,
            action="firewall_rule.delete",
            actor_kind="principal",
            actor_id=actor,
            subject_type="firewall_rule",
            subject_id=rule_id,
        )


# ── Deploy ────────────────────────────────────────────────────────────────────

@router.post("/firewall/rulesets/{ruleset_id}/deploy", status_code=201)
async def trigger_deploy(request: Request, ruleset_id: str, comment: Optional[str] = None):
    tid, pid = await _require_operate(request)
    actor = pid or "system"
    async with db_connection() as conn:
        cur = await conn.execute(
            "SELECT ruleset_id FROM g1.firewall_ruleset WHERE ruleset_id=%s AND tenant_id=%s",
            (uuid.UUID(ruleset_id), tid)
        )
        if not await cur.fetchone():
            raise HTTPException(404, "ruleset not found")
        cur = await conn.execute(
            "SELECT * FROM g1.firewall_rule WHERE ruleset_id=%s ORDER BY position, created_at",
            (uuid.UUID(ruleset_id),)
        )
        cols = [d.name for d in cur.description]
        rules_rows = [dict(zip(cols, r)) for r in await cur.fetchall()]
        snapshot = [_rule_to_dict(r) for r in rules_rows]
        cur = await conn.execute("""
            INSERT INTO g1.firewall_rule_version (ruleset_id, tenant_id, rules_snapshot, comment, created_by)
            VALUES (%s,%s,%s::jsonb,%s,%s)
            RETURNING version_id, created_at
        """, (uuid.UUID(ruleset_id), tid, json.dumps(snapshot), comment, actor))
        ver_cols = [d.name for d in cur.description]
        ver = dict(zip(ver_cols, await cur.fetchone()))
        cur = await conn.execute("""
            INSERT INTO g1.firewall_deployment (ruleset_id, tenant_id, version_id, status, triggered_by)
            VALUES (%s,%s,%s,'pending',%s)
            RETURNING deployment_id, status, created_at
        """, (uuid.UUID(ruleset_id), tid, ver["version_id"], actor))
        dep_cols = [d.name for d in cur.description]
        deploy = dict(zip(dep_cols, await cur.fetchone()))
        await record_audit_event(
            conn, tid,
            action="firewall_deployment.trigger",
            actor_kind="principal",
            actor_id=actor,
            subject_type="firewall_deployment",
            subject_id=str(deploy["deployment_id"]),
            detail={"ruleset_id": ruleset_id, "version_id": str(ver["version_id"])},
        )
        return {
            "deployment_id": str(deploy["deployment_id"]),
            "version_id": str(ver["version_id"]),
            "status": deploy["status"],
            "created_at": _ser(deploy["created_at"]),
        }


@router.get("/firewall/rulesets/{ruleset_id}/deployments")
async def list_deployments(request: Request, ruleset_id: str, limit: int = 50):
    tid, pid = _require_ctx(request)
    async with db_connection() as conn:
        cur = await conn.execute(
            "SELECT ruleset_id FROM g1.firewall_ruleset WHERE ruleset_id=%s AND tenant_id=%s",
            (uuid.UUID(ruleset_id), tid)
        )
        if not await cur.fetchone():
            raise HTTPException(404, "ruleset not found")
        cur = await conn.execute("""
            SELECT deployment_id, ruleset_id, version_id, status, triggered_by,
                   output, error_message, started_at, finished_at, created_at
            FROM g1.firewall_deployment
            WHERE ruleset_id=%s AND tenant_id=%s
            ORDER BY created_at DESC LIMIT %s
        """, (uuid.UUID(ruleset_id), tid, limit))
        cols = [d.name for d in cur.description]
        rows = [dict(zip(cols, r)) for r in await cur.fetchall()]
        return [
            {
                "deployment_id": str(r["deployment_id"]),
                "ruleset_id": str(r["ruleset_id"]),
                "version_id": str(r["version_id"]) if r["version_id"] else None,
                "status": r["status"],
                "triggered_by": r["triggered_by"],
                "output": r["output"],
                "error_message": r["error_message"],
                "started_at": _ser(r["started_at"]),
                "finished_at": _ser(r["finished_at"]),
                "created_at": _ser(r["created_at"]),
                "duration_s": int((r["finished_at"] - r["started_at"]).total_seconds()) if r["started_at"] and r["finished_at"] else None,
            }
            for r in rows
        ]


@router.put("/firewall/deployments/{deployment_id}")
async def update_deployment(request: Request, deployment_id: str, body: DeploymentUpdate):
    tid, pid = await _require_operate(request)
    async with db_connection() as conn:
        cur = await conn.execute(
            "SELECT deployment_id FROM g1.firewall_deployment WHERE deployment_id=%s AND tenant_id=%s",
            (uuid.UUID(deployment_id), tid)
        )
        if not await cur.fetchone():
            raise HTTPException(404, "deployment not found")
        updates = {k: v for k, v in body.model_dump(exclude_none=True).items()}
        set_clauses = []
        vals = []
        for k, v in updates.items():
            set_clauses.append(f"{k} = %s")
            vals.append(v)
        vals.extend([uuid.UUID(deployment_id), tid])
        await conn.execute(
            f"UPDATE g1.firewall_deployment SET {', '.join(set_clauses)} WHERE deployment_id=%s AND tenant_id=%s",
            tuple(vals)
        )
        return {"ok": True}


@router.get("/firewall/rulesets/{ruleset_id}/versions")
async def list_versions(request: Request, ruleset_id: str, limit: int = 20):
    tid, pid = _require_ctx(request)
    async with db_connection() as conn:
        cur = await conn.execute(
            "SELECT ruleset_id FROM g1.firewall_ruleset WHERE ruleset_id=%s AND tenant_id=%s",
            (uuid.UUID(ruleset_id), tid)
        )
        if not await cur.fetchone():
            raise HTTPException(404, "ruleset not found")
        cur = await conn.execute("""
            SELECT version_id, ruleset_id,
                   jsonb_array_length(rules_snapshot) AS rule_count,
                   comment, created_at, created_by
            FROM g1.firewall_rule_version
            WHERE ruleset_id=%s AND tenant_id=%s
            ORDER BY created_at DESC LIMIT %s
        """, (uuid.UUID(ruleset_id), tid, limit))
        cols = [d.name for d in cur.description]
        rows = [dict(zip(cols, r)) for r in await cur.fetchall()]
        return [
            {
                "version_id": str(r["version_id"]),
                "rule_count": r["rule_count"],
                "comment": r["comment"],
                "created_at": _ser(r["created_at"]),
                "created_by": r["created_by"],
            }
            for r in rows
        ]
