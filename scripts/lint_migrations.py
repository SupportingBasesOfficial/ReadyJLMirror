"""Linter de migrations — detecta problemas comuns de idempotência e segurança.

Erros (bloqueiam CI):
  - CREATE POLICY sem DROP POLICY IF EXISTS antes (falha em re-run)
  - create_hypertable sem guard de extensão TimescaleDB (falha se não instalado)

Avisos (não bloqueiam, mas reportam):
  - CREATE TABLE sem IF NOT EXISTS
  - ALTER COLUMN TYPE sem DROP POLICY IF EXISTS no mesmo arquivo
"""

from __future__ import annotations

import re
import sys
from pathlib import Path


def _preceding(lines: list[str], lineno: int, n: int = 8) -> str:
    return "\n".join(lines[max(0, lineno - n) : lineno]).lower()


def check_file(filepath: Path, rel_name: str) -> tuple[list[str], list[str]]:
    errors: list[str] = []
    warnings: list[str] = []
    lines = filepath.read_text(encoding="utf-8").splitlines()
    full = "\n".join(lines).lower()

    for i, raw in enumerate(lines):
        line = raw.strip().lower()

        # --- CREATE POLICY sem DROP POLICY IF EXISTS antes ---
        if re.search(r"\bcreate\s+policy\b", line):
            m = re.search(r"create\s+policy\s+(\S+)", raw, re.I)
            name = m.group(1) if m else "?"
            ctx = _preceding(lines, i, n=8)
            if "drop policy if exists" not in ctx:
                errors.append(
                    f"{rel_name}:{i + 1}: CREATE POLICY {name!r} sem"
                    " DROP POLICY IF EXISTS antes — falha em re-run"
                )

        # --- create_hypertable sem guard de extensão ---
        if "create_hypertable(" in line:
            # Precisa estar dentro de um DO $$ que checa pg_extension
            if "if exists (select 1 from pg_extension" not in full:
                errors.append(
                    f"{rel_name}:{i + 1}: create_hypertable sem guard"
                    " de extensão TimescaleDB — falha se não instalado"
                )

        # --- CREATE TABLE sem IF NOT EXISTS ---
        if re.search(r"\bcreate\s+table\b", line) and "if not exists" not in line:
            warnings.append(
                f"{rel_name}:{i + 1}: CREATE TABLE sem IF NOT EXISTS"
                " — falha em re-run"
            )

        # --- ALTER COLUMN TYPE sem DROP POLICY no arquivo ---
        if re.search(r"\balter\s+column\b.*\btype\b", line):
            if "drop policy" not in full:
                warnings.append(
                    f"{rel_name}:{i + 1}: ALTER COLUMN TYPE — verifique se"
                    " alguma RLS policy depende desta coluna"
                    " (precisa de DROP POLICY IF EXISTS antes)"
                )

    return errors, warnings


# Colisões pré-existentes conhecidas — não adicionar novas entradas aqui,
# resolver com renumeração e UPDATE em public._migrations.
_KNOWN_DUPLICATE_PREFIXES: set[tuple[str, str]] = {
    ("g1", "002"),   # 002_audit_event.sql + 002a_seed_dev.sql (seed dev, não migration de prod)
    ("g1", "025"),
    ("g1", "033"),
    ("g1", "050"),
    ("g1", "051"),
    ("g1", "998"),   # 998_seed_prod_e2e_users.sql + 998_seed_prod_test_users.sql (seeds de ambiente, não migrations funcionais)
    ("g1", "999"),   # 999_seed_e2e_test_users.sql + (futuro) seeds adicionais de test
    ("alerting", "005"),
    ("monitoring", "023"),
    ("monitoring", "033"),  # 033_fix_config_drift + 033_rls_maintenance_window_force (criados em paralelo)
    ("z_integration", "017"),
}


def check_duplicate_prefixes(sql_dir: Path) -> tuple[list[str], list[str]]:
    """Detecta migrations com mesmo prefixo numérico no mesmo diretório."""
    errors: list[str] = []
    warnings: list[str] = []
    from collections import defaultdict
    by_dir: dict[str, dict[str, list[str]]] = defaultdict(lambda: defaultdict(list))
    for filepath in sorted(sql_dir.rglob("*.sql")):
        rel = filepath.relative_to(sql_dir).as_posix()
        parts = rel.split("/")
        if len(parts) < 2:
            continue
        subdir = parts[0]
        name = parts[-1]
        prefix_match = re.match(r"^(\d+)", name)
        if not prefix_match:
            continue
        prefix = prefix_match.group(1)
        by_dir[subdir][prefix].append(rel)

    for subdir, prefixes in sorted(by_dir.items()):
        for prefix, files in sorted(prefixes.items()):
            if len(files) <= 1:
                continue
            key = (subdir, prefix)
            group = ", ".join(files)
            if key in _KNOWN_DUPLICATE_PREFIXES:
                warnings.append(
                    f"DÍVIDA: prefixo {subdir}/{prefix}_* duplicado (pré-existente): {group}"
                )
            else:
                errors.append(
                    f"ERRO: prefixo {subdir}/{prefix}_* duplicado em nova migration: {group}"
                )
    return errors, warnings


def check_cross_schema_guards(sql_dir: Path) -> tuple[list[str], list[str]]:
    """Detecta migrations que usam IF EXISTS guard em schemas que rodam depois alfabeticamente.

    Padrão de risco: alerting/009 faz IF EXISTS em information_schema.tables
    WHERE table_schema = 'monitoring', mas 'monitoring' roda depois de 'alerting'
    → a tabela não existe ainda e a coluna nunca é criada (bug silencioso).
    """
    errors: list[str] = []
    warnings: list[str] = []

    schema_ref_pattern = re.compile(r"table_schema\s*=\s*'(\w+)'", re.IGNORECASE)

    # Namespace de execução: g1/ primeiro (especial), depois ordem alfabética dos demais.
    # Risco: arquivo em namespace A faz guard em schema B onde B > A.
    for filepath in sorted(sql_dir.rglob("*.sql")):
        rel = filepath.relative_to(sql_dir).as_posix()
        parts = rel.split("/")
        if len(parts) < 2:
            continue
        file_namespace = parts[0]

        content = filepath.read_text(encoding="utf-8")
        if "information_schema.tables" not in content.lower():
            continue

        for m in schema_ref_pattern.finditer(content):
            referenced_schema = m.group(1)
            if referenced_schema == file_namespace:
                continue
            # g1 roda primeiro — referências a/de g1 são seguras
            if file_namespace == "g1" or referenced_schema == "g1":
                continue
            # Se o schema referenciado vem depois alfabeticamente, pode não existir ainda
            if referenced_schema > file_namespace:
                warnings.append(
                    f"{rel}: IF EXISTS guard referencia schema '{referenced_schema}' "
                    f"que roda depois de '{file_namespace}' na ordem alfabética — "
                    f"a tabela pode não existir quando esta migration rodar. "
                    f"Use uma migration em '{referenced_schema}/' ou remova o guard e "
                    f"adicione ADD COLUMN IF NOT EXISTS em '{referenced_schema}/'."
                )

    return errors, warnings


def main() -> None:
    sql_dir = Path(__file__).resolve().parent.parent / "sql"
    if not sql_dir.exists():
        print(f"ERRO: diretório sql/ não encontrado em {sql_dir}", file=sys.stderr)
        sys.exit(1)

    all_errors: list[str] = []
    all_warnings: list[str] = []

    dup_errors, dup_warnings = check_duplicate_prefixes(sql_dir)
    all_errors.extend(dup_errors)
    all_warnings.extend(dup_warnings)

    xschema_errors, xschema_warnings = check_cross_schema_guards(sql_dir)
    all_errors.extend(xschema_errors)
    all_warnings.extend(xschema_warnings)

    for filepath in sorted(sql_dir.rglob("*.sql")):
        rel_name = filepath.relative_to(sql_dir).as_posix()
        errors, warnings = check_file(filepath, rel_name)
        all_errors.extend(errors)
        all_warnings.extend(warnings)

    for w in all_warnings:
        print(f"WARN  {w}")
    for e in all_errors:
        print(f"ERROR {e}")

    if all_errors:
        print(
            f"\n{len(all_errors)} erro(s) encontrado(s)."
            " Corrija antes de aplicar as migrations.",
            file=sys.stderr,
        )
        sys.exit(1)

    if all_warnings:
        print(f"\n{len(all_warnings)} aviso(s). Migrations OK para aplicar.")
    else:
        print("OK — nenhum problema encontrado nas migrations.")


if __name__ == "__main__":
    main()
