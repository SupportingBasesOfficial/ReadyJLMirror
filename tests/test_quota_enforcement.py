"""Tests for shared/quota.py — G13 Phase 3 enforcement gate."""
from __future__ import annotations

import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from shared.quota import (
    _NOTIFICATION_COOLDOWN_HOURS,
    _record_and_notify,
    check_quota,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_conn(quota_row=None, cooldown_row=None):
    """Return a fake async DB connection whose execute() returns controlled rows."""
    conn = AsyncMock()

    async def _execute(sql, params=()):
        cur = AsyncMock()
        if "quota_value" in sql:
            cur.fetchone = AsyncMock(return_value=quota_row)
        elif "quota_events" in sql and "SELECT 1" in sql:
            cur.fetchone = AsyncMock(return_value=cooldown_row)
        elif "platform_admin" in sql:
            cur.fetchall = AsyncMock(return_value=[("jl@example.com", "JL Admin")])
        elif "tenant_memberships" in sql and "msp_tenant_id" not in sql:
            cur.fetchall = AsyncMock(return_value=[("admin@tenant.com", "Tenant Admin")])
        elif "msp_tenant_id" in sql:
            cur.fetchall = AsyncMock(return_value=[])
        else:
            cur.fetchone = AsyncMock(return_value=None)
            cur.fetchall = AsyncMock(return_value=[])
        return cur

    conn.execute = _execute
    conn.commit = AsyncMock()
    return conn


# ---------------------------------------------------------------------------
# check_quota — gate logic
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_check_quota_no_plan_allows():
    """No matching quota row → pass (unlimited)."""
    conn = _make_conn(quota_row=None)
    await check_quota(conn, "t1", "max_devices", current_count=999)


@pytest.mark.asyncio
async def test_check_quota_unlimited_flag_allows():
    """quota_value = -1 → pass (unlimited)."""
    conn = _make_conn(quota_row=(-1,))
    await check_quota(conn, "t1", "max_devices", current_count=999)


@pytest.mark.asyncio
async def test_check_quota_under_limit_allows():
    """current_count < limit → pass."""
    conn = _make_conn(quota_row=(10,))
    await check_quota(conn, "t1", "max_devices", current_count=9)


@pytest.mark.asyncio
async def test_check_quota_at_limit_blocks():
    """current_count == limit → 402."""
    from fastapi import HTTPException
    conn = _make_conn(quota_row=(10,))
    with patch("shared.quota.asyncio.create_task"):
        with pytest.raises(HTTPException) as exc_info:
            await check_quota(conn, "t1", "max_devices", current_count=10)
    assert exc_info.value.status_code == 402
    detail = exc_info.value.detail
    assert detail["code"] == "quota_exceeded"
    assert detail["quota_key"] == "max_devices"
    assert detail["limit"] == 10
    assert detail["current"] == 10


@pytest.mark.asyncio
async def test_check_quota_over_limit_blocks():
    """current_count > limit → 402."""
    from fastapi import HTTPException
    conn = _make_conn(quota_row=(5,))
    with patch("shared.quota.asyncio.create_task"):
        with pytest.raises(HTTPException) as exc_info:
            await check_quota(conn, "t1", "max_devices", current_count=6)
    assert exc_info.value.status_code == 402


@pytest.mark.asyncio
async def test_check_quota_fires_background_task():
    """Exceeding the limit creates a background task."""
    conn = _make_conn(quota_row=(3,))
    with patch("shared.quota.asyncio.create_task") as mock_create_task:
        from fastapi import HTTPException
        with pytest.raises(HTTPException):
            await check_quota(conn, "t1", "max_users", current_count=3)
        mock_create_task.assert_called_once()


# ---------------------------------------------------------------------------
# _record_and_notify — cooldown
# ---------------------------------------------------------------------------

@pytest.mark.asyncio
async def test_notify_sends_when_no_prior_notification():
    """No recent notification → emails sent to JL + tenant admin."""
    with (
        patch("shared.quota.db_connection") as mock_db,
        patch("shared.quota.record_audit_event", new_callable=AsyncMock),
        patch("shared.quota._send_quota_email", new_callable=AsyncMock) as mock_send,
    ):
        conn = _make_conn(cooldown_row=None)
        mock_db.return_value.__aenter__ = AsyncMock(return_value=conn)
        mock_db.return_value.__aexit__ = AsyncMock(return_value=False)

        await _record_and_notify("t1", "max_devices", 10, 10)

    # jl@example.com and admin@tenant.com (from _make_conn)
    emails_sent = {call.args[0] for call in mock_send.call_args_list}
    assert "jl@example.com" in emails_sent
    assert "admin@tenant.com" in emails_sent


@pytest.mark.asyncio
async def test_notify_suppressed_within_cooldown():
    """Recent notification present → no email sent, early return."""
    with (
        patch("shared.quota.db_connection") as mock_db,
        patch("shared.quota.record_audit_event", new_callable=AsyncMock),
        patch("shared.quota._send_quota_email", new_callable=AsyncMock) as mock_send,
    ):
        # cooldown_row = (1,) means a recent notification exists
        conn = _make_conn(cooldown_row=(1,))
        mock_db.return_value.__aenter__ = AsyncMock(return_value=conn)
        mock_db.return_value.__aexit__ = AsyncMock(return_value=False)

        await _record_and_notify("t1", "max_devices", 10, 10)

    mock_send.assert_not_called()


@pytest.mark.asyncio
async def test_notify_deduplicates_emails_across_groups():
    """Same email in multiple groups → sent only once."""

    async def _execute(sql, params=()):
        cur = AsyncMock()
        if "quota_value" in sql:
            cur.fetchone = AsyncMock(return_value=None)
        elif "SELECT 1" in sql:
            cur.fetchone = AsyncMock(return_value=None)
        elif "platform_admin" in sql:
            # JL admin appears in platform and also as tenant admin
            cur.fetchall = AsyncMock(return_value=[("shared@example.com", "Shared")])
        elif "msp_tenant_id" in sql:
            cur.fetchall = AsyncMock(return_value=[])
        elif "tenant_memberships" in sql:
            cur.fetchall = AsyncMock(return_value=[("shared@example.com", "Shared")])
        else:
            cur.fetchone = AsyncMock(return_value=None)
            cur.fetchall = AsyncMock(return_value=[])
        return cur

    conn = AsyncMock()
    conn.execute = _execute
    conn.commit = AsyncMock()

    with (
        patch("shared.quota.db_connection") as mock_db,
        patch("shared.quota.record_audit_event", new_callable=AsyncMock),
        patch("shared.quota._send_quota_email", new_callable=AsyncMock) as mock_send,
    ):
        mock_db.return_value.__aenter__ = AsyncMock(return_value=conn)
        mock_db.return_value.__aexit__ = AsyncMock(return_value=False)

        await _record_and_notify("t1", "max_devices", 5, 5)

    # shared@example.com appears in both groups but email sent only once
    emails_sent = [call.args[0] for call in mock_send.call_args_list]
    assert emails_sent.count("shared@example.com") == 1


@pytest.mark.asyncio
async def test_notify_survives_email_failure():
    """Email send failure does not propagate — task completes without raising."""
    from providers.email import EmailError

    with (
        patch("shared.quota.db_connection") as mock_db,
        patch("shared.quota.record_audit_event", new_callable=AsyncMock),
        patch("shared.quota._send_quota_email", side_effect=EmailError("smtp down")),
    ):
        conn = _make_conn(cooldown_row=None)
        mock_db.return_value.__aenter__ = AsyncMock(return_value=conn)
        mock_db.return_value.__aexit__ = AsyncMock(return_value=False)

        # Must not raise
        await _record_and_notify("t1", "max_devices", 10, 10)


def test_cooldown_constant():
    """Cooldown is 1 hour — documented contract."""
    assert _NOTIFICATION_COOLDOWN_HOURS == 1
