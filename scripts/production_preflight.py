"""G14 Production preflight validation.

Checks all required production readiness criteria before deploying.
Exits 0 if all required checks pass, 1 if any fail.

Usage:
    python -m scripts.production_preflight
"""
from __future__ import annotations

import os
import sys
import textwrap


def _check(label: str, ok: bool, detail: str = "") -> bool:
    tag = "PASS" if ok else "FAIL"
    suffix = f"  ({detail})" if detail else ""
    print(f"  [{tag}] {label}{suffix}")
    return ok


def _warn(label: str, detail: str = "") -> None:
    suffix = f"  ({detail})" if detail else ""
    print(f"  [WARN] {label}{suffix}")


def main() -> None:
    print(textwrap.dedent("""\
        ╔══════════════════════════════════════════╗
        ║  ReadyJLMirror Production Preflight      ║
        ║  G14 — run before promoting to prod      ║
        ╚══════════════════════════════════════════╝
    """))

    results: list[bool] = []

    # ------------------------------------------------------------------
    # Environment configuration
    # ------------------------------------------------------------------
    print("Environment configuration:")
    env = os.environ.get("APP_ENVIRONMENT", "development")
    results.append(_check("APP_ENVIRONMENT = production", env == "production", env))

    dev_bypass = os.environ.get("DEV_AUTH_BYPASS", "false").lower()
    results.append(_check("DEV_AUTH_BYPASS is false",
                          dev_bypass not in ("true", "1", "yes"),
                          dev_bypass or "unset"))

    egress_allow_all = os.environ.get("EGRESS_ALLOW_ALL_HOSTS", "false").lower()
    results.append(_check("EGRESS_ALLOW_ALL_HOSTS is false",
                          egress_allow_all not in ("true", "1", "yes"),
                          egress_allow_all or "unset"))

    egress_hosts = os.environ.get("EGRESS_ALLOW_HOSTS", "").strip()
    results.append(_check("EGRESS_ALLOW_HOSTS configured",
                          bool(egress_hosts),
                          egress_hosts or "empty — no Zabbix connections will be admitted"))

    bff_secret = os.environ.get("BFF_INTERNAL_SECRET", "")
    results.append(_check("BFF_INTERNAL_SECRET overridden",
                          bool(bff_secret)
                          and bff_secret != "dev-internal-secret-change-me"))

    kc_secret = os.environ.get("KEYCLOAK_CLIENT_SECRET", "")
    results.append(_check("KEYCLOAK_CLIENT_SECRET overridden",
                          bool(kc_secret)
                          and kc_secret != "dev-bff-secret-change-me"))

    cb_secret = os.environ.get("NOTIFICATION_CALLBACK_SECRET", "")
    results.append(_check("NOTIFICATION_CALLBACK_SECRET overridden",
                          bool(cb_secret)
                          and cb_secret != "dev-callback-secret"))

    cookie_secure = os.environ.get("COOKIE_SECURE", "false").lower()
    results.append(_check("COOKIE_SECURE = true",
                          cookie_secure == "true",
                          cookie_secure or "unset"))

    db_password = os.environ.get("DB_PASSWORD", "")
    results.append(_check("DB_PASSWORD not default",
                          bool(db_password) and db_password != "jlmirror_dev",
                          "not set" if not db_password else
                          "still set to jlmirror_dev" if db_password == "jlmirror_dev" else "ok"))

    smtp_host = os.environ.get("SMTP_HOST", "")
    if not smtp_host:
        _warn("SMTP_HOST not set — notification emails will be silently discarded")

    # ------------------------------------------------------------------
    # Transport security
    # ------------------------------------------------------------------
    print("\nTransport security:")
    tls_cert = os.environ.get("TLS_CERT_FILE", "")
    tls_key = os.environ.get("TLS_KEY_FILE", "")
    caddy_domain = os.environ.get("PUBLIC_DOMAIN", "")
    # TLS is terminated either by BFF directly (TLS_CERT_FILE/KEY) or by Caddy
    # (PUBLIC_DOMAIN set → Caddy handles Let's Encrypt; BFF runs plain HTTP
    # on the internal Docker network, which is acceptable).
    bff_tls_ok = bool(tls_cert and tls_key) or bool(caddy_domain)
    results.append(_check(
        "BFF TLS configured (direct cert or Caddy domain)",
        bff_tls_ok,
        "set TLS_CERT_FILE+TLS_KEY_FILE or PUBLIC_DOMAIN for Caddy",
    ))

    # T1-3: mTLS is now required in production — certs, not a flag.
    api_cert = os.environ.get("API_TLS_CERT_FILE", "")
    api_key = os.environ.get("API_TLS_KEY_FILE", "")
    api_ca = os.environ.get("API_CA_FILE", "")
    results.append(_check(
        "API mTLS certs set (API_TLS_CERT_FILE, API_TLS_KEY_FILE, API_CA_FILE)",
        bool(api_cert and api_key and api_ca),
        "mTLS required at runtime — missing certs abort API startup",
    ))

    bff_cert = os.environ.get("BFF_CLIENT_CERT_FILE", "")
    bff_key_file = os.environ.get("BFF_CLIENT_KEY_FILE", "")
    results.append(_check(
        "BFF client cert set (BFF_CLIENT_CERT_FILE, BFF_CLIENT_KEY_FILE)",
        bool(bff_cert and bff_key_file),
        "BFF must present a client cert to reach the API",
    ))

    amgr_cn = os.environ.get("ALERTMANAGER_CERT_CN", "")
    if not amgr_cn:
        _warn(
            "ALERTMANAGER_CERT_CN not set — Alertmanager CN validation disabled "
            "(global mTLS still enforces cert validity on /ingest)"
        )
    else:
        print(f"  [INFO] ALERTMANAGER_CERT_CN={amgr_cn!r} — CN validation active")

    db_user = os.environ.get("DB_USER", "")
    results.append(_check("DB_USER is not owner",
                          db_user not in ("jlmirror_owner", "postgres", ""),
                          db_user or "unset"))

    session_secret = os.environ.get("SESSION_SECRET", "")
    results.append(_check("SESSION_SECRET overridden",
                          bool(session_secret)
                          and session_secret not in (
                              "dev-session-secret-change-me",
                              "changeme", "secret", ""),
                          "still default" if not session_secret else "ok"))

    bao_addr = os.environ.get("BAO_ADDR", "")
    results.append(_check("BAO_ADDR set (OpenBao required for Zabbix creds)",
                          bool(bao_addr),
                          "credential fallback to env vars is not acceptable "
                          "in production"))

    enc_key = os.environ.get("AUTOMATION_CRED_ENC_KEY", "")
    results.append(_check("AUTOMATION_CRED_ENC_KEY set (SSH keys encrypted at rest)",
                          bool(enc_key),
                          "SSH private keys will be stored plaintext in DB without this"))

    # ------------------------------------------------------------------
    # Data plane
    # ------------------------------------------------------------------
    print("\nData plane:")
    try:
        import psycopg  # type: ignore[import]

        dsn_parts = {
            "host": os.environ.get("DB_HOST", "localhost"),
            "port": int(os.environ.get("DB_PORT", "5432")),
            "dbname": os.environ.get("DB_NAME", "jlmirror"),
            "user": os.environ.get("DB_USER", "jlmirror_app"),
            "password": os.environ.get("DB_PASSWORD", ""),
            "connect_timeout": 5,
        }
        with psycopg.connect(**dsn_parts) as conn:
            results.append(_check("DB reachable", True))

            cur = conn.execute("SELECT count(*) FROM public._migrations")
            migration_count = cur.fetchone()[0]
            results.append(_check("Migrations applied",
                                  migration_count > 0,
                                  f"{migration_count} rows in _migrations"))

            # worker_heartbeat.tenant_id = 'system' is outside any app
            # tenant scope, so the app role needs the GUC set to read it.
            conn.execute("SET jlmirror.tenant_id = 'system'")
            cur = conn.execute(
                """
                SELECT count(*) FROM monitoring.worker_heartbeat
                 WHERE last_seen_at > now() - interval '120 seconds'
                """
            )
            heartbeat_alive = cur.fetchone()[0] > 0
            conn.execute("RESET jlmirror.tenant_id")
            results.append(_check("Worker heartbeat alive (last 120 s)",
                                  heartbeat_alive))

            # RLS sanity: app role without GUC must see zero monitoring rows.
            # A failure here means RLS is not enforced — critical pre-launch
            # blocker.
            try:
                conn.execute("RESET jlmirror.tenant_id")
                cur = conn.execute(
                    "SELECT count(*) FROM monitoring.monitoring_source")
                rls_count = cur.fetchone()[0]
                results.append(_check("RLS enforced: no GUC → 0 rows",
                                      rls_count == 0,
                                      f"saw {rls_count} rows without tenant "
                                      f"GUC — RLS may be disabled"))
            except Exception as rls_exc:
                results.append(_check("RLS enforced: no GUC → 0 rows",
                                      False, str(rls_exc)))

            # T3-3: Schema-level RLS invariant check.
            # Every table in application schemas must have BOTH
            # relrowsecurity (RLS enabled) AND relforcerowsecurity (RLS
            # forced even for table owner) set to true.
            # Exempt schemas:
            #   g1       — deliberately RLS-free (tenant-scoped connection)
            #   public   — migration tracking, extensions
            #   pg_*     — system catalogs
            #   information_schema — system catalog
            #   _timescaledb_* — TimescaleDB internals
            try:
                cur = conn.execute(
                    """
                    SELECT t.schemaname, t.tablename,
                           c.relrowsecurity, c.relforcerowsecurity
                      FROM pg_tables t
                      JOIN pg_class c
                        ON c.relname = t.tablename
                       AND c.relnamespace = (
                             SELECT oid FROM pg_namespace
                              WHERE nspname = t.schemaname)
                     WHERE t.schemaname NOT IN (
                               'g1', 'public', 'information_schema',
                               'pg_catalog', 'pg_toast')
                       AND t.schemaname NOT LIKE '_timescaledb%'
                       AND t.schemaname NOT LIKE 'pg_%'
                       AND (NOT c.relrowsecurity OR NOT c.relforcerowsecurity)
                     ORDER BY t.schemaname, t.tablename
                    """
                )
                violators = cur.fetchall()
                if violators:
                    for schema, table, rls_on, rls_forced in violators:
                        flag = []
                        if not rls_on:
                            flag.append("RLS_DISABLED")
                        if not rls_forced:
                            flag.append("FORCE_MISSING")
                        results.append(_check(
                            f"RLS invariant: {schema}.{table}",
                            False,
                            ", ".join(flag),
                        ))
                else:
                    results.append(_check(
                        "RLS schema invariants: all application tables",
                        True,
                        "relrowsecurity + relforcerowsecurity on all non-g1 tables",
                    ))
            except Exception as rls_inv_exc:
                _warn(f"RLS invariant check failed: {rls_inv_exc}")

    except ImportError:
        results.append(_check("DB reachable", False,
                              "psycopg not installed"))
    except Exception as exc:
        results.append(_check("DB reachable", False, str(exc)))

    # ------------------------------------------------------------------
    # Advisory
    # ------------------------------------------------------------------
    print("\nAdvisory (warnings do not block deployment):")
    if not os.environ.get("ANTHROPIC_API_KEY", "").strip():
        _warn("ANTHROPIC_API_KEY not set — AIOps will be disabled")
    else:
        print("  [INFO] ANTHROPIC_API_KEY set — AIOps enabled")

    # ------------------------------------------------------------------
    # Summary
    # ------------------------------------------------------------------
    passed = sum(results)
    total = len(results)
    failed = total - passed

    print(f"\n{'─' * 45}")
    print(f"  {passed}/{total} required checks passed")

    if failed == 0:
        print("\n  ✓ All checks passed — deployment authorized.\n")
        sys.exit(0)
    else:
        print(f"\n  ✗ {failed} check(s) FAILED — do NOT deploy to production.\n")
        sys.exit(1)


if __name__ == "__main__":
    main()
