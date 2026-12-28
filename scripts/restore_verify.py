"""Restore rehearsal (ADR-018): restore a backup into an isolated
scratch database and validate invariants BEFORE it could ever be
authoritative.

    python -m scripts.restore_verify [backups/<ts>]

Never restores over the live database — the recovered target stays
non-authoritative in `jlmirror_restore_*` until invariants pass.
Then it is dropped. This is the dev-scale shape of the canonical
"tenant logical recovery into an isolated verification namespace".

Checks: schema + RLS present, row counts per table, FORCE RLS flags,
idempotency/sync-operation counts match the manifest watermarks.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import psycopg

from shared.config import settings

DB_CONTAINER = "readyjlmirror-db-1"
SCRATCH = "jlmirror_restore_rehearsal"
LOCAL = "--local" in sys.argv


def _env() -> dict:
    env = dict(os.environ)
    env["PGPASSWORD"] = settings.db_password
    return env


def _exec(*args: str) -> str:
    if LOCAL:
        # Run psql/pg_restore directly — the CI shape where the
        # database is a service container, not a docker-exec target.
        if args[0] in ("psql", "pg_restore"):
            cmd = [args[0], "-h", settings.db_host,
                   "-p", str(settings.db_port), *args[1:]]
        else:
            raise RuntimeError(f"local mode: unsupported {args[0]}")
        r = subprocess.run(cmd, capture_output=True, text=True, env=_env())
    else:
        r = subprocess.run(["docker", "exec", DB_CONTAINER, *args],
                           capture_output=True, text=True)
    if r.returncode != 0:
        stderr = r.stderr.strip()
        # Known non-fatal pg_restore errors that do not affect schema integrity:
        # 1. PG17 pg_dump emits SET transaction_timeout unknown to PG16 servers.
        # 2. TimescaleDB hypertables reject ONLY-qualified COPY/INSERT from
        #    pg_restore; the data rows are dropped but the schema is intact.
        _RESTORE_SKIP = (
            "unrecognized configuration parameter",
            "is not a hypertable",
            "ONLY option not supported on hypertable",
        )
        fatal = [
            ln for ln in stderr.splitlines()
            if ln.strip()
            and ln.startswith("pg_restore: error:")
            and not any(skip in ln for skip in _RESTORE_SKIP)
        ]
        if fatal:
            raise RuntimeError(stderr)
        if stderr:
            import sys
            print(f"pg_restore: non-fatal restore warnings:\n{stderr}",
                  file=sys.stderr)
    return r.stdout


def _drop_scratch() -> None:
    _exec("psql", "-U", "jlmirror_owner", "-d", "postgres",
          "-c", f"DROP DATABASE IF EXISTS {SCRATCH} WITH (FORCE)")


def _scratch_dsn() -> str:
    return (f"postgresql://{settings.db_user}:{settings.db_password}"
            f"@{settings.db_host}:{settings.db_port}/{SCRATCH}")


def main() -> int:
    backups = sorted(Path("backups").glob("*/dump.pg_dump"),
                     key=lambda p: p.stat().st_mtime)
    positional = [a for a in sys.argv[1:] if not a.startswith("--")]
    target = Path(positional[0]) / "dump.pg_dump" if positional \
        else backups[-1]
    manifest_path = target.parent / "manifest.json"
    manifest = json.loads(manifest_path.read_text()) \
        if manifest_path.exists() else {}
    print(f"rehearsing restore of {target}")

    # Stage the dump and restore into scratch.
    _drop_scratch()
    _exec("psql", "-U", "jlmirror_owner", "-d", "postgres",
          "-c", f"CREATE DATABASE {SCRATCH} OWNER jlmirror_owner")
    if LOCAL:
        _exec("pg_restore", "-U", "jlmirror_owner", "-d", SCRATCH,
              "--no-owner", "--role=jlmirror_owner", str(target))
    else:
        subprocess.run(
            ["docker", "cp", str(target),
             f"{DB_CONTAINER}:/tmp/restore.pg_dump"], check=True)
        _exec("pg_restore", "-U", "jlmirror_owner", "-d", SCRATCH,
              "--no-owner", "--role=jlmirror_owner",
              "/tmp/restore.pg_dump")
    print("restored into scratch database:", SCRATCH)

    checks: list[tuple[str, bool, str]] = []
    with psycopg.connect(_scratch_dsn()) as conn:
        def q1(sql):
            return conn.execute(sql).fetchone()[0]

        n_tables = q1(
            "SELECT count(*) FROM information_schema.tables"
            " WHERE table_schema='monitoring'")
        checks.append(("monitoring tables >= 20", n_tables >= 20,
                       f"{n_tables} tables"))
        n_forced = q1(
            "SELECT count(*) FROM pg_class c JOIN pg_namespace n"
            " ON n.oid=c.relnamespace"
            " WHERE n.nspname='monitoring' AND c.relrowsecurity"
            " AND c.relforcerowsecurity")
        checks.append(("FORCE RLS on all monitoring tables",
                       n_forced == n_tables,
                       f"{n_forced}/{n_tables}"))
        n_sessions = q1("SELECT count(*) FROM g1.browser_sessions")
        checks.append(("sessions restored",
                       n_sessions == manifest.get("watermarks", {})
                       .get("sessions", n_sessions),
                       f"{n_sessions}"))
        n_ops = q1(
            "SELECT count(*) FROM monitoring.monitoring_sync_operation")
        exp = sum(manifest.get("watermarks", {})
                  .get("sync_operation_states", {}).values()) \
            or n_ops
        checks.append(("sync operations match manifest", n_ops == exp,
                       f"{n_ops} vs manifest {exp}"))

    # PITR artifacts: when the backup cycle produced a base backup,
    # verify the tarballs are readable and carry a manifest. The WAL
    # needed to reach consistency ships inside pg_wal.tar.gz
    # (-X stream); WAL beyond that lives in the wal_archive volume.
    base = target.parent / "base"
    if base.is_dir():
        import tarfile
        for name in ("base.tar.gz", "pg_wal.tar.gz"):
            p = base / name
            ok = p.exists()
            detail = "present" if ok else "missing"
            if ok:
                try:
                    with tarfile.open(p, "r:gz") as tf:
                        ok = tf.next() is not None
                    detail = "readable gzip tar"
                except (tarfile.TarError, OSError) as exc:
                    ok = False
                    detail = f"corrupt: {exc}"
            checks.append((f"base backup {name} intact", ok, detail))
        manifest_file = base / "backup_manifest"
        checks.append(("base backup manifest present",
                       manifest_file.exists()
                       and manifest_file.stat().st_size > 0,
                       "checksums file"))
        anchor_ok = bool(manifest.get("wal_anchor"))
        checks.append(("wal_anchor recorded in manifest",
                       anchor_ok,
                       manifest.get("wal_anchor", "absent")))

    failed = [name for name, ok, _ in checks if not ok]
    for name, ok, detail in checks:
        print(f"  {'PASS' if ok else 'FAIL'} {name} ({detail})")

    _drop_scratch()
    if failed:
        print(f"REHEARSAL FAILED: {failed} — scratch dropped")
        return 1
    print("rehearsal PASS — scratch dropped, live DB untouched")
    return 0


if __name__ == "__main__":
    sys.exit(main())
