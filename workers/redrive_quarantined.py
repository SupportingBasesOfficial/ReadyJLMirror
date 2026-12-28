"""T2-4: Automatic redrive of quarantined outbox messages.

The outbox dispatcher quarantines a message after 5 consecutive publication
failures. Without intervention, quarantined messages sit forever and the
JLMirrorOutboxQuarantine Prometheus alert fires indefinitely.

This worker redrives quarantined messages (up to _MAX_REDRIVES total lifetime
redrives per message) so the dispatcher can retry them on the next tick.
It is a last-resort recovery path — repeated quarantines for the same message
indicate a poisoned payload or a broken downstream integration and should be
investigated even when the redrive succeeds.

Runs as part of the main worker tick (run_all.py). Processes at most
_BATCH_SIZE rows per tick to avoid stampeding an already-stressed downstream.
"""

from __future__ import annotations

import logging

import psycopg

from shared import telemetry
from shared.audit import record_audit_event_sync

logger = logging.getLogger("workers.redrive_quarantined")

_BATCH_SIZE = 10   # rows per tick — small to avoid flooding the downstream
_MAX_REDRIVES = 5  # must match the default in monitoring.redrive_outbox_message


def _process_pending(conn: psycopg.Connection) -> int:
    """Find quarantined outbox rows and redrive them. Returns count redriven."""
    cur = conn.execute(
        """
        SELECT tenant_id, record_id, message_id, correlation_id,
               attempt_count, redrive_count
          FROM monitoring.monitoring_outbox
         WHERE dispatch_state = 'quarantined'
           AND redrive_count < %s
         ORDER BY record_id
         LIMIT %s
        """,
        (_MAX_REDRIVES, _BATCH_SIZE),
    )
    rows = cur.fetchall()
    if not rows:
        conn.rollback()
        return 0

    redriven = 0
    for tenant_id, record_id, message_id, corr_id, attempts, redrive_count in rows:
        telemetry.correlation_id_var.set(corr_id or message_id)
        telemetry.tenant_id_var.set(tenant_id)
        try:
            cur = conn.execute(
                "SELECT monitoring.redrive_outbox_message(%s, %s, %s)",
                (tenant_id, record_id, _MAX_REDRIVES),
            )
            ok = cur.fetchone()[0]
            if ok:
                record_audit_event_sync(
                    conn, tenant_id,
                    action="monitoring.outbox.redriven",
                    actor_kind="worker",
                    actor_id="redrive_quarantined",
                    subject_type="outbox_message",
                    subject_id=str(record_id),
                    detail={"redrive_count": redrive_count + 1},
                )
                logger.warning(
                    "outbox %s/%s redriven (attempt_count was %s, "
                    "redrive_count now %s)",
                    tenant_id, record_id, attempts, redrive_count + 1,
                )
                redriven += 1
            else:
                # Row is not quarantined or already hit the redrive cap;
                # another worker may have redriven it concurrently.
                logger.debug(
                    "outbox %s/%s: redrive_outbox_message returned false "
                    "(already redriven or cap reached)",
                    tenant_id, record_id,
                )
        except Exception:
            logger.exception(
                "outbox %s/%s: redrive failed", tenant_id, record_id)
            conn.rollback()
            return redriven

    conn.commit()
    return redriven
