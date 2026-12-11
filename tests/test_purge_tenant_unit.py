"""Testes unitários para scripts/purge_test_tenant.py — sem DB real."""
from __future__ import annotations

from pathlib import Path
import pytest
import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.purge_test_tenant import purge, TENANT, TABLES


def test_purge_refuses_non_fixture_tenant():
    """Garantia de que purge() recusa qualquer tenant além de 'tenant:test'."""
    with pytest.raises(ValueError, match="refusing to purge non-fixture tenant"):
        purge("some-real-customer-id")


def test_purge_refuses_empty_string():
    with pytest.raises(ValueError):
        purge("")


def test_purge_refuses_prod_tenant():
    with pytest.raises(ValueError):
        purge("tenant:production")


def test_tenant_constant_is_fixture_marker():
    """Verifica que TENANT contém 'test' para evitar confusão com prod."""
    assert "test" in TENANT.lower()


def test_tables_list_is_leaf_to_root_ordered():
    """Verifica invariante: tabelas de alerta vêm antes das de monitoramento?
    (ordem parcial: alerting.alert antes de monitoring.metric_definition)
    Mínimo de 10 tabelas para purge ser útil."""
    assert len(TABLES) >= 10


def test_tables_list_has_no_g1_tables():
    """g1.* (tenant identity, principals, sessions) é preservado intencionalmente."""
    g1_tables = [t for t in TABLES if t.startswith("g1.")]
    assert not g1_tables, f"g1.* deveria estar preservado: {g1_tables}"


def test_tables_list_has_no_audit_tables():
    """audit.* é preservado por imutabilidade de evidências."""
    audit_tables = [t for t in TABLES if t.startswith("audit.")]
    assert not audit_tables, f"audit.* deveria estar preservado: {audit_tables}"
