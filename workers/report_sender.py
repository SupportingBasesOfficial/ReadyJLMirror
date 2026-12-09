"""G33 Scheduled Reports worker.

_process_pending(conn) is called on every tick by run_all.py.
Picks up due report schedules, generates a text/HTML summary from DB,
and sends via the email adapter (SMTP or dev-log if SMTP_HOST unset).
"""

from __future__ import annotations

import logging
import secrets
import smtplib
from datetime import datetime, timedelta, timezone
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import psycopg
from croniter import croniter

from shared.smtp_crypto import decrypt_password


logger = logging.getLogger(__name__)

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
        "alert_summary": "Alert Summary",
        "sla_summary": "SLA Breach Summary",
        "incident_summary": "Incident Summary",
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
            else:
                rows, total = _collect_incident_summary(
                    conn, tenant_id, period_start, period_end)

            subject, text, html = _build_email(
                report_type, name, tenant_id, period_start, period_end, rows, total)
            smtp = _smtp_config(conn, tenant_id)
            _send_email(smtp, recipient, subject, text, html)

            conn.execute(
                "UPDATE g1.report_delivery "
                "SET outcome='sent', row_count=%s, delivered_at=now() "
                "WHERE delivery_id=%s",
                (total, delivery_id),
            )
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
            else:
                rows, total = _collect_incident_summary(
                    conn, tenant_id, period_start, period_end)

            subject, text, html = _build_email(
                report_type, name, tenant_id, period_start, period_end, rows, total)
            smtp = _smtp_config(conn, tenant_id)
            _send_email(smtp, recipient, subject, text, html)

            conn.execute(
                "UPDATE g1.report_delivery "
                "SET outcome='sent', row_count=%s, delivered_at=now() "
                "WHERE delivery_id=%s",
                (total, delivery_id),
            )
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
                conn.commit()
            except Exception:
                conn.rollback()
            logger.exception("manual report delivery %s failed", delivery_id)

        processed += 1

    return processed
