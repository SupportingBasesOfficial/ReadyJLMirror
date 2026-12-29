"""Migrations must apply on an empty database and grant what workers write."""

from __future__ import annotations

from pathlib import Path

import psycopg
import pytest

from shared.config import settings

_SQL = Path(__file__).resolve().parents[1] / "sql"


def test_first_use_of_aiops_schema_creates_it():
    # scripts/migrate.py applies g1/ before aiops/.
    first = next(
        path for path in sorted((_SQL / "g1").glob("*.sql"))
        if "aiops." in path.read_text(encoding="utf-8"))
    assert "CREATE SCHEMA IF NOT EXISTS aiops;" in first.read_text(
        encoding="utf-8"), first.name


def test_worker_can_create_notification_intents():
    try:
        conn = psycopg.connect(settings.db_dsn, connect_timeout=3)
    except psycopg.OperationalError:
        pytest.skip("database unavailable")
    with conn:
        granted = conn.execute(
            "SELECT has_table_privilege('jlmirror_worker', "
            "'notification.notification_intent', 'INSERT')").fetchone()[0]
    assert granted
