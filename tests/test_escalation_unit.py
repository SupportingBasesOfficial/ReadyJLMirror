"""Escalation steps must be durable and must not leak SET LOCAL ROLE.

The fake connection models psycopg's transaction rules: any statement on an
idle connection opens a transaction, transaction() inside one is only a
savepoint, and SET LOCAL lasts until the outer transaction ends.
"""

from __future__ import annotations

from contextlib import contextmanager
from unittest.mock import MagicMock

import pytest

from workers import escalation


class _FakeConn:
    def __init__(self, snoozed=False):
        self.snoozed = snoozed
        self.in_transaction = False
        self.pending: list[str] = []
        self.committed: list[str] = []
        self.role = None

    def execute(self, sql, params=()):
        self.in_transaction = True
        cur = MagicMock()
        cur.fetchone.return_value = None
        if "g21_is_snoozed" in sql:
            cur.fetchone.return_value = (self.snoozed,)
        elif "SET LOCAL ROLE" in sql:
            self.role = sql.split()[-1]
        elif "INSERT" in sql or "g23_advance_step" in sql:
            self.pending.append(sql)
        return cur

    def _end(self):
        self.pending = []
        self.in_transaction = False
        self.role = None

    def commit(self):
        self.committed += self.pending
        self._end()

    def rollback(self):
        self._end()

    @contextmanager
    def transaction(self):
        outer = not self.in_transaction
        self.in_transaction = True
        yield
        if outer:
            self.commit()


def _row(channel):
    return {"alert_id": "alert_1", "channel_class": channel,
            "destination_ref": "dest", "payload_ref": "p",
            "current_step": 1}


@pytest.mark.parametrize(
    "channel", ["slack@1", "whatsapp_business@1", "email_smtp@1"])
def test_fired_step_is_committed_and_role_does_not_leak(monkeypatch, channel):
    monkeypatch.setattr(escalation, "_dispatch_slack", lambda *a: None)
    monkeypatch.setattr(escalation, "_dispatch_email", lambda *a: None)
    conn = _FakeConn()

    escalation._fire_step(conn, "tenant:a", _row(channel))
    conn.rollback()  # what the next due-query does

    assert any("g23_advance_step" in s for s in conn.committed)
    assert any("notification_intent" in s for s in conn.committed)
    assert conn.role is None
    assert not conn.in_transaction


def test_snoozed_alert_writes_nothing():
    conn = _FakeConn(snoozed=True)

    escalation._fire_step(conn, "tenant:a", _row("slack@1"))

    assert conn.committed == []
    assert not conn.in_transaction
