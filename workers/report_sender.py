"""G33 Scheduled Reports worker.

_process_pending(conn) is called on every tick by run_all.py.
Picks up due report schedules, generates a text/HTML summary from DB,
and sends via the email adapter (SMTP or dev-log if SMTP_HOST unset).
"""

from __future__ import annotations

import json
import logging
import secrets
import smtplib
from datetime import datetime, timedelta, timezone
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import psycopg
from croniter import croniter

from shared.audit import record_audit_event_sync
from shared.smtp_crypto import decrypt_password


logger = logging.getLogger(__name__)


def _audit_delivery(conn: psycopg.Connection, tenant_id: str,
                    delivery_id: str, template_id: str, report_type: str,
                    outcome: str) -> None:
    record_audit_event_sync(
        conn, tenant_id,
        action=f"report.delivery.{outcome}",
        actor_kind="worker",
        actor_id="report_sender",
        subject_type="report_delivery",
        subject_id=delivery_id,
        detail={"template_id": str(template_id), "report_type": report_type},
    )

# ---------------------------------------------------------------------------
# Data collection helpers
# ---------------------------------------------------------------------------

def _collect_alert_summary(conn: psycopg.Connection,
                            tenant_id: str,
                            period_start: datetime,
                            period_end: datetime) -> tuple[list[dict], int]:
    cur = conn.execute(
        """
        SELECT severity, COUNT(*) AS cnt,
               COUNT(*) FILTER (WHERE lifecycle_state IN ('resolved', 'closed')) AS resolved
          FROM alerting.alert
         WHERE tenant_id = %s
           AND opened_at >= %s AND opened_at < %s
         GROUP BY severity
         ORDER BY cnt DESC
        """,
        (tenant_id, period_start, period_end),
    )
    rows = [{"severity": r[0], "count": r[1], "resolved": r[2]}
            for r in cur.fetchall()]
    total = sum(r["count"] for r in rows)
    return rows, total


def _collect_sla_summary(conn: psycopg.Connection,
                          tenant_id: str,
                          period_start: datetime,
                          period_end: datetime) -> tuple[list[dict], int]:
    cur = conn.execute(
        """
        SELECT breach_type, COUNT(*) AS cnt
          FROM g1.sla_breach
         WHERE tenant_id = %s
           AND breached_at >= %s AND breached_at < %s
         GROUP BY breach_type
        """,
        (tenant_id, period_start, period_end),
    )
    rows = [{"breach_type": r[0], "count": r[1]} for r in cur.fetchall()]
    total = sum(r["count"] for r in rows)
    return rows, total


def _collect_incident_summary(conn: psycopg.Connection,
                               tenant_id: str,
                               period_start: datetime,
                               period_end: datetime) -> tuple[list[dict], int]:
    cur = conn.execute(
        """
        SELECT state, COUNT(*) AS cnt
          FROM itsm.incident
         WHERE tenant_id = %s
           AND created_at >= %s AND created_at < %s
         GROUP BY state
        """,
        (tenant_id, period_start, period_end),
    )
    rows = [{"state": r[0], "count": r[1]} for r in cur.fetchall()]
    total = sum(r["count"] for r in rows)
    return rows, total


def _collect_inventory_report(conn: psycopg.Connection,
                               tenant_id: str,
                               _period_start: datetime,
                               _period_end: datetime) -> tuple[list[dict], int]:
    cur = conn.execute(
        """
        SELECT monitoring_resource_id, display_name, scope_state,
               presence_state, last_observed_at::text
          FROM monitoring.monitoring_resource
         WHERE tenant_id = %s
           AND presence_state = 'present'
         ORDER BY display_name
        """,
        (tenant_id,),
    )
    rows = [{"resource_id": r[0], "display_name": r[1], "scope_state": r[2],
             "presence_state": r[3], "last_observed_at": r[4]}
            for r in cur.fetchall()]
    return rows, len(rows)


def _collect_security_report(conn: psycopg.Connection,
                              tenant_id: str,
                              period_start: datetime,
                              period_end: datetime) -> tuple[list[dict], int]:
    cur = conn.execute(
        """
        SELECT f.finding_id::text, r.name, r.severity,
               f.status, f.detected_at::text, f.resolved_at::text
          FROM g1.security_finding f
          JOIN g1.security_rule r ON r.rule_id = f.rule_id
         WHERE f.tenant_id = %s
           AND f.detected_at >= %s AND f.detected_at < %s
         ORDER BY f.detected_at DESC
        """,
        (tenant_id, period_start, period_end),
    )
    rows = [{"finding_id": r[0], "rule_name": r[1], "severity": r[2],
             "status": r[3], "detected_at": r[4], "resolved_at": r[5]}
            for r in cur.fetchall()]
    open_count = sum(1 for r in rows if r["status"] == "open")
    return rows, open_count


def _collect_synthetic_report(conn: psycopg.Connection,
                               tenant_id: str,
                               period_start: datetime,
                               period_end: datetime) -> tuple[list[dict], int]:
    cur = conn.execute(
        """
        SELECT c.check_id, c.name, c.url,
               COUNT(r.result_id)                                             AS total_checks,
               COUNT(r.result_id) FILTER (WHERE r.ok = true)                 AS ok_checks,
               ROUND(100.0 * COUNT(r.result_id) FILTER (WHERE r.ok = true)
                     / NULLIF(COUNT(r.result_id), 0), 2)                     AS uptime_pct,
               ROUND(AVG(r.response_ms) FILTER (WHERE r.ok = true))          AS avg_ms
          FROM monitoring.synthetic_check c
          LEFT JOIN monitoring.synthetic_result r
            ON r.check_id = c.check_id
           AND r.checked_at >= %s AND r.checked_at < %s
         WHERE c.tenant_id = %s
           AND c.enabled = true
         GROUP BY c.check_id, c.name, c.url
         ORDER BY uptime_pct NULLS LAST
        """,
        (period_start, period_end, tenant_id),
    )
    rows = [{"check_id": r[0], "name": r[1], "url": r[2],
             "total_checks": r[3], "ok_checks": r[4],
             "uptime_pct": float(r[5]) if r[5] is not None else None,
             "avg_ms": int(r[6]) if r[6] is not None else None}
            for r in cur.fetchall()]
    degraded = sum(1 for r in rows if r["uptime_pct"] is not None and r["uptime_pct"] < 100)
    return rows, degraded


def _collect_capacity_report(conn: psycopg.Connection,
                              tenant_id: str,
                              period_start: datetime,
                              period_end: datetime) -> tuple[list[dict], int]:
    cur = conn.execute(
        """
        SELECT resource_id, metric_key,
               ROUND(AVG(value)::numeric, 2) AS avg_val,
               ROUND(MAX(value)::numeric, 2) AS max_val,
               COUNT(*) AS samples
          FROM monitoring.capacity_metric
         WHERE tenant_id = %s
           AND recorded_at >= %s AND recorded_at < %s
         GROUP BY resource_id, metric_key
         ORDER BY max_val DESC NULLS LAST
         LIMIT 100
        """,
        (tenant_id, period_start, period_end),
    )
    rows = [{"resource_id": r[0], "metric_key": r[1],
             "avg_val": float(r[2]) if r[2] is not None else None,
             "max_val": float(r[3]) if r[3] is not None else None,
             "samples": r[4]}
            for r in cur.fetchall()]
    over_threshold = sum(1 for r in rows
                         if r["max_val"] is not None and r["max_val"] >= 90)
    return rows, over_threshold


def _collect_patch_report(conn: psycopg.Connection,
                           tenant_id: str,
                           period_start: datetime,
                           period_end: datetime) -> tuple[list[dict], int]:
    cur = conn.execute(
        """
        SELECT p.patch_id, p.host_id, p.package_name, p.severity,
               p.state, p.detected_at::text, p.applied_at::text
          FROM monitoring.patch p
         WHERE p.tenant_id = %s
           AND p.detected_at >= %s AND p.detected_at < %s
         ORDER BY p.severity, p.detected_at DESC
         LIMIT 200
        """,
        (tenant_id, period_start, period_end),
    )
    rows = [{"patch_id": r[0], "host_id": r[1], "package_name": r[2],
             "severity": r[3], "state": r[4],
             "detected_at": r[5], "applied_at": r[6]}
            for r in cur.fetchall()]
    pending = sum(1 for r in rows if r["state"] not in ("applied", "dismissed"))
    return rows, pending


def _collect_audit_summary(conn: psycopg.Connection,
                            tenant_id: str,
                            period_start: datetime,
                            period_end: datetime) -> tuple[list[dict], int]:
    cur = conn.execute(
        """
        SELECT split_part(action, '.', 1) AS category,
               COUNT(*) AS cnt
          FROM audit.audit_event
         WHERE tenant_id = %s
           AND occurred_at >= %s AND occurred_at < %s
         GROUP BY category
         ORDER BY cnt DESC
        """,
        (tenant_id, period_start, period_end),
    )
    rows = [{"category": r[0], "count": r[1]} for r in cur.fetchall()]
    total = sum(r["count"] for r in rows)
    return rows, total


def _collect_uptime_report(conn: psycopg.Connection,
                            tenant_id: str,
                            period_start: datetime,
                            period_end: datetime) -> tuple[list[dict], int]:
    cur = conn.execute(
        """
        SELECT c.check_id, c.name, c.url,
               ROUND(100.0 * COUNT(r.result_id) FILTER (WHERE r.ok = true)
                     / NULLIF(COUNT(r.result_id), 0), 2)  AS uptime_pct,
               MAX(r.checked_at)::text                     AS last_checked_at,
               c.last_status_code
          FROM monitoring.synthetic_check c
          LEFT JOIN monitoring.synthetic_result r
            ON r.check_id = c.check_id
           AND r.checked_at >= %s AND r.checked_at < %s
         WHERE c.tenant_id = %s
         GROUP BY c.check_id, c.name, c.url, c.last_status_code
         ORDER BY uptime_pct NULLS LAST, c.name
        """,
        (period_start, period_end, tenant_id),
    )
    rows = [{"check_id": r[0], "name": r[1], "url": r[2],
             "uptime_pct": float(r[3]) if r[3] is not None else None,
             "last_checked_at": r[4], "last_status_code": r[5]}
            for r in cur.fetchall()]
    below_sla = sum(1 for r in rows if r["uptime_pct"] is not None and r["uptime_pct"] < 99.9)
    return rows, below_sla


# ---------------------------------------------------------------------------
# Email rendering
# ---------------------------------------------------------------------------

def _build_email(report_type: str, name: str, tenant_id: str,
                 period_start: datetime, period_end: datetime,
                 rows: list[dict], total: int) -> tuple[str, str, str]:
    """Returns (subject, text_body, html_body)."""
    period = (f"{period_start.strftime('%Y-%m-%d %H:%M')} — "
              f"{period_end.strftime('%Y-%m-%d %H:%M')} UTC")

    type_labels = {
        "alert_summary":    "Alert Summary",
        "sla_summary":      "SLA Breach Summary",
        "incident_summary": "Incident Summary",
        "inventory_report": "Inventory Report",
        "security_report":  "Security Findings Report",
        "synthetic_report": "Synthetic Monitoring Report",
        "uptime_report":    "Uptime Report",
        "capacity_report":  "Capacity Report",
        "patch_report":     "Patch Status Report",
        "audit_summary":    "Audit Summary",
    }
    label = type_labels.get(report_type, report_type.replace("_", " ").title())
    subject = f"[JLMirror] {label} — {name}"

    if report_type == "alert_summary":
        lines = [f"  {r['severity']:12s}: {r['count']:4d} alerts "
                 f"({r['resolved']} resolved)"
                 for r in rows]
        detail = "\n".join(lines) if lines else "  No alerts in this period."
        text = (f"Report: {label}\n"
                f"Tenant: {tenant_id}\n"
                f"Period: {period}\n\n"
                f"Total alerts: {total}\n\n"
                f"{detail}\n")
    elif report_type == "sla_summary":
        lines = [f"  {r['breach_type']:10s}: {r['count']:4d} breaches"
                 for r in rows]
        detail = "\n".join(lines) if lines else "  No SLA breaches in this period."
        text = (f"Report: {label}\n"
                f"Tenant: {tenant_id}\n"
                f"Period: {period}\n\n"
                f"Total breaches: {total}\n\n"
                f"{detail}\n")
    elif report_type == "inventory_report":
        lines = [f"  {r['display_name']:40s}  {r['scope_state']:12s}  {r['last_observed_at']}"
                 for r in rows]
        detail = "\n".join(lines) if lines else "  No hosts in inventory."
        text = (f"Report: {label}\n"
                f"Tenant: {tenant_id}\n\n"
                f"Total present hosts: {total}\n\n"
                f"{'Host':40s}  {'Scope':12s}  Last Observed\n"
                f"{'-'*70}\n"
                f"{detail}\n")
    elif report_type == "security_report":
        lines = [f"  [{r['severity'].upper():8s}] {r['rule_name']:30s}  {r['status']:15s}  {r['detected_at']}"
                 for r in rows]
        detail = "\n".join(lines) if lines else "  No security findings in this period."
        text = (f"Report: {label}\n"
                f"Tenant: {tenant_id}\n"
                f"Period: {period}\n\n"
                f"Open findings: {total}\n\n"
                f"{'Severity':10s}  {'Rule':30s}  {'Status':15s}  Detected\n"
                f"{'-'*80}\n"
                f"{detail}\n")
    elif report_type == "synthetic_report":
        lines = [f"  {r['name']:30s}  {str(r['uptime_pct'] or 'N/A'):8s}%  "
                 f"{r['ok_checks']}/{r['total_checks']} ok  "
                 f"{str(r['avg_ms'] or '-'):6s} ms avg"
                 for r in rows]
        detail = "\n".join(lines) if lines else "  No synthetic checks configured."
        text = (f"Report: {label}\n"
                f"Tenant: {tenant_id}\n"
                f"Period: {period}\n\n"
                f"Checks below 100% uptime: {total}\n\n"
                f"{'Check':30s}  {'Uptime':9s}  {'OK/Total':12s}  Avg ms\n"
                f"{'-'*70}\n"
                f"{detail}\n")
    elif report_type == "uptime_report":
        lines = [f"  {r['name']:30s}  {str(r['uptime_pct'] or 'N/A'):7s}%  "
                 f"HTTP {r['last_status_code'] or '-':3s}  {r['last_checked_at'] or '-'}"
                 for r in rows]
        detail = "\n".join(lines) if lines else "  No synthetic checks configured."
        text = (f"Report: {label}\n"
                f"Tenant: {tenant_id}\n"
                f"Period: {period}\n\n"
                f"Checks below 99.9% SLA: {total}\n\n"
                f"{'Check':30s}  {'Uptime':8s}  Status  Last Checked\n"
                f"{'-'*75}\n"
                f"{detail}\n")
    elif report_type == "capacity_report":
        lines = [f"  {r['resource_id']:30s}  {r['metric_key']:20s}  "
                 f"avg {str(r['avg_val'] or 'N/A'):7s}  max {str(r['max_val'] or 'N/A'):7s}"
                 for r in rows]
        detail = "\n".join(lines) if lines else "  No capacity data in this period."
        text = (f"Report: {label}\n"
                f"Tenant: {tenant_id}\n"
                f"Period: {period}\n\n"
                f"Resources above 90% threshold: {total}\n\n"
                f"{'Resource':30s}  {'Metric':20s}  Avg        Max\n"
                f"{'-'*80}\n"
                f"{detail}\n")
    elif report_type == "patch_report":
        lines = [f"  [{r['severity'] or 'unknown':8s}] {r['package_name']:30s}  "
                 f"{r['state']:12s}  {r['detected_at']}"
                 for r in rows]
        detail = "\n".join(lines) if lines else "  No patches detected in this period."
        text = (f"Report: {label}\n"
                f"Tenant: {tenant_id}\n"
                f"Period: {period}\n\n"
                f"Pending patches: {total}\n\n"
                f"{'Severity':10s}  {'Package':30s}  {'State':12s}  Detected\n"
                f"{'-'*80}\n"
                f"{detail}\n")
    elif report_type == "audit_summary":
        lines = [f"  {r['category']:20s}: {r['count']:6d} events"
                 for r in rows]
        detail = "\n".join(lines) if lines else "  No audit events in this period."
        text = (f"Report: {label}\n"
                f"Tenant: {tenant_id}\n"
                f"Period: {period}\n\n"
                f"Total audit events: {total}\n\n"
                f"{'Category':20s}  Events\n"
                f"{'-'*35}\n"
                f"{detail}\n")
    else:
        lines = [f"  {r['state']:14s}: {r['count']:4d}" for r in rows]
        detail = "\n".join(lines) if lines else "  No incidents in this period."
        text = (f"Report: {label}\n"
                f"Tenant: {tenant_id}\n"
                f"Period: {period}\n\n"
                f"Total incidents: {total}\n\n"
                f"{detail}\n")

    html = (f"<html><body><pre style='font-family:monospace'>"
            f"{text}</pre></body></html>")
    return subject, text, html


# ---------------------------------------------------------------------------
# SMTP config: prefer tenant settings, fall back to env vars
# ---------------------------------------------------------------------------

def _smtp_config(conn: psycopg.Connection, tenant_id: str) -> dict:
    import os
    try:
        cur = conn.execute(
            """
            SELECT smtp_host, smtp_port, smtp_user, smtp_password,
                   smtp_from_email, smtp_tls, smtp_password_encrypted
              FROM g1.tenant_settings
             WHERE tenant_id = %s
            """,
            (tenant_id,),
        )
        row = cur.fetchone()
        conn.rollback()
        if row and row[0]:
            host, port, user, pwd_stored, from_email, use_tls, pwd_enc = row
            pwd = decrypt_password(pwd_stored or "", bool(pwd_enc))
            return {
                "host":      host or "",
                "port":      int(port or 587),
                "user":      user or "",
                "password":  pwd,
                "from_addr": from_email or user or "noreply@jlmirror.com",
                "tls_mode":  "starttls" if use_tls else "plain",
            }
    except Exception:
        pass
    return {
        "host":      os.environ.get("SMTP_HOST", ""),
        "port":      int(os.environ.get("SMTP_PORT", "587")),
        "user":      os.environ.get("SMTP_USER", ""),
        "password":  os.environ.get("SMTP_PASSWORD", ""),
        "from_addr": os.environ.get("SMTP_FROM",
                                    os.environ.get("SMTP_USER", "noreply@jlmirror.com")),
        "tls_mode":  os.environ.get("SMTP_TLS", "starttls"),
    }


# ---------------------------------------------------------------------------
# SMTP send
# ---------------------------------------------------------------------------

def _send_email(smtp: dict, recipient: str, subject: str,
                text: str, html: str) -> None:
    host = smtp["host"]
    if not host:
        logger.info("DEV report → %s  subject=%s  (SMTP not configured)",
                    recipient, subject)
        return

    port      = smtp["port"]
    user      = smtp["user"]
    password  = smtp["password"]
    from_addr = smtp["from_addr"]
    tls_mode  = smtp["tls_mode"]

    msg = MIMEMultipart("alternative")
    msg["Subject"] = subject
    msg["From"] = from_addr
    msg["To"] = recipient
    msg.attach(MIMEText(text, "plain", "utf-8"))
    msg.attach(MIMEText(html, "html", "utf-8"))

    if tls_mode == "ssl":
        server = smtplib.SMTP_SSL(host, port, timeout=10)
    elif tls_mode == "starttls":
        server = smtplib.SMTP(host, port, timeout=10)
        server.starttls()
    else:
        logger.warning("SMTP_TLS=%r is not recognized; using plaintext SMTP", tls_mode)
        server = smtplib.SMTP(host, port, timeout=10)
    if user and password:
        server.login(user, password)
    server.sendmail(from_addr, [recipient], msg.as_string())
    server.quit()


# ---------------------------------------------------------------------------
# Worker entry
# ---------------------------------------------------------------------------

def _process_pending(conn: psycopg.Connection) -> int:
    processed = 0
    now = datetime.now(timezone.utc)

    cur = conn.execute(
        """
        SELECT s.report_schedule_id, s.tenant_id, s.template_id,
               s.interval_secs, s.cron_expression, s.timezone,
               t.name, t.report_type, t.delivery_email, t.enabled
          FROM g1.report_schedule s
          JOIN g1.report_template t ON t.template_id = s.template_id
         WHERE s.enabled = true
           AND s.next_send_at <= %s
         LIMIT 10
        """,
        (now,),
    )
    due = cur.fetchall()

    for (schedule_id, tenant_id, template_id, interval_secs,
         cron_expression, tz_name,
         name, report_type, recipient, tmpl_enabled) in due:

        if not tmpl_enabled:
            conn.execute(
                "UPDATE g1.report_schedule SET enabled=false "
                "WHERE report_schedule_id=%s",
                (schedule_id,))
            record_audit_event_sync(
                conn, tenant_id,
                action="report.schedule.disabled",
                actor_kind="worker",
                actor_id="report_sender",
                subject_type="report_schedule",
                subject_id=str(schedule_id),
                detail={"reason": "template_disabled"},
            )
            conn.commit()
            continue

        conn.execute(
            "SELECT set_config('jlmirror.tenant_id', %s, false)", (tenant_id,))

        period_end = now
        delivery_id = f"rdel:{secrets.token_urlsafe(16)}"

        if cron_expression:
            try:
                tz = ZoneInfo(tz_name or "UTC")
            except ZoneInfoNotFoundError:
                tz = timezone.utc
            now_local = now.astimezone(tz)
            cron = croniter(cron_expression, now_local)
            prev_local = cron.get_prev(datetime)
            next_local = cron.get_next(datetime)
            period_start = prev_local.astimezone(timezone.utc)
            next_send = next_local.astimezone(timezone.utc)
        else:
            period_start = now - timedelta(seconds=interval_secs)
            next_send = datetime.fromtimestamp(
                now.timestamp() + interval_secs, tz=timezone.utc)

        # Create delivery record
        conn.execute(
            """
            INSERT INTO g1.report_delivery
                (delivery_id, tenant_id, template_id, report_type, recipient,
                 outcome, period_start, period_end)
            VALUES (%s, %s, %s, %s, %s, 'pending', %s, %s)
            """,
            (delivery_id, tenant_id, template_id, report_type,
             recipient, period_start, period_end),
        )
        # Advance schedule
        conn.execute(
            "UPDATE g1.report_schedule SET last_sent_at=%s, next_send_at=%s "
            "WHERE report_schedule_id=%s",
            (now, next_send, schedule_id),
        )
        conn.commit()

        # Collect data
        try:
            if report_type == "alert_summary":
                rows, total = _collect_alert_summary(
                    conn, tenant_id, period_start, period_end)
            elif report_type == "sla_summary":
                rows, total = _collect_sla_summary(
                    conn, tenant_id, period_start, period_end)
            elif report_type == "inventory_report":
                rows, total = _collect_inventory_report(
                    conn, tenant_id, period_start, period_end)
            elif report_type == "security_report":
                rows, total = _collect_security_report(
                    conn, tenant_id, period_start, period_end)
            elif report_type == "synthetic_report":
                rows, total = _collect_synthetic_report(
                    conn, tenant_id, period_start, period_end)
            elif report_type == "uptime_report":
                rows, total = _collect_uptime_report(
                    conn, tenant_id, period_start, period_end)
            else:
                rows, total = _collect_incident_summary(
                    conn, tenant_id, period_start, period_end)

            subject, text, html = _build_email(
                report_type, name, tenant_id, period_start, period_end, rows, total)
            smtp = _smtp_config(conn, tenant_id)
            _send_email(smtp, recipient, subject, text, html)

            _output = json.dumps({
                "report_type": report_type,
                "period_start": period_start.isoformat(),
                "period_end": period_end.isoformat(),
                "row_count": total,
                "rows": rows,
            }, default=str)
            conn.execute(
                "UPDATE g1.report_delivery "
                "SET outcome='sent', row_count=%s, delivered_at=now(), "
                "    output_content=%s::jsonb "
                "WHERE delivery_id=%s",
                (total, _output, delivery_id),
            )
            _audit_delivery(conn, tenant_id, delivery_id, template_id,
                            report_type, "sent")
            conn.commit()
            logger.info("report sent: template=%s tenant=%s type=%s rows=%s",
                        name, tenant_id, report_type, total)
        except Exception as exc:
            conn.rollback()
            err = str(exc)[:512]
            try:
                conn.execute(
                    "UPDATE g1.report_delivery SET outcome='failed', error_detail=%s "
                    "WHERE delivery_id=%s",
                    (err, delivery_id),
                )
                _audit_delivery(conn, tenant_id, delivery_id, template_id,
                                report_type, "failed")
                conn.commit()
            except Exception:
                conn.rollback()
            logger.exception("report delivery %s failed", delivery_id)

        processed += 1

    # Second pass: pick up manually-triggered pending deliveries.
    # These are rows inserted directly into report_delivery (e.g. via API
    # or manual trigger) that the schedule loop never created.
    cur = conn.execute(
        """
        SELECT d.delivery_id, d.tenant_id, d.template_id, d.report_type,
               d.recipient, d.period_start, d.period_end,
               t.name, t.enabled
          FROM g1.report_delivery d
          JOIN g1.report_template t ON t.template_id = d.template_id
         WHERE d.outcome = 'pending'
         LIMIT 10
        """,
    )
    pending_manual = cur.fetchall()

    for (delivery_id, tenant_id, template_id, report_type,
         recipient, period_start, period_end, name, tmpl_enabled) in pending_manual:

        if not tmpl_enabled:
            conn.execute(
                "UPDATE g1.report_delivery SET outcome='failed', "
                "error_detail='template disabled' WHERE delivery_id=%s",
                (delivery_id,),
            )
            _audit_delivery(conn, tenant_id, delivery_id, template_id,
                            report_type, "failed")
            conn.commit()
            processed += 1
            continue

        conn.execute(
            "SELECT set_config('jlmirror.tenant_id', %s, false)", (tenant_id,))

        try:
            if report_type == "alert_summary":
                rows, total = _collect_alert_summary(
                    conn, tenant_id, period_start, period_end)
            elif report_type == "sla_summary":
                rows, total = _collect_sla_summary(
                    conn, tenant_id, period_start, period_end)
            elif report_type == "inventory_report":
                rows, total = _collect_inventory_report(
                    conn, tenant_id, period_start, period_end)
            elif report_type == "security_report":
                rows, total = _collect_security_report(
                    conn, tenant_id, period_start, period_end)
            elif report_type == "synthetic_report":
                rows, total = _collect_synthetic_report(
                    conn, tenant_id, period_start, period_end)
            elif report_type == "uptime_report":
                rows, total = _collect_uptime_report(
                    conn, tenant_id, period_start, period_end)
            elif report_type == "capacity_report":
                rows, total = _collect_capacity_report(
                    conn, tenant_id, period_start, period_end)
            elif report_type == "patch_report":
                rows, total = _collect_patch_report(
                    conn, tenant_id, period_start, period_end)
            elif report_type == "audit_summary":
                rows, total = _collect_audit_summary(
                    conn, tenant_id, period_start, period_end)
            else:
                rows, total = _collect_incident_summary(
                    conn, tenant_id, period_start, period_end)

            subject, text, html = _build_email(
                report_type, name, tenant_id, period_start, period_end, rows, total)
            smtp = _smtp_config(conn, tenant_id)
            _send_email(smtp, recipient, subject, text, html)

            _output = json.dumps({
                "report_type": report_type,
                "period_start": period_start.isoformat(),
                "period_end": period_end.isoformat(),
                "row_count": total,
                "rows": rows,
            }, default=str)
            conn.execute(
                "UPDATE g1.report_delivery "
                "SET outcome='sent', row_count=%s, delivered_at=now(), "
                "    output_content=%s::jsonb "
                "WHERE delivery_id=%s",
                (total, _output, delivery_id),
            )
            _audit_delivery(conn, tenant_id, delivery_id, template_id,
                            report_type, "sent")
            conn.commit()
            logger.info("manual report sent: template=%s tenant=%s type=%s rows=%s",
                        name, tenant_id, report_type, total)
        except Exception as exc:
            conn.rollback()
            err = str(exc)[:512]
            try:
                conn.execute(
                    "UPDATE g1.report_delivery SET outcome='failed', error_detail=%s "
                    "WHERE delivery_id=%s",
                    (err, delivery_id),
                )
                _audit_delivery(conn, tenant_id, delivery_id, template_id,
                                report_type, "failed")
                conn.commit()
            except Exception:
                conn.rollback()
            logger.exception("manual report delivery %s failed", delivery_id)

        processed += 1

    return processed
