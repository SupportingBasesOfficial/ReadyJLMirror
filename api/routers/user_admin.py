"""Tenant-scoped user administration — full lifecycle.

Covers create, list, update profile, change role, deactivate, reactivate,
reset password, and remove for the four account personas:
  - Admin MSP / Cliente Monitorado — Keycloak-backed (oidc_user kind)
  - TV Mode (display_principal kind) — token-only, no Keycloak login

Requires tenant:admin on the calling principal. All mutations emit
durable audit evidence.
"""

from __future__ import annotations

import logging
import secrets

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, EmailStr, Field

from shared import access
from shared.audit import record_audit_event
from shared.db import db_connection, db_tenant_connection
from shared import keycloak_admin as kc
from shared import quota as quota_enforcement

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/v1/admin", tags=["user-admin"])

ROLES = ("admin", "operator", "viewer", "auditor")


# ---------------------------------------------------------------------------
# Auth helper
# ---------------------------------------------------------------------------


async def _require_tenant_admin(request: Request) -> tuple[str, str]:
    ctx = getattr(request.state, "jlmirror_context", None)
    if ctx is None or not ctx.get("tenant_id"):
        raise HTTPException(status_code=403, detail="tenant authority required")
    tenant_id = ctx["tenant_id"]
    principal_id = ctx["principal_id"]
    async with db_connection() as conn:
        perms = await access.effective_permissions(conn, principal_id, tenant_id)
    if "tenant:admin" not in perms:
        raise HTTPException(status_code=403, detail="tenant:admin required")
    return tenant_id, principal_id


def _split_name(display_name: str | None) -> tuple[str, str]:
    parts = (display_name or "").strip().split(" ", 1)
    return parts[0], parts[1] if len(parts) > 1 else ""


# ---------------------------------------------------------------------------
# List users
# ---------------------------------------------------------------------------


@router.get("/users")
async def list_users(request: Request,
                     limit: int = Query(default=200, ge=1, le=1000),
                     offset: int = Query(default=0, ge=0)) -> list[dict]:
    tenant, _ = await _require_tenant_admin(request)
    async with db_tenant_connection(tenant) as conn:
        cur = await conn.execute(
            """
            SELECT p.principal_id, p.active, p.created_at,
                   p.display_name, p.email, p.idp_subject_ref,
                   tm.role, tm.state AS membership_state,
                   MAX(bs.authenticated_at) AS last_login
              FROM g1.principals p
              JOIN g1.tenant_memberships tm ON tm.principal_id = p.principal_id
              LEFT JOIN g1.browser_sessions bs ON bs.principal_id = p.principal_id
             WHERE tm.tenant_id = %s
             GROUP BY p.principal_id, p.active, p.created_at, p.display_name,
                      p.email, p.idp_subject_ref, tm.role, tm.state
             ORDER BY p.created_at
             LIMIT %s OFFSET %s
            """,
            (tenant, limit, offset),
        )
        rows = await cur.fetchall()

    result = []
    for r in rows:
        first, last = _split_name(r[3])
        result.append({
            "principal_id": r[0],
            "active": r[1],
            "created_at": r[2].isoformat() if r[2] else None,
            "display_name": r[3] or "",
            "first_name": first,
            "last_name": last,
            "email": r[4] or "",
            "idp_subject_ref": r[5] or "",
            "kc_enabled": r[1],
            "role": r[6],
            "membership_state": r[7],
            "last_login": r[8].isoformat() if r[8] else None,
            "mfa_enabled": None,
        })

    # Enrich MFA status from Keycloak (non-fatal: failures leave mfa_enabled=None)
    kc_ids = [u["idp_subject_ref"] for u in result if u["idp_subject_ref"]]
    if kc_ids:
        try:
            mfa_map = await kc.get_mfa_status_bulk(kc_ids)
            for u in result:
                u["mfa_enabled"] = mfa_map.get(u["idp_subject_ref"])
        except Exception:
            pass

    return result


@router.get("/users/{principal_id}")
async def get_user(request: Request, principal_id: str) -> dict:
    tenant, _ = await _require_tenant_admin(request)
    async with db_tenant_connection(tenant) as conn:
        cur = await conn.execute(
            """
            SELECT p.principal_id, p.active, p.created_at,
                   p.display_name, p.email, p.idp_subject_ref,
                   tm.role, tm.state AS membership_state,
                   MAX(bs.authenticated_at) AS last_login,
                   COUNT(DISTINCT bs.handle_digest) AS session_count
              FROM g1.principals p
              JOIN g1.tenant_memberships tm ON tm.principal_id = p.principal_id
              LEFT JOIN g1.browser_sessions bs ON bs.principal_id = p.principal_id
             WHERE tm.tenant_id = %s
               AND p.principal_id = %s
             GROUP BY p.principal_id, p.active, p.created_at, p.display_name,
                      p.email, p.idp_subject_ref, tm.role, tm.state
            """,
            (tenant, principal_id),
        )
        row = await cur.fetchone()

    if not row:
        raise HTTPException(status_code=404, detail="user not found")

    first, last = _split_name(row[3])
    user = {
        "principal_id": row[0],
        "active": row[1],
        "created_at": row[2].isoformat() if row[2] else None,
        "display_name": row[3] or "",
        "first_name": first,
        "last_name": last,
        "email": row[4] or "",
        "idp_subject_ref": row[5] or "",
        "kc_enabled": row[1],
        "role": row[6],
        "membership_state": row[7],
        "last_login": row[8].isoformat() if row[8] else None,
        "session_count": row[9],
        "mfa_enabled": None,
    }

    if user["idp_subject_ref"]:
        try:
            mfa_map = await kc.get_mfa_status_bulk([user["idp_subject_ref"]])
            user["mfa_enabled"] = mfa_map.get(user["idp_subject_ref"])
        except Exception:
            pass

    return user


# ---------------------------------------------------------------------------
# Create user (Keycloak-backed)
# ---------------------------------------------------------------------------


class UserCreate(BaseModel):
    email: EmailStr
    first_name: str = Field(..., max_length=255)
    last_name: str = Field("", max_length=255)
    role: str = Field("viewer", max_length=64)


@router.post("/users", status_code=201)
async def create_user(request: Request, body: UserCreate) -> dict:
    tenant, actor = await _require_tenant_admin(request)

    if body.role not in ROLES:
        raise HTTPException(422, detail=f"role must be one of {ROLES}")
    if not body.email or "@" not in body.email:
        raise HTTPException(422, detail="valid email required")

    async with db_connection() as quota_conn:
        cur = await quota_conn.execute(
            """
            SELECT COUNT(*)
              FROM g1.principals p
              JOIN g1.tenant_memberships tm
                ON tm.principal_id = p.principal_id
             WHERE tm.tenant_id = %s
               AND p.active = TRUE
               AND p.kind = 'oidc_user'
            """,
            (tenant,),
        )
        user_count = (await cur.fetchone())[0]
        await quota_enforcement.check_quota(
            quota_conn, tenant, "max_users", user_count
        )

    temp_password = kc.generate_temp_password()
    display_name = f"{body.first_name} {body.last_name}".strip()

    # Create in Keycloak — returns UUID used as principal_id
    try:
        user_id = await kc.create_user(
            email=body.email.strip().lower(),
            first_name=body.first_name.strip(),
            last_name=body.last_name.strip(),
            temp_password=temp_password,
        )
    except ValueError as exc:
        raise HTTPException(409, detail=str(exc))

    # Insert principal + membership; rollback Keycloak on DB failure
    membership_id = f"mem_{secrets.token_urlsafe(12)}"
    credential_gen = f"adm-{secrets.token_urlsafe(8)}"
    try:
        async with db_tenant_connection(tenant) as conn:
            await conn.execute(
                """
                INSERT INTO g1.principals
                    (principal_id, kind, credential_generation,
                     idp_subject_ref, display_name, email, active)
                VALUES (%s, 'oidc_user', %s, %s, %s, %s, TRUE)
                """,
                (user_id, credential_gen, user_id, display_name,
                 body.email.strip().lower()),
            )
            await conn.execute(
                """
                INSERT INTO g1.tenant_memberships
                    (membership_id, tenant_id, principal_id, role)
                VALUES (%s, %s, %s, %s)
                """,
                (membership_id, tenant, user_id, body.role),
            )
            await record_audit_event(
                conn, tenant,
                action="user.created",
                actor_kind="principal", actor_id=actor,
                subject_type="principal", subject_id=user_id,
                detail={"email": body.email, "role": body.role},
            )
            await conn.commit()
    except Exception as exc:
        logger.warning("DB insert failed after Keycloak create for %s: %s",
                       user_id, exc)
        try:
            await kc.delete_user(user_id)
        except Exception:
            logger.warning("Keycloak rollback failed for %s", user_id)
        raise HTTPException(500, detail="user creation failed; keycloak user removed")

    return {"principal_id": user_id, "temp_password": temp_password}


# ---------------------------------------------------------------------------
# Update profile
# ---------------------------------------------------------------------------


class UserUpdate(BaseModel):
    first_name: str | None = Field(None, max_length=255)
    last_name: str | None = Field(None, max_length=255)
    email: EmailStr | None = None


@router.patch("/users/{principal_id}")
async def update_user(
    request: Request, principal_id: str, body: UserUpdate
) -> dict:
    tenant, actor = await _require_tenant_admin(request)

    async with db_tenant_connection(tenant) as conn:
        # Verify user is in this tenant
        cur = await conn.execute(
            """
            SELECT p.idp_subject_ref, p.display_name, p.email
              FROM g1.principals p
              JOIN g1.tenant_memberships tm USING (principal_id)
             WHERE p.principal_id = %s AND tm.tenant_id = %s
               AND tm.state = 'active'
            """,
            (principal_id, tenant),
        )
        row = await cur.fetchone()
        if row is None:
            raise HTTPException(404, detail="user not found in tenant")

        idp_ref, current_display, current_email = row[0], row[1], row[2]

        # Build new display_name
        old_first, old_last = _split_name(current_display)
        new_first = body.first_name.strip() if body.first_name is not None else old_first
        new_last = body.last_name.strip() if body.last_name is not None else old_last
        new_display = f"{new_first} {new_last}".strip()
        new_email = body.email.strip().lower() if body.email else current_email

        await conn.execute(
            """
            UPDATE g1.principals
               SET display_name = %s, email = %s
             WHERE principal_id = %s
            """,
            (new_display, new_email, principal_id),
        )
        await record_audit_event(
            conn, tenant,
            action="user.updated",
            actor_kind="principal", actor_id=actor,
            subject_type="principal", subject_id=principal_id,
            detail={"display_name": new_display, "email": new_email},
        )
        await conn.commit()

    # Update Keycloak if user has an IdP binding
    if idp_ref:
        try:
            await kc.update_user_profile(
                user_id=idp_ref,
                first_name=new_first or None,
                last_name=new_last or None,
                email=new_email if new_email != current_email else None,
            )
        except Exception as exc:
            logger.warning("Keycloak profile update failed for %s: %s",
                           principal_id, exc)

    return {"principal_id": principal_id, "display_name": new_display}


# ---------------------------------------------------------------------------
# Change role
# ---------------------------------------------------------------------------


class RoleUpdate(BaseModel):
    role: str = Field(..., max_length=64)


@router.patch("/users/{principal_id}/role")
async def change_role(
    request: Request, principal_id: str, body: RoleUpdate
) -> dict:
    tenant, actor = await _require_tenant_admin(request)

    if body.role not in ROLES:
        raise HTTPException(422, detail=f"role must be one of {ROLES}")

    async with db_tenant_connection(tenant) as conn:
        cur = await conn.execute(
            """
            UPDATE g1.tenant_memberships
               SET role = %s
             WHERE principal_id = %s AND tenant_id = %s
               AND state = 'active'
            """,
            (body.role, principal_id, tenant),
        )
        if cur.rowcount != 1:
            raise HTTPException(404, detail="active membership not found")
        await conn.execute("RESET ROLE")
        await record_audit_event(
            conn, tenant,
            action="user.role_changed",
            actor_kind="principal", actor_id=actor,
            subject_type="principal", subject_id=principal_id,
            detail={"role": body.role},
        )
        await conn.commit()

    return {"principal_id": principal_id, "role": body.role}


# ---------------------------------------------------------------------------
# Deactivate / reactivate
# ---------------------------------------------------------------------------


@router.post("/users/{principal_id}/deactivate")
async def deactivate_user(request: Request, principal_id: str) -> dict:
    tenant, actor = await _require_tenant_admin(request)

    async with db_tenant_connection(tenant) as conn:
        cur = await conn.execute(
            """
            SELECT p.idp_subject_ref
              FROM g1.principals p
              JOIN g1.tenant_memberships tm USING (principal_id)
             WHERE p.principal_id = %s AND tm.tenant_id = %s
            """,
            (principal_id, tenant),
        )
        row = await cur.fetchone()
        if row is None:
            raise HTTPException(404, detail="user not found in tenant")
        idp_ref = row[0]

        await conn.execute(
            "UPDATE g1.principals SET active = FALSE WHERE principal_id = %s",
            (principal_id,),
        )
        await conn.execute(
            """
            UPDATE g1.tenant_memberships SET state = 'revoked'
             WHERE principal_id = %s AND tenant_id = %s AND state = 'active'
            """,
            (principal_id, tenant),
        )
        await record_audit_event(
            conn, tenant,
            action="user.deactivated",
            actor_kind="principal", actor_id=actor,
            subject_type="principal", subject_id=principal_id,
        )
        await conn.commit()

    if idp_ref:
        try:
            await kc.set_user_enabled(idp_ref, False)
            await kc.logout_user_sessions(idp_ref)
        except Exception as exc:
            logger.warning("Keycloak disable failed for %s: %s",
                           principal_id, exc)

    return {"principal_id": principal_id, "active": False}


@router.post("/users/{principal_id}/reactivate")
async def reactivate_user(request: Request, principal_id: str) -> dict:
    tenant, actor = await _require_tenant_admin(request)

    async with db_tenant_connection(tenant) as conn:
        cur = await conn.execute(
            """
            SELECT p.idp_subject_ref
              FROM g1.principals p
              JOIN g1.tenant_memberships tm USING (principal_id)
             WHERE p.principal_id = %s AND tm.tenant_id = %s
            """,
            (principal_id, tenant),
        )
        row = await cur.fetchone()
        if row is None:
            raise HTTPException(404, detail="user not found in tenant")
        idp_ref = row[0]

        await conn.execute(
            "UPDATE g1.principals SET active = TRUE WHERE principal_id = %s",
            (principal_id,),
        )
        await conn.execute(
            """
            UPDATE g1.tenant_memberships SET state = 'active'
             WHERE principal_id = %s AND tenant_id = %s AND state = 'revoked'
            """,
            (principal_id, tenant),
        )
        await record_audit_event(
            conn, tenant,
            action="user.reactivated",
            actor_kind="principal", actor_id=actor,
            subject_type="principal", subject_id=principal_id,
        )
        await conn.commit()

    if idp_ref:
        try:
            await kc.set_user_enabled(idp_ref, True)
        except Exception as exc:
            logger.warning("Keycloak enable failed for %s: %s",
                           principal_id, exc)

    return {"principal_id": principal_id, "active": True}


# ---------------------------------------------------------------------------
# Reset password
# ---------------------------------------------------------------------------


@router.post("/users/{principal_id}/reset-password")
async def reset_password(request: Request, principal_id: str) -> dict:
    tenant, actor = await _require_tenant_admin(request)

    async with db_connection() as conn:
        cur = await conn.execute(
            """
            SELECT p.idp_subject_ref
              FROM g1.principals p
              JOIN g1.tenant_memberships tm USING (principal_id)
             WHERE p.principal_id = %s AND tm.tenant_id = %s
            """,
            (principal_id, tenant),
        )
        row = await cur.fetchone()
        if row is None:
            raise HTTPException(404, detail="user not found in tenant")
        idp_ref = row[0]

    if not idp_ref:
        raise HTTPException(422, detail="user has no IdP binding")

    temp_password = kc.generate_temp_password()
    await kc.reset_password(idp_ref, temp_password, temporary=True)
    await kc.logout_user_sessions(idp_ref)

    async with db_tenant_connection(tenant) as conn:
        await record_audit_event(
            conn, tenant,
            action="user.password_reset",
            actor_kind="principal", actor_id=actor,
            subject_type="principal", subject_id=principal_id,
        )
        await conn.commit()

    return {"temp_password": temp_password}


# ---------------------------------------------------------------------------
# Delete user
# ---------------------------------------------------------------------------


@router.delete("/users/{principal_id}", status_code=200)
async def delete_user(request: Request, principal_id: str) -> dict:
    tenant, actor = await _require_tenant_admin(request)

    async with db_tenant_connection(tenant) as conn:
        cur = await conn.execute(
            """
            SELECT p.idp_subject_ref
              FROM g1.principals p
              JOIN g1.tenant_memberships tm USING (principal_id)
             WHERE p.principal_id = %s AND tm.tenant_id = %s
            """,
            (principal_id, tenant),
        )
        row = await cur.fetchone()
        if row is None:
            raise HTTPException(404, detail="user not found in tenant")
        idp_ref = row[0]

        # Remove membership in this tenant
        await conn.execute(
            """
            DELETE FROM g1.tenant_memberships
             WHERE principal_id = %s AND tenant_id = %s
            """,
            (principal_id, tenant),
        )

        # Check remaining memberships — only nuke principal if isolated
        cur = await conn.execute(
            "SELECT count(*) FROM g1.tenant_memberships WHERE principal_id = %s",
            (principal_id,),
        )
        remaining = (await cur.fetchone())[0]

        if remaining == 0:
            await conn.execute(
                "DELETE FROM g1.principals WHERE principal_id = %s",
                (principal_id,),
            )

        await record_audit_event(
            conn, tenant,
            action="user.deleted",
            actor_kind="principal", actor_id=actor,
            subject_type="principal", subject_id=principal_id,
            detail={"remaining_memberships": remaining},
        )
        await conn.commit()

    # Delete from Keycloak only when no remaining memberships
    if remaining == 0 and idp_ref:
        try:
            await kc.delete_user(idp_ref)
        except Exception as exc:
            logger.warning("Keycloak delete failed for %s: %s",
                           principal_id, exc)

    return {"principal_id": principal_id, "deleted": True,
            "kc_deleted": remaining == 0 and bool(idp_ref)}


# ---------------------------------------------------------------------------
# TV Mode — display token lifecycle
# ---------------------------------------------------------------------------


class DisplayTokenCreate(BaseModel):
    label: str = Field(..., max_length=120)
    tenant_id: str | None = Field(None, max_length=255)
    expires_in_days: int | None = None


@router.get("/display-tokens")
async def list_display_tokens(request: Request,
                              limit: int = Query(default=200, ge=1, le=1000),
                              offset: int = Query(default=0, ge=0)) -> list[dict]:
    tenant, _ = await _require_tenant_admin(request)
    async with db_connection() as conn:
        cur = await conn.execute(
            """
            SELECT t.principal_id, t.tenant_id, t.label,
                   t.created_at, t.expires_at, t.retired
              FROM g1.display_tokens t
             WHERE t.tenant_id = %s
             ORDER BY t.created_at DESC
             LIMIT %s OFFSET %s
            """,
            (tenant, limit, offset),
        )
        return [
            {
                "principal_id": r[0],
                "tenant_id": r[1],
                "label": r[2],
                "created_at": r[3].isoformat() if r[3] else None,
                "expires_at": r[4].isoformat() if r[4] else None,
                "retired": r[5],
            }
            for r in await cur.fetchall()
        ]


@router.post("/display-tokens", status_code=201)
async def create_display_token(
    request: Request, body: DisplayTokenCreate
) -> dict:
    tenant, actor = await _require_tenant_admin(request)

    principal_id = f"tv_{secrets.token_urlsafe(16)}"
    raw_token = secrets.token_urlsafe(32)
    import hashlib
    token_digest = hashlib.sha256(raw_token.encode()).hexdigest()
    credential_gen = f"tv-{secrets.token_urlsafe(8)}"

    expires_expr = (
        f"transaction_timestamp() + ('{body.expires_in_days} days')::interval"
        if body.expires_in_days else "NULL"
    )

    async with db_tenant_connection(tenant) as conn:
        await conn.execute(
            """
            INSERT INTO g1.principals
                (principal_id, kind, credential_generation)
            VALUES (%s, 'display_principal', %s)
            """,
            (principal_id, credential_gen),
        )
        await conn.execute(
            f"""
            INSERT INTO g1.display_tokens
                (principal_id, tenant_id, token_digest, label, expires_at)
            VALUES (%s, %s, %s, %s, {expires_expr})
            """,
            (principal_id, tenant, token_digest, body.label),
        )
        await record_audit_event(
            conn, tenant,
            action="display_token.created",
            actor_kind="principal", actor_id=actor,
            subject_type="principal", subject_id=principal_id,
            detail={"label": body.label},
        )
        await conn.commit()

    return {
        "principal_id": principal_id,
        "token": raw_token,
        "label": body.label,
    }


@router.post("/display-tokens/{principal_id}/retire")
async def retire_display_token(request: Request, principal_id: str) -> dict:
    tenant, actor = await _require_tenant_admin(request)

    async with db_tenant_connection(tenant) as conn:
        cur = await conn.execute(
            """
            UPDATE g1.display_tokens SET retired = TRUE
             WHERE principal_id = %s AND tenant_id = %s AND retired = FALSE
            """,
            (principal_id, tenant),
        )
        if cur.rowcount != 1:
            raise HTTPException(404, detail="active display token not found")
        await conn.execute(
            "UPDATE g1.principals SET active = FALSE WHERE principal_id = %s",
            (principal_id,),
        )
        await record_audit_event(
            conn, tenant,
            action="display_token.retired",
            actor_kind="principal", actor_id=actor,
            subject_type="principal", subject_id=principal_id,
        )
        await conn.commit()

    return {"principal_id": principal_id, "retired": True}


# ---------------------------------------------------------------------------
# TV device config — persistent per-device settings (G13)
# ---------------------------------------------------------------------------


_TV_CONFIG_COLUMNS = ("brightness", "theme", "rotation", "default_view", "label")
_VALID_THEMES = ("light", "dark", "auto")
_VALID_ROTATIONS = (0, 90, 180, 270)


class DeviceConfigUpdate(BaseModel):
    brightness: int | None = None
    theme: str | None = Field(None, max_length=64)
    rotation: int | None = None
    default_view: str | None = Field(None, max_length=64)
    label: str | None = Field(None, max_length=120)


@router.get("/display-tokens/{principal_id}/config")
async def get_device_config(request: Request, principal_id: str) -> dict:
    tenant, _ = await _require_tenant_admin(request)

    async with db_tenant_connection(tenant) as conn:
        cur = await conn.execute(
            """
            SELECT brightness, theme, rotation, default_view, label, updated_at
              FROM g1.tv_device_config
             WHERE principal_id = %s AND tenant_id = %s
            """,
            (principal_id, tenant),
        )
        row = await cur.fetchone()

    if row is None:
        return {
            "principal_id": principal_id,
            "brightness": 100,
            "theme": "dark",
            "rotation": 0,
            "default_view": "dashboard",
            "label": None,
            "updated_at": None,
        }

    return {
        "principal_id": principal_id,
        "brightness": row[0],
        "theme": row[1],
        "rotation": row[2],
        "default_view": row[3],
        "label": row[4],
        "updated_at": row[5].isoformat() if row[5] else None,
    }


@router.patch("/display-tokens/{principal_id}/config")
async def update_device_config(
    request: Request, principal_id: str, body: DeviceConfigUpdate
) -> dict:
    tenant, actor = await _require_tenant_admin(request)

    if body.theme is not None and body.theme not in _VALID_THEMES:
        raise HTTPException(422, detail=f"theme must be one of {_VALID_THEMES}")
    if body.rotation is not None and body.rotation not in _VALID_ROTATIONS:
        raise HTTPException(422, detail=f"rotation must be one of {_VALID_ROTATIONS}")
    if body.brightness is not None and not (0 <= body.brightness <= 100):
        raise HTTPException(422, detail="brightness must be 0–100")

    # Verify the token belongs to this tenant
    async with db_tenant_connection(tenant) as conn:
        cur = await conn.execute(
            "SELECT 1 FROM g1.display_tokens WHERE principal_id = %s AND tenant_id = %s",
            (principal_id, tenant),
        )
        if await cur.fetchone() is None:
            raise HTTPException(404, detail="display token not found")

        await conn.execute(
            """
            INSERT INTO g1.tv_device_config
                (principal_id, tenant_id, brightness, theme, rotation, default_view, label)
            VALUES (%s, %s,
                COALESCE(%s, 100), COALESCE(%s, 'dark'),
                COALESCE(%s, 0), COALESCE(%s, 'dashboard'), %s)
            ON CONFLICT (principal_id) DO UPDATE SET
                brightness   = COALESCE(EXCLUDED.brightness,   g1.tv_device_config.brightness),
                theme        = COALESCE(EXCLUDED.theme,        g1.tv_device_config.theme),
                rotation     = COALESCE(EXCLUDED.rotation,     g1.tv_device_config.rotation),
                default_view = COALESCE(EXCLUDED.default_view, g1.tv_device_config.default_view),
                label        = COALESCE(EXCLUDED.label,        g1.tv_device_config.label),
                updated_at   = now()
            """,
            (principal_id, tenant,
             body.brightness, body.theme,
             body.rotation, body.default_view, body.label),
        )
        await record_audit_event(
            conn, tenant,
            action="display_token.config_updated",
            actor_kind="principal", actor_id=actor,
            subject_type="principal", subject_id=principal_id,
            detail={k: v for k, v in body.model_dump().items() if v is not None},
        )
        await conn.commit()

    return {"principal_id": principal_id, "updated": True}
