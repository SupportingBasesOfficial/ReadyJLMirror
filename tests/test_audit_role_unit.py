"""Invoker roles cannot write audit.audit_event: reset the role before auditing."""

from __future__ import annotations

import ast
import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_SWITCH = re.compile(r"\bSET\s+(?:LOCAL\s+)?ROLE\s+(?!NONE\b)|\bset_local_role\(", re.I)
_RESET = re.compile(r"\.(?:commit|rollback)\(\)|\bRESET\s+ROLE\b|\bSET\s+(?:LOCAL\s+)?ROLE\s+NONE\b", re.I)
_AUDIT = re.compile(r"\brecord_audit_event(?:_sync)?\(")


def _offenders(path: Path) -> list[str]:
    source = path.read_text(encoding="utf-8-sig")
    lines = source.splitlines()
    found = []
    for node in ast.walk(ast.parse(source)):
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        switched = False
        for number in range(node.lineno, node.end_lineno + 1):
            line = lines[number - 1].split("#")[0]
            if _RESET.search(line):
                switched = False
            elif _SWITCH.search(line):
                switched = True
            elif switched and _AUDIT.search(line) and " def " not in line:
                found.append(f"{path.relative_to(_ROOT).as_posix()}:{number}")
    return found


def test_no_audit_write_under_a_switched_role():
    offenders = sorted(
        offender
        for folder in ("api", "bff", "shared", "workers")
        for path in (_ROOT / folder).rglob("*.py")
        for offender in _offenders(path))
    assert offenders == []
