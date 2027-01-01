"""PostgreSQL rejects bind parameters in SET; psycopg3 binds server-side."""

from __future__ import annotations

import re
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]
_PARAMETERIZED_SET = re.compile(
    r"\bSET\s+(?:LOCAL\s+|SESSION\s+)?\w+\.\w+\s*(?:=|TO)\s*%s", re.IGNORECASE)


def test_no_set_statement_takes_a_bind_parameter():
    offenders = [
        f"{path.relative_to(_ROOT).as_posix()}:{number}"
        for package in ("api", "bff", "shared", "workers")
        for path in sorted((_ROOT / package).rglob("*.py"))
        for number, line in enumerate(
            path.read_text(encoding="utf-8").splitlines(), 1)
        if _PARAMETERIZED_SET.search(line)
    ]
    assert offenders == [], "use SELECT set_config(name, %s, true)"
