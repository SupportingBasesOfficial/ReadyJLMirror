import asyncio
import re
import time
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from shared.audit import record_audit_event
from shared.auth import _require_operate
from shared.db import db_connection

router = APIRouter(prefix="/api/v1/sql-console", tags=["sql-console"])

_MAX_ROWS = 500
_TIMEOUT_SECONDS = 10

# Patterns that are never allowed regardless of phrasing.
_DENY_PATTERNS = re.compile(
    r"^\s*(insert|update|delete|drop|truncate|alter|create|grant|revoke"
    r"|copy|vacuum|analyze|cluster|reindex|comment|notify|listen|unlisten"
    r"|set\s+role|set\s+session|set\s+local|execute|call|do)\b",
    re.IGNORECASE,
)


def _validate_query(sql: str) -> None:
    """Raise 400 if the SQL is not a plain SELECT / WITH...SELECT."""
    stripped = sql.strip().rstrip(";")
    if _DENY_PATTERNS.match(stripped):
        raise HTTPException(400, "Apenas consultas SELECT são permitidas")
    if not re.match(r"^\s*(select|with)\b", stripped, re.IGNORECASE):
        raise HTTPException(400, "A consulta deve começar com SELECT ou WITH")


def _inject_limit(sql: str) -> str:
    """Append LIMIT if the query has none, to cap result size."""
    stripped = sql.strip().rstrip(";")
    if not re.search(r"\blimit\b", stripped, re.IGNORECASE):
        return f"{stripped}\nLIMIT {_MAX_ROWS}"
    return stripped


class ExecuteRequest(BaseModel):
    query: str = Field(..., max_length=32768)


# ── Execute ───────────────────────────────────────────────────────────────────

@router.post("/execute")
async def execute_query(request: Request, body: ExecuteRequest):
    tid, actor = await _require_operate(request)

    query = body.query.strip()
    if not query:
        raise HTTPException(400, "query vazia")

    _validate_query(query)
    safe_query = _inject_limit(query)

    t0 = time.monotonic()
    status = "completed"
    error_message: Optional[str] = None
    rows: list = []
    columns: list = []

    try:
        async with db_connection() as conn:
            # Read-only transaction + statement timeout
            await conn.execute(f"SET LOCAL statement_timeout = '{_TIMEOUT_SECONDS * 1000}'")
            await conn.execute("SET TRANSACTION READ ONLY")

            async def _run():
                cur = await conn.execute(safe_query)
                return cur

            cur = await asyncio.wait_for(_run(), timeout=_TIMEOUT_SECONDS + 1)
            result = await cur.fetchall()

            if result and cur.description:
                columns = [d[0] for d in cur.description]
                rows = [list(r) for r in result]

    except asyncio.TimeoutError:
        status = "failed"
        error_message = f"Timeout: consulta excedeu {_TIMEOUT_SECONDS}s"
    except Exception as exc:
        status = "failed"
        error_message = str(exc)

    duration_ms = int((time.monotonic() - t0) * 1000)
    row_count = len(rows) if status == "completed" else None

    history_id: Optional[str] = None
    history_at: Optional[str] = None
    async with db_connection() as conn:
        cur = await conn.execute(
            """
            INSERT INTO g1.sql_console_history
                (tenant_id, query_text, status, duration_ms, row_count,
                 error_message, executed_by)
            VALUES (%s, %s, %s, %s, %s, %s, %s)
            RETURNING id, executed_at
            """,
            (tid, query, status, duration_ms, row_count, error_message, actor),
        )
        hist = await cur.fetchone()
        if hist:
            history_id = str(hist[0])
            history_at = hist[1].isoformat()
        await record_audit_event(
            conn, tid,
            action="sql_console.execute",
            actor_kind="principal",
            actor_id=actor,
            subject_type="sql_console_history",
            subject_id=history_id or "",
            detail={"status": status, "duration_ms": duration_ms},
        )
        await conn.commit()

    return {
        "id": history_id,
        "executed_at": history_at,
        "status": status,
        "duration_ms": duration_ms,
        "row_count": row_count,
        "error_message": error_message,
        "columns": columns,
        "rows": rows,
    }


# ── History ───────────────────────────────────────────────────────────────────

@router.get("/history")
async def list_history(request: Request, limit: int = 50):
    tid, _ = await _require_operate(request)
    async with db_connection() as conn:
        cur = await conn.execute(
            """
            SELECT h.id, h.query_text, h.status, h.duration_ms, h.row_count,
                   h.error_message, h.executed_at, h.executed_by
              FROM g1.sql_console_history h
             WHERE h.tenant_id = %s
             ORDER BY h.executed_at DESC
             LIMIT %s
            """,
            (tid, limit),
        )
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r)) for r in await cur.fetchall()]


@router.delete("/history/{history_id}", status_code=204, response_model=None)
async def delete_history(request: Request, history_id: UUID):
    tid, _ = await _require_operate(request)
    async with db_connection() as conn:
        cur = await conn.execute(
            "DELETE FROM g1.sql_console_history WHERE id = %s AND tenant_id = %s",
            (history_id, tid),
        )
        await conn.commit()
    if cur.rowcount == 0:
        raise HTTPException(404, "histórico não encontrado")


# ── Schema inspection ─────────────────────────────────────────────────────────

@router.get("/tables")
async def list_tables(request: Request, schema: str = "g1"):
    await _require_operate(request)
    if not re.match(r"^[a-z_][a-z0-9_]*$", schema):
        raise HTTPException(400, "schema inválido")
    async with db_connection() as conn:
        cur = await conn.execute(
            """
            SELECT table_name, table_type
              FROM information_schema.tables
             WHERE table_schema = %s
             ORDER BY table_name
            """,
            (schema,),
        )
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r)) for r in await cur.fetchall()]


@router.get("/tables/{schema}/{table}/columns")
async def list_columns(request: Request, schema: str, table: str):
    await _require_operate(request)
    if not re.match(r"^[a-z_][a-z0-9_]*$", schema):
        raise HTTPException(400, "schema inválido")
    if not re.match(r"^[a-z_][a-z0-9_]*$", table):
        raise HTTPException(400, "table inválida")
    async with db_connection() as conn:
        cur = await conn.execute(
            """
            SELECT column_name, data_type, is_nullable, column_default
              FROM information_schema.columns
             WHERE table_schema = %s AND table_name = %s
             ORDER BY ordinal_position
            """,
            (schema, table),
        )
        cols = [d[0] for d in cur.description]
        return [dict(zip(cols, r)) for r in await cur.fetchall()]
