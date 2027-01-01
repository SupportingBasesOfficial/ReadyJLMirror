"""Data retention worker unit tests — no database required.

Covers:
- _get_retention_map returns tenant→days mapping
- _process_pending skips tenants within throttle window
- _process_pending calls purge for due tenants and returns row count
- exceptions in one tenant do not affect others
"""

from __future__ import annotations

from unittest.mock import MagicMock


from workers import data_retention
from workers.data_retention import _process_pending


def _make_conn(retention_rows=None, purge_audit=5, purge_automation=3):
    """Return a mock psycopg Connection."""
    conn = MagicMock()

    # Cursor returned by conn.execute() for _get_retention_map
    map_cur = MagicMock()
    map_cur.fetchall.return_value = retention_rows or []

    # Cursor returned for the SECURITY DEFINER function call
    audit_cur = MagicMock()
    audit_cur.fetchone.return_value = (purge_audit,)

    # Context-manager cursor for automation_run DELETE
    auto_cur = MagicMock()
    auto_cur.__enter__ = MagicMock(return_value=auto_cur)
    auto_cur.__exit__ = MagicMock(return_value=False)
    auto_cur.rowcount = purge_automation

    conn.cursor.return_value = auto_cur

    # Side-effect: first execute() → map cursor, second → audit cursor
    conn.execute.side_effect = [map_cur, audit_cur]

    return conn


def test_get_retention_map_empty():
    conn = MagicMock()
    cur = MagicMock()
    cur.fetchall.return_value = []
    conn.execute.return_value = cur

    from workers.data_retention import _get_retention_map
    result = _get_retention_map(conn)
    assert result == {}


def test_get_retention_map_returns_mapping():
    conn = MagicMock()
    cur = MagicMock()
    cur.fetchall.return_value = [("tenant:a", 30), ("tenant:b", 90)]
    conn.execute.return_value = cur

    from workers.data_retention import _get_retention_map
    result = _get_retention_map(conn)
    assert result == {"tenant:a": 30, "tenant:b": 90}


def test_process_pending_skips_within_throttle():
    import time
    tid = "tenant:throttle-test"

    # Simulate already-ran recently
    data_retention._last_run[tid] = time.time()

    conn = MagicMock()
    cur = MagicMock()
    cur.fetchall.return_value = [(tid, 30)]
    conn.execute.return_value = cur

    result = _process_pending(conn)

    assert result == 0
    # Should have called execute once for the map query, then rollback
    conn.rollback.assert_called()

    # Cleanup
    del data_retention._last_run[tid]


def test_process_pending_purges_due_tenant():
    tid = "tenant:due-for-purge"

    # Ensure this tenant is not throttled
    data_retention._last_run.pop(tid, None)

    # Map query cursor
    map_cur = MagicMock()
    map_cur.fetchall.return_value = [(tid, 30)]

    # Audit purge cursor
    audit_cur = MagicMock()
    audit_cur.fetchone.return_value = (7,)

    # Automation DELETE cursor (context manager)
    auto_cur = MagicMock()
    auto_cur.__enter__ = MagicMock(return_value=auto_cur)
    auto_cur.__exit__ = MagicMock(return_value=False)
    auto_cur.rowcount = 3

    conn = MagicMock()
    conn.execute.side_effect = [map_cur, audit_cur, MagicMock()]
    conn.cursor.return_value = auto_cur

    result = _process_pending(conn)

    assert result == 10  # 7 audit + 3 automation
    sql, params = conn.execute.call_args_list[-1].args
    assert "INSERT INTO audit.audit_event" in sql
    assert params[0] == tid
    assert "data_retention.purge.executed" in params
    conn.commit.assert_called()
    assert tid in data_retention._last_run

    # Cleanup
    del data_retention._last_run[tid]


def test_process_pending_handles_map_query_failure():
    conn = MagicMock()
    conn.execute.side_effect = Exception("DB connection lost")

    result = _process_pending(conn)

    assert result == 0
    conn.rollback.assert_called()


def test_process_pending_isolates_per_tenant_failure():
    """A failure on tenant A should not prevent tenant B from being purged."""
    tid_a = "tenant:fail-a"
    tid_b = "tenant:ok-b"

    data_retention._last_run.pop(tid_a, None)
    data_retention._last_run.pop(tid_b, None)

    map_cur = MagicMock()
    map_cur.fetchall.return_value = [(tid_a, 30), (tid_b, 30)]

    # First purge call (tid_a audit) raises; second (tid_b audit) succeeds
    audit_cur_ok = MagicMock()
    audit_cur_ok.fetchone.return_value = (2,)

    conn = MagicMock()
    conn.execute.side_effect = [
        map_cur,                        # _get_retention_map
        Exception("simulated failure"), # _purge_tenant tid_a audit call
        audit_cur_ok,                   # _purge_tenant tid_b audit call
        MagicMock(),                    # tid_b audit event insert
    ]

    auto_cur = MagicMock()
    auto_cur.__enter__ = MagicMock(return_value=auto_cur)
    auto_cur.__exit__ = MagicMock(return_value=False)
    auto_cur.rowcount = 1
    conn.cursor.return_value = auto_cur

    result = _process_pending(conn)

    # tid_b succeeded (2 audit + 1 automation = 3)
    assert result == 3
    assert tid_b in data_retention._last_run

    # Cleanup
    data_retention._last_run.pop(tid_a, None)
    data_retention._last_run.pop(tid_b, None)
