"""Data retention purge worker — deletes records older than tenant's data_retention_days quota.

Runs at most once every _THROTTLE_SECS per tenant to avoid excessive load.
Purges: audit.audit_event (via SECURITY DEFINER function), g1.automation_run.
Immutable monitoring evidence tables (metric_observation, etc.) are intentionally skipped.
"""

from __future__ import annotations

import logging
import time

import psycopg

from shared.audit import record_audit_event_sync

logger = logging.getLogger("workers.data_retention")

_THROTTLE_SECS = 3600   # re-run per tenant at most once per hour
_BATCH_SIZE    = 1000   # max rows deleted per table per tick

_last_run: dict[str, float] = {}


def _get_retention_map(conn: psycopg.Connection) -> dict[str, int]:
    """Return {tenant_id: data_retention_days} for tenants with active contracts."""
    cur = conn.execute(
        """
        SELECT t.tenant_id, pq.quota_value::int
          FROM g1.tenants t
          JOIN g1.commercial_accounts ca ON ca.organization_id = t.organization_id
          JOIN g1.contracts c            ON c.account_id = ca.account_id
                                        AND c.state = 'active'
          JOIN g1.plan_quotas pq         ON pq.plan_id = c.plan_ref
                                        AND pq.quota_key = 'data_retention_days'
         WHERE pq.quota_value > 0
        """
    )
    return {row[0]: row[1] for row in cur.fetchall()}


def _purge_tenant(conn: psycopg.Connection, tenant_id: str, days: int) -> int:
    """Delete rows older than *days* for one tenant. Returns total rows deleted."""
    total = 0

    # Audit events — via SECURITY DEFINER function (DELETE revoked from app roles).
    cur = conn.execute(
        "SELECT g1.purge_expired_audit_events(%s, %s, %s)",
        (tenant_id, days, _BATCH_SIZE),
    )
    row = cur.fetchone()
    total += row[0] if row else 0

    # Automation run history — operational telemetry, DELETE granted to app roles.
    with conn.cursor() as cur2:
        cur2.execute(
            """
            WITH to_delete AS (
                SELECT run_id FROM g1.automation_run
                 WHERE tenant_id = %s
                   AND started_at < now() - make_interval(days => %s)
                 LIMIT %s
            )
            DELETE FROM g1.automation_run
             WHERE run_id IN (SELECT run_id FROM to_delete)
            """,
            (tenant_id, days, _BATCH_SIZE),
        )
        total += cur2.rowcount

    if total:
        record_audit_event_sync(
            conn, tenant_id,
            action="data_retention.purge.executed",
            actor_kind="worker",
            actor_id="data_retention",
            subject_type="tenant_data",
            subject_id=tenant_id,
            detail={"rows_deleted": total, "retention_days": days},
        )
    conn.commit()
    return total


def _process_pending(conn: psycopg.Connection) -> int:
    now = time.time()

    try:
        retention_map = _get_retention_map(conn)
        conn.rollback()
    except Exception:
        try:
            conn.rollback()
        except Exception:
            pass
        logger.exception("data_retention: failed to query retention map")
        return 0

    total = 0
    for tenant_id, days in retention_map.items():
        if now - _last_run.get(tenant_id, 0.0) < _THROTTLE_SECS:
            continue

        try:
            deleted = _purge_tenant(conn, tenant_id, days)
            _last_run[tenant_id] = now
            if deleted:
                logger.info(
                    "data_retention: tenant %s purged %d rows (retention=%dd)",
                    tenant_id[:12], deleted, days)
            total += deleted
        except Exception:
            try:
                conn.rollback()
            except Exception:
                pass
            logger.exception("data_retention: failed for tenant %s", tenant_id[:12])

    return total
