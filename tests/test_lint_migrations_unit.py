"""Testes unitários para scripts/lint_migrations.py

Verifica check_file e check_duplicate_prefixes com conteúdo sintético
sem precisar de um diretório sql/ real.
"""
from __future__ import annotations

import tempfile
from pathlib import Path

import pytest

import sys
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts.lint_migrations import check_file, check_duplicate_prefixes, _KNOWN_DUPLICATE_PREFIXES


# ---------------------------------------------------------------------------
# check_file — CREATE POLICY
# ---------------------------------------------------------------------------

def _tmp(content: str, suffix: str = ".sql") -> Path:
    """Cria arquivo temporário com o conteúdo dado."""
    f = tempfile.NamedTemporaryFile(mode="w", suffix=suffix, delete=False, encoding="utf-8")
    f.write(content)
    f.close()
    return Path(f.name)


def test_create_policy_without_drop_is_error():
    p = _tmp("CREATE POLICY my_policy ON g1.foo USING (tenant_id = 'x');\n")
    errors, warnings = check_file(p, "g1/test.sql")
    assert any("CREATE POLICY" in e and "sem DROP POLICY IF EXISTS" in e for e in errors)


def test_create_policy_with_drop_is_clean():
    p = _tmp(
        "DROP POLICY IF EXISTS my_policy ON g1.foo;\n"
        "CREATE POLICY my_policy ON g1.foo USING (tenant_id = 'x');\n"
    )
    errors, _ = check_file(p, "g1/test.sql")
    assert not any("CREATE POLICY" in e for e in errors)


def test_create_policy_dynamic_format_with_drop_execute_is_clean():
    """EXECUTE format('DROP POLICY IF EXISTS...') conta como DROP."""
    p = _tmp(
        "EXECUTE format('DROP POLICY IF EXISTS g1_%I_tenant ON g1.%I', t, t);\n"
        "EXECUTE format('CREATE POLICY g1_%I_tenant ON g1.%I USING (...)', t, t);\n"
    )
    errors, _ = check_file(p, "z_integration/test.sql")
    assert not any("CREATE POLICY" in e for e in errors)


def test_create_policy_drop_within_8_lines():
    """DROP POLICY a 8 linhas de distância ainda protege o CREATE."""
    lines = ["-- comment\n"] * 7 + [
        "DROP POLICY IF EXISTS x ON g1.t;\n",
        "CREATE POLICY x ON g1.t USING (true);\n",
    ]
    p = _tmp("".join(lines))
    errors, _ = check_file(p, "g1/test.sql")
    assert not any("CREATE POLICY" in e for e in errors)


def test_create_policy_drop_too_far_is_error():
    """DROP com 9+ linhas de separação não protege o CREATE (janela=8 linhas antes)."""
    # DROP em linha 0, 9 comentários, CREATE em linha 10:
    # _preceding(lines, 10, n=8) = lines[2:10] — não inclui linha 0 (DROP)
    lines = ["DROP POLICY IF EXISTS x ON g1.t;\n"] + ["-- comment\n"] * 9 + [
        "CREATE POLICY x ON g1.t USING (true);\n",
    ]
    p = _tmp("".join(lines))
    errors, _ = check_file(p, "g1/test.sql")
    assert any("CREATE POLICY" in e for e in errors)


# ---------------------------------------------------------------------------
# check_file — CREATE TABLE
# ---------------------------------------------------------------------------

def test_create_table_without_if_not_exists_is_warn():
    p = _tmp("CREATE TABLE g1.foo (id SERIAL PRIMARY KEY);\n")
    _, warnings = check_file(p, "g1/test.sql")
    assert any("CREATE TABLE sem IF NOT EXISTS" in w for w in warnings)


def test_create_table_with_if_not_exists_is_clean():
    p = _tmp("CREATE TABLE IF NOT EXISTS g1.foo (id SERIAL PRIMARY KEY);\n")
    _, warnings = check_file(p, "g1/test.sql")
    assert not any("CREATE TABLE" in w for w in warnings)


# ---------------------------------------------------------------------------
# check_file — ALTER COLUMN TYPE
# ---------------------------------------------------------------------------

def test_alter_column_type_without_drop_policy_in_file_is_warn():
    p = _tmp("ALTER TABLE g1.foo ALTER COLUMN tenant_id TYPE TEXT;\n")
    _, warnings = check_file(p, "g1/test.sql")
    assert any("ALTER COLUMN TYPE" in w for w in warnings)


def test_alter_column_type_with_drop_policy_in_file_is_clean():
    p = _tmp(
        "DROP POLICY IF EXISTS x ON g1.foo;\n"
        "ALTER TABLE g1.foo ALTER COLUMN tenant_id TYPE TEXT;\n"
    )
    _, warnings = check_file(p, "g1/test.sql")
    assert not any("ALTER COLUMN TYPE" in w for w in warnings)


# ---------------------------------------------------------------------------
# check_duplicate_prefixes
# ---------------------------------------------------------------------------

def _make_sql_dir(structure: dict[str, list[str]]) -> Path:
    """Cria diretório sql/ temporário com arquivos conforme structure."""
    base = Path(tempfile.mkdtemp())
    sql = base / "sql"
    sql.mkdir()
    for subdir, files in structure.items():
        d = sql / subdir
        d.mkdir(parents=True)
        for fname in files:
            (d / fname).write_text("-- stub\n", encoding="utf-8")
    return sql


def test_no_duplicates_returns_empty():
    sql = _make_sql_dir({"g1": ["001_foo.sql", "002_bar.sql", "003_baz.sql"]})
    errors, warnings = check_duplicate_prefixes(sql)
    assert not errors
    assert not warnings


def test_known_duplicate_returns_warn_not_error():
    # Pega um par conhecido e cria os dois arquivos
    subdir, prefix = next(iter(_KNOWN_DUPLICATE_PREFIXES))
    sql = _make_sql_dir({subdir: [f"{prefix}_alpha.sql", f"{prefix}_beta.sql"]})
    errors, warnings = check_duplicate_prefixes(sql)
    assert not errors
    assert any(f"{subdir}/{prefix}" in w for w in warnings)


def test_unknown_duplicate_returns_error():
    sql = _make_sql_dir({"g1": ["099_alpha.sql", "099_beta.sql"]})
    errors, warnings = check_duplicate_prefixes(sql)
    assert any("099" in e for e in errors)
    assert not any("099" in w for w in warnings)


def test_known_prefix_set_has_g1_002_and_monitoring_033():
    """Garante que os prefixos recém-adicionados estão no conjunto."""
    assert ("g1", "002") in _KNOWN_DUPLICATE_PREFIXES
    assert ("monitoring", "033") in _KNOWN_DUPLICATE_PREFIXES
