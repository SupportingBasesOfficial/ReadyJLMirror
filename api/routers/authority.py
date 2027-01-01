"""Authority domain router — session and fence endpoints."""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Header, HTTPException, status
from pydantic import BaseModel, Field

from shared.config import settings
from shared.auth import (
    fence_store,
    session_store,
    make_dev_principal,
    utcnow,
    default_session_lifetime,
)
from jlmirror_authority.session import (
    BrowserSessionHandle,
    issue_browser_session,
    retire_browser_session,
)
from jlmirror_authority.fencing import acquire_next_fence
from jlmirror_authority.model import AdmissionDenied

router = APIRouter(prefix="/api/v1", tags=["authority"])


# ---------------------------------------------------------------------------
# Session endpoints
# ---------------------------------------------------------------------------


class SessionIssueRequest(BaseModel):
    principal_id: str = Field(..., max_length=255)
    credential_generation: str = Field(..., max_length=64)


class SessionIssueResponse(BaseModel):
    session_handle: str
    session_generation: str
    principal_id: str
    expires_at: str


@router.post("/auth/session/issue", response_model=SessionIssueResponse)
async def issue_session(
    body: SessionIssueRequest,
    x_principal_id: Annotated[str | None, Header()] = None,
) -> SessionIssueResponse:
    """Issue a browser session for the given principal (development mode)."""
    if not settings.is_development:
        raise HTTPException(status_code=403, detail="not available outside development")
    principal = make_dev_principal(body.principal_id, body.credential_generation)
    try:
        handle = issue_browser_session(
            authority=session_store,
            principal=principal,
            now=utcnow(),
            lifetime=default_session_lifetime(),
        )
    except AdmissionDenied as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc

    record = session_store.resolve(handle.digest)
    assert record is not None
    return SessionIssueResponse(
        session_handle=handle.value,
        session_generation=record.session_generation,
        principal_id=record.principal.principal_id,
        expires_at=record.expires_at.isoformat(),
    )


class SessionRetireRequest(BaseModel):
    session_handle: str = Field(..., max_length=255)


def _retire_dev_session(handle: BrowserSessionHandle) -> bool:
    """/auth/session/issue (development only) keeps sessions in memory."""
    if not settings.is_development:
        return False
    try:
        retire_browser_session(
            authority=session_store, handle=handle, now=utcnow())
    except AdmissionDenied:
        return False
    return True


@router.post("/auth/session/retire", status_code=status.HTTP_204_NO_CONTENT, response_model=None)
async def retire_session(body: SessionRetireRequest) -> None:
    """Retire a browser session by handle.

    Operates directly on g1.browser_sessions so retirement is durable
    and cross-replica regardless of the in-memory session_store state.
    """
    try:
        handle = BrowserSessionHandle(value=body.session_handle)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    from shared.db import db_connection
    try:
        async with db_connection() as conn:
            cur = await conn.execute(
                "UPDATE g1.browser_sessions SET retired = TRUE "
                "WHERE handle_digest = %s AND retired = FALSE",
                (handle.digest,),
            )
            await conn.commit()
            if cur.rowcount == 0 and not _retire_dev_session(handle):
                raise HTTPException(
                    status_code=status.HTTP_403_FORBIDDEN,
                    detail="session not found or already retired",
                )
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc)) from exc


# ---------------------------------------------------------------------------
# Fence endpoints
# ---------------------------------------------------------------------------


class FenceBootstrapRequest(BaseModel):
    fence_scope_id: str = Field(..., max_length=255)
    generation_id: str = Field(..., max_length=64)


class FenceResponse(BaseModel):
    fence_scope_id: str
    current_fence_epoch: int
    current_generation_id: str
    authority_state: str


@router.post("/fence/bootstrap", response_model=FenceResponse)
async def bootstrap_fence(body: FenceBootstrapRequest) -> FenceResponse:
    """Bootstrap a fence scope with an initial generation."""
    if not settings.is_development:
        raise HTTPException(status_code=403, detail="not available outside development")
    record = fence_store.bootstrap(body.fence_scope_id, body.generation_id)
    return FenceResponse(
        fence_scope_id=record.fence_scope_id,
        current_fence_epoch=record.current_fence_epoch,
        current_generation_id=record.current_generation_id,
        authority_state=record.authority_state,
    )


class FenceAcquireRequest(BaseModel):
    fence_scope_id: str = Field(..., max_length=255)
    expected_predecessor_epoch: int
    expected_predecessor_generation_id: str = Field(..., max_length=64)
    successor_generation_id: str = Field(..., max_length=64)


@router.post("/fence/acquire", response_model=FenceResponse)
async def acquire_fence(body: FenceAcquireRequest) -> FenceResponse:
    """Acquire the next fence epoch for a scope."""
    if not settings.is_development:
        raise HTTPException(status_code=403, detail="not available outside development")
    try:
        record = acquire_next_fence(
            authority=fence_store,
            fence_scope_id=body.fence_scope_id,
            expected_predecessor_epoch=body.expected_predecessor_epoch,
            expected_predecessor_generation_id=body.expected_predecessor_generation_id,
            successor_generation_id=body.successor_generation_id,
        )
    except (AdmissionDenied, ValueError) as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return FenceResponse(
        fence_scope_id=record.fence_scope_id,
        current_fence_epoch=record.current_fence_epoch,
        current_generation_id=record.current_generation_id,
        authority_state=record.authority_state,
    )


@router.get("/fence/current/{fence_scope_id}", response_model=FenceResponse | None)
async def current_fence(fence_scope_id: str) -> FenceResponse | None:
    """Get the current fence state for a scope."""
    if not settings.is_development:
        raise HTTPException(status_code=403, detail="not available outside development")
    record = fence_store.current(fence_scope_id)
    if record is None:
        return None
    return FenceResponse(
        fence_scope_id=record.fence_scope_id,
        current_fence_epoch=record.current_fence_epoch,
        current_generation_id=record.current_generation_id,
        authority_state=record.authority_state,
    )
