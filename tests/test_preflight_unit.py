"""Testes unitários para scripts/production_preflight.py

Verifica que cada check individual retorna o valor correto sem precisar
de banco de dados ou de um ambiente de produção real.
"""
from __future__ import annotations

import os
import sys
from unittest.mock import patch

import pytest


def _run_preflight(env: dict[str, str]):
    """Executa o preflight com as variáveis de ambiente dadas e captura stdout."""
    # Remove módulo do cache para forçar reimport limpo
    sys.modules.pop("scripts.production_preflight", None)
    sys.modules.pop("scripts", None)

    with patch.dict(os.environ, env, clear=False):
        import io
        from contextlib import redirect_stdout

        # Importamos após o patch
        import importlib
        mod = importlib.import_module("scripts.production_preflight")

        output = io.StringIO()
        exit_code = None
        try:
            with redirect_stdout(output):
                mod.main()
        except SystemExit as e:
            exit_code = e.code

    return exit_code, output.getvalue()


# ---------------------------------------------------------------------------
# Testes de checks individuais (via _check helper)
# ---------------------------------------------------------------------------

def test_check_pass_returns_true():
    """_check com ok=True imprime PASS e retorna True."""
    sys.modules.pop("scripts.production_preflight", None)
    sys.modules.pop("scripts", None)
    import io
    from contextlib import redirect_stdout
    import importlib
    mod = importlib.import_module("scripts.production_preflight")
    buf = io.StringIO()
    with redirect_stdout(buf):
        result = mod._check("exemplo", True, "detalhe")
    assert result is True
    assert "PASS" in buf.getvalue()


def test_check_fail_returns_false():
    """_check com ok=False imprime FAIL e retorna False."""
    sys.modules.pop("scripts.production_preflight", None)
    sys.modules.pop("scripts", None)
    import io
    from contextlib import redirect_stdout
    import importlib
    mod = importlib.import_module("scripts.production_preflight")
    buf = io.StringIO()
    with redirect_stdout(buf):
        result = mod._check("falhou", False)
    assert result is False
    assert "FAIL" in buf.getvalue()


# ---------------------------------------------------------------------------
# Testes de saída do main em ambiente controlado
# ---------------------------------------------------------------------------

def test_dev_environment_fails_production_check():
    """Com APP_ENVIRONMENT=development o check de ambiente falha."""
    env = {
        "APP_ENVIRONMENT": "development",
        "DEV_AUTH_BYPASS": "false",
        "EGRESS_ALLOW_ALL_HOSTS": "false",
        "EGRESS_ALLOW_HOSTS": "zabbix.example.com",
        "BFF_INTERNAL_SECRET": "super-secret-not-dev",
        "KEYCLOAK_CLIENT_SECRET": "kc-secret-not-dev",
        "NOTIFICATION_CALLBACK_SECRET": "callback-not-dev",
        "COOKIE_SECURE": "true",
        "DB_PASSWORD": "prod-password",
        "TLS_CERT_FILE": "/etc/ssl/cert.pem",
        "TLS_KEY_FILE": "/etc/ssl/key.pem",
        "API_MTLS": "true",
        "DB_USER": "jlmirror_app",
        "SESSION_SECRET": "long-unique-session-secret-prod",
        "BAO_ADDR": "http://openbao:8200",
    }
    exit_code, output = _run_preflight(env)
    # Falha por APP_ENVIRONMENT != production
    assert exit_code == 1
    assert "APP_ENVIRONMENT" in output


def test_dev_auth_bypass_true_causes_failure():
    """DEV_AUTH_BYPASS=true causa FAIL mesmo em ambiente 'production'."""
    env = {
        "APP_ENVIRONMENT": "production",
        "DEV_AUTH_BYPASS": "true",
    }
    exit_code, output = _run_preflight(env)
    assert exit_code == 1
    assert "DEV_AUTH_BYPASS" in output


def test_egress_allow_all_causes_failure():
    """EGRESS_ALLOW_ALL_HOSTS=true causa FAIL."""
    env = {
        "APP_ENVIRONMENT": "production",
        "DEV_AUTH_BYPASS": "false",
        "EGRESS_ALLOW_ALL_HOSTS": "true",
    }
    exit_code, output = _run_preflight(env)
    assert exit_code == 1
    assert "EGRESS_ALLOW_ALL_HOSTS" in output


def test_default_bff_secret_causes_failure():
    """BFF_INTERNAL_SECRET com valor padrão de dev causa FAIL."""
    env = {
        "APP_ENVIRONMENT": "production",
        "DEV_AUTH_BYPASS": "false",
        "EGRESS_ALLOW_ALL_HOSTS": "false",
        "EGRESS_ALLOW_HOSTS": "zabbix.example.com",
        "BFF_INTERNAL_SECRET": "dev-internal-secret-change-me",
    }
    exit_code, output = _run_preflight(env)
    assert exit_code == 1
    assert "BFF_INTERNAL_SECRET" in output


def test_missing_bao_addr_causes_failure():
    """BAO_ADDR não configurado causa FAIL (OpenBao obrigatório em prod)."""
    env = {
        "APP_ENVIRONMENT": "production",
        "DEV_AUTH_BYPASS": "false",
        "EGRESS_ALLOW_ALL_HOSTS": "false",
        "EGRESS_ALLOW_HOSTS": "zabbix.example.com",
        "BFF_INTERNAL_SECRET": "real-secret-prod",
        "KEYCLOAK_CLIENT_SECRET": "kc-real-prod",
        "NOTIFICATION_CALLBACK_SECRET": "callback-real-prod",
        "COOKIE_SECURE": "true",
        "DB_PASSWORD": "real-db-password",
        "TLS_CERT_FILE": "/etc/ssl/cert.pem",
        "TLS_KEY_FILE": "/etc/ssl/key.pem",
        "API_MTLS": "true",
        "DB_USER": "jlmirror_app",
        "SESSION_SECRET": "unique-session-secret-prod-123",
        "BAO_ADDR": "",  # vazio
    }
    exit_code, output = _run_preflight(env)
    assert exit_code == 1
    assert "BAO_ADDR" in output
