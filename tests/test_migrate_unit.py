"""Testes unitários para scripts/migrate.py — funções puras sem DB."""
from __future__ import annotations

import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch
import logging

import pytest
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.migrate import get_sql_dir, warn_duplicate_prefixes


# ---------------------------------------------------------------------------
# get_sql_dir
# ---------------------------------------------------------------------------

def test_get_sql_dir_resolves_to_sql_folder():
    """Verifica que get_sql_dir() retorna a pasta sql/ ao lado do projeto."""
    sql = get_sql_dir()
    assert sql.name == "sql"
    assert sql.exists()


def test_get_sql_dir_raises_if_missing(tmp_path):
    """Se sql/ não existir, levanta FileNotFoundError."""
    # Aponta __file__ para um diretório temporário sem sql/
    fake_script = tmp_path / "scripts" / "migrate.py"
    fake_script.parent.mkdir()
    fake_script.write_text("")
    with patch("scripts.migrate.__file__", str(fake_script)):
        with pytest.raises(FileNotFoundError, match="SQL directory not found"):
            get_sql_dir()


# ---------------------------------------------------------------------------
# warn_duplicate_prefixes
# ---------------------------------------------------------------------------

def _make_sql(structure: dict[str, list[str]]) -> Path:
    base = Path(tempfile.mkdtemp())
    for subdir, files in structure.items():
        d = base / subdir
        d.mkdir(parents=True)
        for fname in files:
            (d / fname).write_text("-- stub\n", encoding="utf-8")
    return base


def test_warn_duplicate_prefixes_no_duplicates_no_warning(caplog):
    sql = _make_sql({"g1": ["001_foo.sql", "002_bar.sql"]})
    with caplog.at_level(logging.WARNING, logger="scripts.migrate"):
        warn_duplicate_prefixes(sql)
    assert not caplog.records


def test_warn_duplicate_prefixes_logs_warning_for_duplicates(caplog):
    sql = _make_sql({"g1": ["099_alpha.sql", "099_beta.sql"]})
    with caplog.at_level(logging.WARNING, logger="scripts.migrate"):
        warn_duplicate_prefixes(sql)
    assert caplog.records
    assert "099" in caplog.records[0].message


def test_warn_duplicate_prefixes_ignores_files_without_numeric_prefix(caplog):
    sql = _make_sql({"g1": ["seed_dev.sql", "seed_prod.sql"]})
    with caplog.at_level(logging.WARNING, logger="scripts.migrate"):
        warn_duplicate_prefixes(sql)
    assert not caplog.records


def test_warn_duplicate_prefixes_different_subdirs_no_warning(caplog):
    """Mesmo prefixo em subdirs diferentes não é duplicata."""
    sql = _make_sql({
        "g1": ["001_foo.sql"],
        "alerting": ["001_bar.sql"],
    })
    with caplog.at_level(logging.WARNING, logger="scripts.migrate"):
        warn_duplicate_prefixes(sql)
    assert not caplog.records


def test_warn_duplicate_prefixes_message_contains_file_names(caplog):
    sql = _make_sql({"monitoring": ["033_alpha.sql", "033_beta.sql"]})
    with caplog.at_level(logging.WARNING, logger="scripts.migrate"):
        warn_duplicate_prefixes(sql)
    assert caplog.records
    msg = caplog.records[0].message
    assert "033_alpha.sql" in msg or "033_beta.sql" in msg
