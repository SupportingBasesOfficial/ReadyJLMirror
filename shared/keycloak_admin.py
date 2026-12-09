"""Keycloak Admin API client for user provisioning.

Used only by the platform-admin surface to create/disable users.
All calls authenticate with the admin service account; tokens are
short-lived and not cached (dev volumes are small, not high-throughput).
"""

from __future__ import annotations

import asyncio
import secrets
import string

import httpx

from shared.config import settings

_REALM_BASE = (
    f"{settings.keycloak_internal_url}/admin/realms/{settings.keycloak_realm}"
)


async def _admin_token() -> str:
    """Exchange admin credentials for a short-lived admin access token."""
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.post(
            f"{settings.keycloak_internal_url}/realms/master/protocol/openid-connect/token",
            data={
                "grant_type": "password",
                "client_id": "admin-cli",
                "username": settings.keycloak_admin_user,
                "password": settings.keycloak_admin_password,
            },
        )
        resp.raise_for_status()
        return resp.json()["access_token"]


def generate_temp_password(length: int = 16) -> str:
    alphabet = string.ascii_letters + string.digits + "!@#$%"
    while True:
        pw = "".join(secrets.choice(alphabet) for _ in range(length))
        if (any(c.isupper() for c in pw)
                and any(c.islower() for c in pw)
                and any(c.isdigit() for c in pw)
                and any(c in "!@#$%" for c in pw)):
            return pw


async def create_user(
    email: str,
    first_name: str,
    last_name: str,
    temp_password: str,
) -> str:
    """Create a Keycloak user and set a temporary password.

    Returns the Keycloak user_id (UUID) which becomes the principal_id.
    Raises httpx.HTTPStatusError on failure.
    """
    token = await _admin_token()
    headers = {"Authorization": f"Bearer {token}"}

    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.post(
            f"{_REALM_BASE}/users",
            headers=headers,
            json={
                "username": email,
                "email": email,
                "firstName": first_name,
                "lastName": last_name,
                "enabled": True,
                "emailVerified": True,
                "requiredActions": ["UPDATE_PASSWORD"],
            },
        )
        if resp.status_code == 409:
            raise ValueError(f"User with email {email!r} already exists in Keycloak")
        resp.raise_for_status()

        # Keycloak returns 201 with Location: .../users/{id}
        location = resp.headers.get("Location", "")
        user_id = location.rstrip("/").split("/")[-1]
        if not user_id:
            raise RuntimeError("Keycloak did not return a user location header")

        # Set the temporary password (user must change on first login)
        pw_resp = await client.put(
            f"{_REALM_BASE}/users/{user_id}/reset-password",
            headers=headers,
            json={"type": "password", "value": temp_password, "temporary": True},
        )
        pw_resp.raise_for_status()

    return user_id


async def set_user_enabled(user_id: str, enabled: bool) -> None:
    """Enable or disable a Keycloak user account."""
    token = await _admin_token()
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.put(
            f"{_REALM_BASE}/users/{user_id}",
            headers={"Authorization": f"Bearer {token}"},
            json={"enabled": enabled},
        )
        resp.raise_for_status()


async def reset_password(user_id: str, new_password: str, temporary: bool = True) -> None:
    """Reset a Keycloak user's password."""
    token = await _admin_token()
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.put(
            f"{_REALM_BASE}/users/{user_id}/reset-password",
            headers={"Authorization": f"Bearer {token}"},
            json={"type": "password", "value": new_password, "temporary": temporary},
        )
        resp.raise_for_status()


async def update_user_profile(
    user_id: str,
    first_name: str | None = None,
    last_name: str | None = None,
    email: str | None = None,
) -> None:
    """Update a Keycloak user's name and/or email."""
    payload: dict = {}
    if first_name is not None:
        payload["firstName"] = first_name
    if last_name is not None:
        payload["lastName"] = last_name
    if email is not None:
        payload["email"] = email
        payload["emailVerified"] = True
    if not payload:
        return
    token = await _admin_token()
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.put(
            f"{_REALM_BASE}/users/{user_id}",
            headers={"Authorization": f"Bearer {token}"},
            json=payload,
        )
        resp.raise_for_status()


async def delete_user(user_id: str) -> None:
    """Delete a Keycloak user entirely."""
    token = await _admin_token()
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.delete(
            f"{_REALM_BASE}/users/{user_id}",
            headers={"Authorization": f"Bearer {token}"},
        )
        resp.raise_for_status()


async def logout_user_sessions(user_id: str) -> None:
    """Terminate all active Keycloak sessions for a user (server-side logout).

    This is called in addition to RP-initiated logout so the SSO session
    is guaranteed to be gone even when Keycloak's end_session redirect
    doesn't invalidate it (e.g. when the client is not configured for
    backchannel logout or the post_logout_redirect_uri is not registered).
    """
    token = await _admin_token()
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.post(
            f"{_REALM_BASE}/users/{user_id}/logout",
            headers={"Authorization": f"Bearer {token}"},
        )
        # 204 = success, 404 = user has no sessions (also fine)
        if resp.status_code not in (200, 204, 404):
            resp.raise_for_status()


async def get_mfa_status_bulk(user_ids: list[str]) -> dict[str, bool | None]:
    """Return {user_id: has_mfa} for a list of user_ids, sharing one admin token.

    Uses the Keycloak credentials endpoint to detect OTP/TOTP enrollment.
    Returns None for a user_id if the request fails (non-fatal).
    """
    if not user_ids:
        return {}
    token = await _admin_token()
    async with httpx.AsyncClient(timeout=10) as client:
        headers = {"Authorization": f"Bearer {token}"}

        async def _check(uid: str) -> tuple[str, bool | None]:
            try:
                r = await client.get(
                    f"{_REALM_BASE}/users/{uid}/credentials",
                    headers=headers,
                )
                if r.status_code == 404:
                    return uid, None
                r.raise_for_status()
                return uid, any(c.get("type") in ("otp", "totp") for c in r.json())
            except Exception:
                return uid, None

        results = await asyncio.gather(*[_check(uid) for uid in user_ids])
        return dict(results)


async def search_users(search: str, max_results: int = 20) -> list[dict]:
    """Search Keycloak users by email or name fragment."""
    token = await _admin_token()
    async with httpx.AsyncClient(timeout=10) as client:
        resp = await client.get(
            f"{_REALM_BASE}/users",
            headers={"Authorization": f"Bearer {token}"},
            params={"search": search, "max": max_results},
        )
        resp.raise_for_status()
        return [
            {
                "user_id": u["id"],
                "email": u.get("email", ""),
                "first_name": u.get("firstName", ""),
                "last_name": u.get("lastName", ""),
                "enabled": u.get("enabled", True),
            }
            for u in resp.json()
        ]
