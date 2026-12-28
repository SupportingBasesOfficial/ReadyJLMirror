"""Portal Invites — admin cria magic links para acesso externo do cliente final.

Fluxo:
  POST /api/v1/portal-invites          → gera invite + retorna link de acesso
  GET  /api/v1/portal-invites          → lista invites do tenant (paginado)
  DELETE /api/v1/portal-invites/{id}   → revoga invite + sessões abertas
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, EmailStr, Field

from shared.audit import record_audit_event
from shared.db import db_connection

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/portal-invites", tags=["portal-invites"])

_INVITE_TTL_HOURS = int(os.getenv("PORTAL_INVITE_TTL_HOURS", "48"))
_SESSION_TTL_DAYS = int(os.getenv("PORTAL_SESSION_TTL_DAYS", "30"))


def _require_ctx(request: Request) -> dict:
    ctx = getattr(request.state, "jlmirror_context", None) or {}
    if not ctx.get("tenant_id") or not ctx.get("principal_id"):
        raise HTTPException(status_code=403, detail="autenticação de tenant obrigatória")
    return ctx


def _portal_base_url() -> str:
    return os.getenv("PORTAL_BASE_URL", "https://app.jlinformatica.com.br")


class CreateInviteRequest(BaseModel):
    email: EmailStr
    ttl_hours: Optional[int] = Field(None, ge=1, le=168, description="validade em horas (padrão: 48)")


class InviteResponse(BaseModel):
    invite_id: str
    email: str
    invite_url: str
    expires_at: str
    redeemed_at: Optional[str]
    revoked_at: Optional[str]
    created_at: str


@router.post("", status_code=201)
async def create_invite(body: CreateInviteRequest, request: Request) -> dict:
    """Gera um magic link de acesso ao portal do cliente.

    O link retornado deve ser enviado ao cliente por email ou outro canal seguro.
    Cada invite é de uso único — ao ser resgatado, o token expira imediatamente.
    """
    ctx = _require_ctx(request)
    tenant_id = ctx["tenant_id"]
    principal_id = ctx["principal_id"]

    if not _EMAIL_RE.match(body.email):
        raise HTTPException(status_code=422, detail="email inválido")

    ttl_hours = body.ttl_hours or _INVITE_TTL_HOURS
    expires_at = datetime.now(timezone.utc) + timedelta(hours=ttl_hours)

    # Token bruto: 32 bytes hex, prefixo jlmp_ (JLMirror Portal)
    raw_token = "jlmp_" + secrets.token_hex(32)
    token_digest = hashlib.sha256(raw_token.encode()).hexdigest()

    try:
        async with db_connection() as conn:
            cur = await conn.execute(
                """
                INSERT INTO g1.portal_invite
                    (tenant_id, created_by, email, token_digest, expires_at)
                VALUES (%s, %s, %s, %s, %s)
                RETURNING invite_id, created_at
                """,
                (tenant_id, principal_id, body.email, token_digest, expires_at),
            )
            row = await cur.fetchone()
            await record_audit_event(
                conn, tenant_id,
                action="portal_invite.created",
                actor_kind="principal", actor_id=principal_id,
                subject_type="portal_invite", subject_id=str(row[0]),
                detail={"email": body.email},
            )
            await conn.commit()
    except Exception:
        logger.exception("portal_invites: falha ao criar invite para tenant=%s", tenant_id)
        raise HTTPException(status_code=500, detail="erro interno ao criar invite")

    invite_id = str(row[0])
    created_at = row[1]

    invite_url = f"{_portal_base_url()}/portal?token={raw_token}"

    logger.info(
        "portal_invite created: invite_id=%s tenant=%s email=%s",
        invite_id, tenant_id, body.email,
    )

    return {
        "invite_id": invite_id,
        "email": body.email,
        "invite_url": invite_url,
        "expires_at": expires_at.isoformat(),
        "created_at": created_at.isoformat() if created_at else None,
        "note": "Envie este link ao cliente. Válido para um único uso.",
    }


@router.get("")
async def list_invites(request: Request, limit: int = 50, offset: int = 0) -> list:
    ctx = _require_ctx(request)
    tenant_id = ctx["tenant_id"]

    async with db_connection() as conn:
        cur = await conn.execute(
            """
            SELECT
                invite_id, email, expires_at,
                redeemed_at, revoked_at, created_at,
                CASE
                    WHEN revoked_at IS NOT NULL        THEN 'revogado'
                    WHEN redeemed_at IS NOT NULL       THEN 'resgatado'
                    WHEN expires_at <= now()           THEN 'expirado'
                    ELSE                                    'pendente'
                END AS status
            FROM g1.portal_invite
            WHERE tenant_id = %s
            ORDER BY created_at DESC
            LIMIT %s OFFSET %s
            """,
            (tenant_id, limit, offset),
        )
        rows = await cur.fetchall()

    return [
        {
            "invite_id": str(r[0]),
            "email": r[1],
            "expires_at": r[2].isoformat() if r[2] else None,
            "redeemed_at": r[3].isoformat() if r[3] else None,
            "revoked_at": r[4].isoformat() if r[4] else None,
            "created_at": r[5].isoformat() if r[5] else None,
            "status": r[6],
        }
        for r in rows
    ]


@router.delete("/{invite_id}", status_code=204, response_model=None)
async def revoke_invite(invite_id: str, request: Request) -> None:
    """Revoga um invite e invalida todas as sessões abertas com ele."""
    ctx = _require_ctx(request)
    tenant_id = ctx["tenant_id"]
    principal_id = ctx["principal_id"]

    async with db_connection() as conn:
        cur = await conn.execute(
            """
            UPDATE g1.portal_invite
               SET revoked_at = now()
             WHERE invite_id = %s
               AND tenant_id = %s
               AND revoked_at IS NULL
            RETURNING invite_id
            """,
            (invite_id, tenant_id),
        )
        row = await cur.fetchone()
        if not row:
            await conn.rollback()
            raise HTTPException(status_code=404, detail="invite não encontrado ou já revogado")

        # Invalida sessões abertas: trunca expires_at para agora
        await conn.execute(
            """
            UPDATE g1.portal_session
               SET expires_at = now()
             WHERE invite_id = %s
               AND expires_at > now()
            """,
            (invite_id,),
        )
        await record_audit_event(
            conn, tenant_id,
            action="portal_invite.revoked",
            actor_kind="principal", actor_id=principal_id,
            subject_type="portal_invite", subject_id=invite_id,
            detail={},
        )
        await conn.commit()

    logger.info("portal_invite revoked: invite_id=%s by tenant=%s", invite_id, tenant_id)
