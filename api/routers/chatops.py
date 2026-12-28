import hmac
import json
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request, Header
from pydantic import BaseModel, Field

from shared.auth import _require_operate, _require_ctx
from shared.db import db_connection
from shared.audit import record_audit_event
from shared.ssrf import validate_outbound_url_async

router = APIRouter(prefix="/api/v1/chatops", tags=["chatops"])

PLATFORMS = ["slack", "teams"]
ENTITY_TYPES = ["alert", "incident", "monitor", "device", "vulnerability", "deployment"]
EVENT_TYPES = ["created", "resolved", "acknowledged", "escalated", "updated", "closed"]


# ── Models ────────────────────────────────────────────────────────────────────

class WorkspaceCreate(BaseModel):
    name: str = Field(..., max_length=255)
    platform: str = Field(..., max_length=64)
    webhook_url: Optional[str] = Field(None, max_length=2048)
    bot_token_ref: Optional[str] = Field(None, max_length=255)
    inbound_secret: Optional[str] = Field(None, max_length=512)


class BindingCreate(BaseModel):
    channel_id: str = Field(..., max_length=255)
    channel_name: Optional[str] = Field(None, max_length=255)
    entity_type: str = Field(..., max_length=64)
    event_types: list[str] = []


class SendMessage(BaseModel):
    workspace_id: str = Field(..., max_length=255)
    channel_id: str = Field(..., max_length=255)
    text: str = Field(..., max_length=65536)
    entity_type: Optional[str] = Field(None, max_length=64)
    entity_id: Optional[str] = Field(None, max_length=255)
    event_type: Optional[str] = Field(None, max_length=64)


class InboundPayload(BaseModel):
    platform: str = Field(..., max_length=64)
    workspace_external_id: Optional[str] = Field(None, max_length=255)
    channel_id: Optional[str] = Field(None, max_length=255)
    sender_id: Optional[str] = Field(None, max_length=255)
    sender_name: Optional[str] = Field(None, max_length=255)
    command: str = Field(..., max_length=255)
    args: Optional[str] = Field(None, max_length=65536)
    secret: Optional[str] = Field(None, max_length=512)


# ── Workspaces ────────────────────────────────────────────────────────────────

@router.get("/workspaces")
async def list_workspaces(request: Request):
    tid, pid = _require_ctx(request)
    async with db_connection() as conn:
        cur = await conn.execute(
            """
            SELECT w.*,
                   COUNT(b.id)::int AS binding_count
            FROM g1.chatops_workspace w
            LEFT JOIN g1.chatops_channel_binding b ON b.workspace_id = w.id
            WHERE w.tenant_id = %s
            GROUP BY w.id
            ORDER BY w.name
            """,
            (tid,),
        )
        cols = [d.name for d in cur.description]
        return [dict(zip(cols, r)) for r in await cur.fetchall()]


@router.post("/workspaces", status_code=201)
async def create_workspace(request: Request, body: WorkspaceCreate):
    tid, pid = await _require_operate(request)
    actor = pid
    if body.platform not in PLATFORMS:
        raise HTTPException(400, f"platform inválida: {body.platform}")
    if body.webhook_url:
        err = await validate_outbound_url_async(body.webhook_url)
        if err:
            raise HTTPException(422, f"webhook_url bloqueada (SSRF guard): {err}")
    async with db_connection() as conn:
        cur = await conn.execute(
            """
            INSERT INTO g1.chatops_workspace
                (tenant_id, name, platform, webhook_url, bot_token_ref, inbound_secret, created_by)
            VALUES (%s,%s,%s,%s,%s,%s,%s)
            RETURNING *
            """,
            (tid, body.name, body.platform,
             body.webhook_url, body.bot_token_ref, body.inbound_secret, actor),
        )
        cols = [d.name for d in cur.description]
        row = dict(zip(cols, await cur.fetchone()))
        await record_audit_event(
            conn, tid,
            action="chatops_workspace.create",
            actor_kind="principal",
            actor_id=actor,
            subject_type="chatops_workspace",
            subject_id=str(row["id"]),
            detail={"name": body.name, "platform": body.platform},
        )
    return row


@router.get("/workspaces/{workspace_id}")
async def get_workspace(request: Request, workspace_id: UUID):
    tid, pid = _require_ctx(request)
    async with db_connection() as conn:
        cur = await conn.execute(
            "SELECT * FROM g1.chatops_workspace WHERE id=%s AND tenant_id=%s",
            (workspace_id, tid),
        )
        cols = [d.name for d in cur.description]
        raw = await cur.fetchone()
    if not raw:
        raise HTTPException(404, "workspace não encontrado")
    return dict(zip(cols, raw))


@router.put("/workspaces/{workspace_id}")
async def update_workspace(request: Request, workspace_id: UUID, body: WorkspaceCreate):
    tid, pid = await _require_operate(request)
    if body.platform not in PLATFORMS:
        raise HTTPException(400, f"platform inválida: {body.platform}")
    if body.webhook_url:
        err = await validate_outbound_url_async(body.webhook_url)
        if err:
            raise HTTPException(422, f"webhook_url bloqueada (SSRF guard): {err}")
    async with db_connection() as conn:
        cur = await conn.execute(
            """
            UPDATE g1.chatops_workspace SET
                name=%s, platform=%s, webhook_url=%s,
                bot_token_ref=COALESCE(%s, bot_token_ref),
                inbound_secret=COALESCE(%s, inbound_secret),
                updated_at=NOW()
            WHERE id=%s AND tenant_id=%s
            RETURNING *
            """,
            (body.name, body.platform,
             body.webhook_url, body.bot_token_ref, body.inbound_secret,
             workspace_id, tid),
        )
        cols = [d.name for d in cur.description]
        raw = await cur.fetchone()
        if not raw:
            raise HTTPException(404, "workspace não encontrado")
        await record_audit_event(
            conn, tid,
            action="chatops.workspace.updated",
            actor_kind="principal",
            actor_id=pid,
            subject_type="chatops_workspace",
            subject_id=str(workspace_id),
        )
    return dict(zip(cols, raw))


@router.delete("/workspaces/{workspace_id}", status_code=204, response_model=None)
async def delete_workspace(request: Request, workspace_id: UUID):
    tid, pid = await _require_operate(request)
    actor = pid
    async with db_connection() as conn:
        cur = await conn.execute(
            "DELETE FROM g1.chatops_workspace WHERE id=%s AND tenant_id=%s",
            (workspace_id, tid),
        )
        if cur.rowcount == 0:
            raise HTTPException(404, "workspace não encontrado")
        await record_audit_event(
            conn, tid,
            action="chatops.workspace.deleted",
            actor_kind="principal",
            actor_id=actor,
            subject_type="chatops_workspace",
            subject_id=str(workspace_id),
        )


@router.post("/workspaces/{workspace_id}/ping")
async def ping_workspace(request: Request, workspace_id: UUID):
    """Testa o webhook_url enviando uma mensagem de teste."""
    tid, pid = await _require_operate(request)
    actor = pid
    async with db_connection() as conn:
        cur = await conn.execute(
            "SELECT * FROM g1.chatops_workspace WHERE id=%s AND tenant_id=%s",
            (workspace_id, tid),
        )
        cols = [d.name for d in cur.description]
        raw = await cur.fetchone()
        if not raw:
            raise HTTPException(404, "workspace não encontrado")
        ws = dict(zip(cols, raw))
        if not ws["webhook_url"]:
            raise HTTPException(400, "webhook_url não configurada")

        import httpx
        ping_ok = False
        ping_error: Optional[str] = None
        try:
            payload: dict = {}
            if ws["platform"] == "slack":
                payload = {"text": "🏓 Argos ping — integração ativa!"}
            else:
                payload = {"type": "message", "text": {"type": "plain_text", "content": "🏓 Argos ping — integração ativa!"}}
            async with httpx.AsyncClient(timeout=10) as client:
                resp = await client.post(ws["webhook_url"], json=payload)
                if resp.status_code < 300:
                    ping_ok = True
                else:
                    ping_error = f"HTTP {resp.status_code}: {resp.text[:200]}"
        except Exception as exc:
            ping_error = str(exc)[:300]

        new_status = "active" if ping_ok else "error"
        await conn.execute(
            """
            UPDATE g1.chatops_workspace
            SET status=%s, error_message=%s, last_ping_at=NOW(), updated_at=NOW()
            WHERE id=%s AND tenant_id=%s
            """,
            (new_status, ping_error, workspace_id, tid),
        )
        await record_audit_event(
            conn, tid,
            action="chatops_workspace.ping",
            actor_kind="principal",
            actor_id=actor,
            subject_type="chatops_workspace",
            subject_id=str(workspace_id),
            detail={"ok": ping_ok, "error": ping_error},
        )

    return {"ok": ping_ok, "error": ping_error}


# ── Channel bindings ──────────────────────────────────────────────────────────

@router.get("/workspaces/{workspace_id}/bindings")
async def list_bindings(request: Request, workspace_id: UUID):
    tid, pid = _require_ctx(request)
    async with db_connection() as conn:
        cur = await conn.execute(
            """
            SELECT * FROM g1.chatops_channel_binding
            WHERE workspace_id=%s AND tenant_id=%s
            ORDER BY entity_type, channel_name
            """,
            (workspace_id, tid),
        )
        cols = [d.name for d in cur.description]
        return [dict(zip(cols, r)) for r in await cur.fetchall()]


@router.post("/workspaces/{workspace_id}/bindings", status_code=201)
async def create_binding(request: Request, workspace_id: UUID, body: BindingCreate):
    tid, pid = await _require_operate(request)
    if body.entity_type not in ENTITY_TYPES:
        raise HTTPException(400, f"entity_type inválido: {body.entity_type}")
    async with db_connection() as conn:
        cur = await conn.execute(
            "SELECT id FROM g1.chatops_workspace WHERE id=%s AND tenant_id=%s",
            (workspace_id, tid),
        )
        if not await cur.fetchone():
            raise HTTPException(404, "workspace não encontrado")
        try:
            cur = await conn.execute(
                """
                INSERT INTO g1.chatops_channel_binding
                    (tenant_id, workspace_id, channel_id, channel_name, entity_type, event_types)
                VALUES (%s,%s,%s,%s,%s,%s)
                RETURNING *
                """,
                (tid, workspace_id, body.channel_id, body.channel_name,
                 body.entity_type, body.event_types),
            )
        except Exception:
            raise HTTPException(409, "binding já existe para este canal e entity_type")
        cols = [d.name for d in cur.description]
        row = dict(zip(cols, await cur.fetchone()))
        await record_audit_event(
            conn, tid,
            action="chatops.binding.created",
            actor_kind="principal",
            actor_id=pid,
            subject_type="chatops_binding",
            subject_id=str(row["id"]),
        )
    return row


@router.delete("/workspaces/{workspace_id}/bindings/{binding_id}", status_code=204, response_model=None)
async def delete_binding(request: Request, workspace_id: UUID, binding_id: UUID):
    tid, pid = await _require_operate(request)
    async with db_connection() as conn:
        cur = await conn.execute(
            "DELETE FROM g1.chatops_channel_binding WHERE id=%s AND workspace_id=%s AND tenant_id=%s",
            (binding_id, workspace_id, tid),
        )
        if cur.rowcount == 0:
            raise HTTPException(404, "binding não encontrado")
        await record_audit_event(
            conn, tid,
            action="chatops.binding.deleted",
            actor_kind="principal",
            actor_id=pid,
            subject_type="chatops_binding",
            subject_id=str(binding_id),
        )


# ── Outbound messages ─────────────────────────────────────────────────────────

@router.post("/send", status_code=201)
async def send_message(request: Request, body: SendMessage):
    """Registra e (futuramente) envia mensagem para canal via worker."""
    tid, pid = await _require_operate(request)
    actor = pid
    async with db_connection() as conn:
        cur = await conn.execute(
            "SELECT * FROM g1.chatops_workspace WHERE id=%s AND tenant_id=%s AND status='active'",
            (body.workspace_id, tid),
        )
        cols_ws = [d.name for d in cur.description]
        raw_ws = await cur.fetchone()
        if not raw_ws:
            raise HTTPException(404, "workspace ativo não encontrado")
        ws = dict(zip(cols_ws, raw_ws))
        payload = {"text": body.text}
        cur = await conn.execute(
            """
            INSERT INTO g1.chatops_outbound_message
                (tenant_id, workspace_id, channel_id, entity_type, entity_id,
                 event_type, payload, status)
            VALUES (%s,%s,%s,%s,%s,%s,%s::jsonb,'pending')
            RETURNING *
            """,
            (tid, ws["id"], body.channel_id, body.entity_type,
             body.entity_id, body.event_type, json.dumps(payload)),
        )
        cols = [d.name for d in cur.description]
        row = dict(zip(cols, await cur.fetchone()))
        await record_audit_event(
            conn, tid,
            action="chatops.message.sent",
            actor_kind="principal",
            actor_id=actor,
            subject_type="chatops_message",
            subject_id=str(row["id"]),
        )
    return row


@router.get("/messages")
async def list_messages(
    request: Request,
    status: Optional[str] = None,
    limit: int = 100,
):
    tid, pid = _require_ctx(request)
    where = ["m.tenant_id=%s"]
    vals: list = [tid]
    if status:
        where.append("m.status=%s")
        vals.append(status)
    vals.append(limit)
    async with db_connection() as conn:
        cur = await conn.execute(
            f"""
            SELECT m.*, w.name AS workspace_name, w.platform
            FROM g1.chatops_outbound_message m
            LEFT JOIN g1.chatops_workspace w ON w.id = m.workspace_id
            WHERE {' AND '.join(where)}
            ORDER BY m.created_at DESC
            LIMIT %s
            """,
            tuple(vals),
        )
        cols = [d.name for d in cur.description]
        return [dict(zip(cols, r)) for r in await cur.fetchall()]


# ── Inbound webhook ───────────────────────────────────────────────────────────

@router.post("/inbound/{tenant_id_path}")
async def inbound_webhook(
    tenant_id_path: UUID,
    body: InboundPayload,
    x_argos_secret: Optional[str] = Header(None),
):
    """Recebe comandos de Slack/Teams. Validação por secret token no header ou no body."""
    secret = x_argos_secret or body.secret
    async with db_connection() as conn:
        cur = await conn.execute(
            """
            SELECT * FROM g1.chatops_workspace
            WHERE tenant_id=%s AND platform=%s AND status='active'
            LIMIT 1
            """,
            (tenant_id_path, body.platform),
        )
        cols = [d.name for d in cur.description]
        raw = await cur.fetchone()
        if not raw:
            return {"ok": False, "error": "workspace não encontrado ou inativo"}
        ws = dict(zip(cols, raw))
        if ws["inbound_secret"] and not hmac.compare_digest(
            ws["inbound_secret"] or "", secret or ""
        ):
            return {"ok": False, "error": "unauthorized"}

        response_text = _handle_command(body.command, body.args)
        status = "ok"

        await conn.execute(
            """
            INSERT INTO g1.chatops_command_log
                (tenant_id, workspace_id, platform, channel_id, sender_id,
                 sender_name, command, args, response, status)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
            """,
            (tenant_id_path, ws["id"], body.platform, body.channel_id,
             body.sender_id, body.sender_name, body.command, body.args,
             response_text, status),
        )
    return {"ok": True, "response": response_text}


def _handle_command(command: str, args: Optional[str]) -> str:
    cmd = command.strip().lower().lstrip("/")
    if cmd == "help":
        return (
            "Comandos disponíveis:\n"
            "• /argos help — esta ajuda\n"
            "• /argos status — status geral\n"
            "• /argos alerts — resumo de alertas ativos\n"
            "• /argos ping — verifica conectividade"
        )
    if cmd in ("status", "argos status"):
        return "✅ Argos online e operacional"
    if cmd in ("ping", "argos ping"):
        return "🏓 Pong!"
    if cmd in ("alerts", "argos alerts"):
        return "🔔 Consulte o painel de alertas em: /alertas"
    return f"Comando '{command}' não reconhecido. Use /argos help para ver os comandos disponíveis."


@router.get("/commands")
async def list_commands(request: Request, limit: int = 100):
    tid, pid = _require_ctx(request)
    async with db_connection() as conn:
        cur = await conn.execute(
            """
            SELECT c.*, w.name AS workspace_name
            FROM g1.chatops_command_log c
            LEFT JOIN g1.chatops_workspace w ON w.id = c.workspace_id
            WHERE c.tenant_id = %s
            ORDER BY c.received_at DESC
            LIMIT %s
            """,
            (tid, limit),
        )
        cols = [d.name for d in cur.description]
        return [dict(zip(cols, r)) for r in await cur.fetchall()]


# ── Stats ─────────────────────────────────────────────────────────────────────

@router.get("/stats")
async def get_stats(request: Request):
    tid, pid = _require_ctx(request)
    async with db_connection() as conn:
        cur = await conn.execute(
            """
            SELECT
                (SELECT COUNT(*) FROM g1.chatops_workspace WHERE tenant_id=%s) AS total_workspaces,
                (SELECT COUNT(*) FROM g1.chatops_workspace WHERE tenant_id=%s AND status='active') AS active_workspaces,
                (SELECT COUNT(*) FROM g1.chatops_channel_binding WHERE tenant_id=%s) AS total_bindings,
                (SELECT COUNT(*) FROM g1.chatops_outbound_message WHERE tenant_id=%s AND status='sent') AS messages_sent,
                (SELECT COUNT(*) FROM g1.chatops_outbound_message WHERE tenant_id=%s AND status='failed') AS messages_failed,
                (SELECT COUNT(*) FROM g1.chatops_command_log WHERE tenant_id=%s) AS commands_received
            """,
            (tid, tid, tid, tid, tid, tid),
        )
        cols = [d.name for d in cur.description]
        return dict(zip(cols, await cur.fetchone()))
