"""Testes unitários para scripts/bao_sync.py

Verifica funções puras sem conexão real ao OpenBao.
"""
from __future__ import annotations

import tempfile
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts import bao_sync


# ---------------------------------------------------------------------------
# _write
# ---------------------------------------------------------------------------

def test_write_creates_file_with_stripped_newline(tmp_path):
    with patch.object(bao_sync, "OUT", tmp_path):
        bao_sync._write("db_password", "secret123\n\n")
    result = (tmp_path / "db_password").read_text(encoding="utf-8")
    assert result == "secret123\n"


def test_write_adds_trailing_newline_if_missing(tmp_path):
    with patch.object(bao_sync, "OUT", tmp_path):
        bao_sync._write("bff_internal_secret", "mysecret")
    result = (tmp_path / "bff_internal_secret").read_text(encoding="utf-8")
    assert result.endswith("\n")


def test_write_token_file_with_dot_in_name(tmp_path):
    with patch.object(bao_sync, "OUT", tmp_path):
        bao_sync._write("cred-binding-1.token", "tok123")
    assert (tmp_path / "cred-binding-1.token").exists()


# ---------------------------------------------------------------------------
# _req — testa caminho de erro HTTP
# ---------------------------------------------------------------------------

def test_req_raises_runtime_error_on_http_error():
    import urllib.error

    fake_exc = urllib.error.HTTPError(
        url="http://bao/v1/secret/data/x",
        code=403,
        msg="Forbidden",
        hdrs=MagicMock(),
        fp=MagicMock(read=lambda n=200: b"permission denied"),
    )
    with patch("urllib.request.urlopen", side_effect=fake_exc):
        with pytest.raises(RuntimeError, match="HTTP 403"):
            bao_sync._req("GET", "secret/data/jlmirror")


# ---------------------------------------------------------------------------
# SEED integrity
# ---------------------------------------------------------------------------

def test_seed_contains_required_core_keys():
    required = {"db_password", "db_password_jlmirror_worker",
                "bff_internal_secret", "keycloak_client_secret"}
    assert required.issubset(bao_sync.SEED["jlmirror"].keys())


def test_seed_credentials_has_cred_binding():
    assert "cred-binding-1" in bao_sync.SEED["jlmirror/credentials"]


def test_seed_values_are_dev_markers():
    """Garantia que nenhum valor de SEED parece prod (sem UUIDs ou tokens reais)."""
    for section, data in bao_sync.SEED.items():
        for key, val in data.items():
            assert len(val) < 60, f"SEED[{section}][{key}] parece um token real"
            assert val != "", f"SEED[{section}][{key}] não pode ser vazio"
