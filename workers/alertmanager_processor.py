"""F2-03: Alertmanager → alerting.alert processor.

Consumes g1.alertmanager_event rows that have not yet been processed
and promotes them into alerting.alert so they appear in the standard
alerts dashboard.

Mapping rules
─────────────
  alertmanager_event.fingerprint  → alert.source_subject_id
  alertmanager_event.source_id    → alert.policy_id (synthetic sentinel)
                                    alert.monitoring_source_id
                                    alert.alertmanager_source_id
  alertmanager_event.fingerprint  → alert.monitoring_resource_id
                                    alert.alertmanager_fingerprint
  alertmanager_event.severity     → source_evidence_summary.severity
  alertmanager_event.status=firing   → lifecycle_state='active'
  alertmanager_event.status=resolved → lifecycle_state='resolved'

Policy_id uses alertmanager source_id as a stable synthetic discriminant
so the unique-active-occurrence index on (tenant_id, policy_id,
source_kind, source_subject_id) WHERE lifecycle_state='active' works
correctly without a real alert_policy_version row.
Policy_version = 1 is a sentinel satisfying the NOT NULL constraint.
"""

from __future__ import annotations

import json
import logging
import secrets

from shared.audit import record_audit_event_sync

logger = logging.getLogger("workers.alertmanager_processor")

_BATCH = 100  # max events per tick


def _alert_id() -> str:
    return f"alert_{secrets.token_urlsafe(12)}"


def _tr_id() -> str:
    return f"tr_{secrets.token_urlsafe(12)}"


def _audit_alert(conn, tenant_id: str, alert_id: str, action: str,
                 source_id: str) -> None:
    record_audit_event_sync(
        conn, tenant_id,
        action=action,
        actor_kind="worker",
        actor_id="alertmanager_processor",
        subject_type="alert",
        subject_id=alert_id,
        detail={"alertmanager_source_id": str(source_id)},
    )


def _process_event(conn, ev: dict) -> str:
    """Process one alertmanager_event within the caller's transaction.

    Returns 'created' | 'resolved' | 'skipped'.
    Caller is responsible for SET LOCAL jlmirror.tenant_id before calling.
    """
    tenant_id   = ev["tenant_id"]
    source_id   = ev["source_id"]
    fingerprint = ev["fingerprint"]
    alert_name  = ev["alert_name"]
    severity    = ev["severity"]
    status      = ev["status"]   # 'firing' | 'resolved'
    labels      = ev["labels"]
    annotations = ev["annotations"]

    summary = json.dumps({
        "alert_name":   alert_name,
        "severity":     severity,
        "fingerprint":  fingerprint,
        "labels":       labels,
        "annotations":  annotations,
        "source_id":    source_id,
    })

    cur = conn.execute(
        """
        SELECT alert_id FROM alerting.alert
         WHERE tenant_id         = %s
           AND policy_id         = %s
           AND source_kind       = 'alertmanager'
           AND source_subject_id = %s
           AND lifecycle_state   = 'active'
        """,
        (tenant_id, source_id, fingerprint),
    )
    existing = cur.fetchone()

    if status == "firing":
        if existing is not None:
            conn.execute(
                """
                UPDATE g1.alertmanager_event
                   SET processed_at = now(), alert_id = %s
                 WHERE tenant_id = %s AND source_id = %s
                   AND fingerprint = %s AND processed_at IS NULL
                """,
                (existing[0], tenant_id, source_id, fingerprint),
            )
            conn.commit()
            return "skipped"

        new_alert_id = _alert_id()
        inserted = conn.execute(
            """
            INSERT INTO alerting.alert
                (tenant_id, alert_id, policy_id, policy_version,
                 source_kind, source_subject_id,
                 monitoring_source_id, monitoring_resource_id,
                 source_instance_generation,
                 source_occurrence_revision, current_source_revision,
                 lifecycle_state, source_evidence_summary,
                 alertmanager_source_id, alertmanager_fingerprint)
            VALUES (%s, %s, %s, 1,
                    'alertmanager', %s,
                    %s, %s,
                    'alertmanager',
                    1, 1,
                    'active', %s::jsonb,
                    %s, %s)
            ON CONFLICT (tenant_id, policy_id, source_kind, source_subject_id)
            WHERE lifecycle_state = 'active'
            DO NOTHING
            """,
            (
                tenant_id, new_alert_id, source_id,
                fingerprint,
                source_id, fingerprint,
                summary,
                source_id, fingerprint,
            ),
        )
        conn.execute(
            """
            INSERT INTO alerting.alert_transition
                (tenant_id, alert_transition_id, alert_id,
                 policy_id, policy_version,
                 from_lifecycle_state, to_lifecycle_state,
                 source_revision, source_evidence_summary)
            VALUES (%s, %s, %s,
                    %s, 1,
                    NULL, 'active',
                    1, %s::jsonb)
            ON CONFLICT DO NOTHING
            """,
            (tenant_id, _tr_id(), new_alert_id, source_id, summary),
        )
        conn.execute(
            """
            UPDATE g1.alertmanager_event
               SET processed_at = now(), alert_id = %s
             WHERE tenant_id = %s AND source_id = %s
               AND fingerprint = %s AND processed_at IS NULL
            """,
            (new_alert_id, tenant_id, source_id, fingerprint),
        )
        if inserted.rowcount == 1:
            _audit_alert(conn, tenant_id, new_alert_id,
                         "alerting.alert.opened", source_id)
        conn.commit()
        return "created"

    # status == 'resolved'
    if existing is None:
        conn.execute(
            """
            UPDATE g1.alertmanager_event
               SET processed_at = now()
             WHERE tenant_id = %s AND source_id = %s
               AND fingerprint = %s AND processed_at IS NULL
            """,
            (tenant_id, source_id, fingerprint),
        )
        conn.commit()
        return "skipped"

    alert_id = existing[0]
    conn.execute(
        """
        UPDATE alerting.alert
           SET lifecycle_state = 'resolved',
               resolved_at     = transaction_timestamp(),
               updated_at      = transaction_timestamp()
         WHERE tenant_id = %s AND alert_id = %s
        """,
        (tenant_id, alert_id),
    )
    conn.execute(
        """
        INSERT INTO alerting.alert_transition
            (tenant_id, alert_transition_id, alert_id,
             policy_id, policy_version,
             from_lifecycle_state, to_lifecycle_state,
             source_revision, source_evidence_summary)
        VALUES (%s, %s, %s,
                %s, 1,
                'active', 'resolved',
                1, %s::jsonb)
        ON CONFLICT DO NOTHING
        """,
        (tenant_id, _tr_id(), alert_id, source_id, summary),
    )
    conn.execute(
        """
        UPDATE g1.alertmanager_event
           SET processed_at = now(), alert_id = %s
         WHERE tenant_id = %s AND source_id = %s
           AND fingerprint = %s AND processed_at IS NULL
        """,
        (alert_id, tenant_id, source_id, fingerprint),
    )
    _audit_alert(conn, tenant_id, alert_id,
                 "alerting.alert.resolved", source_id)
    conn.commit()
    return "resolved"


def _process_pending(conn) -> int:
    """Process up to _BATCH unprocessed alertmanager events.

    Follows the same sync-connection contract as all other workers in
    run_all.py: receives a plain psycopg.Connection, returns total rows
    processed.
    """
    cur = conn.execute(
        """
        SELECT e.event_id, e.source_id, e.tenant_id, e.fingerprint,
               e.alert_name, e.severity, e.status,
               e.labels, e.annotations
          FROM g1.alertmanager_event e
          JOIN g1.alertmanager_source_config s
            ON s.source_id = e.source_id AND s.enabled = true
         WHERE e.processed_at IS NULL
         ORDER BY e.received_at
         LIMIT %s
        """,
        (_BATCH,),
    )
    keys = ("event_id", "source_id", "tenant_id", "fingerprint",
            "alert_name", "severity", "status", "labels", "annotations")
    rows = cur.fetchall()

    total = 0
    for row in rows:
        ev = dict(zip(keys, row))
        if isinstance(ev["labels"], str):
            ev["labels"] = json.loads(ev["labels"])
        if isinstance(ev["annotations"], str):
            ev["annotations"] = json.loads(ev["annotations"])

        try:
            # SET LOCAL is transaction-scoped; the SELECT above began a
            # transaction, so this GUC applies to all subsequent DML
            # inside _process_event until the commit() there ends it.
            conn.execute(
                "SELECT set_config('jlmirror.tenant_id', %s, true)", (ev["tenant_id"],))
            _process_event(conn, ev)
            total += 1
        except Exception:
            try:
                conn.rollback()
            except Exception:
                pass
            logger.exception(
                "alertmanager_processor: failed on event %s", ev["event_id"])

    return total
