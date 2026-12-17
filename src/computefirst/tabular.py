"""Shared helpers for tabular operations: load a file as table `data`, check columns, convert values."""

from __future__ import annotations

import re
from typing import Any

from .context import Ctx
from .db import load_table, lock_db, open_db, query
from .errors import OpError
from .identify import TABULAR_KINDS, sniff

NUMERIC_TYPE = re.compile(
    r"TINYINT|SMALLINT|INTEGER|BIGINT|HUGEINT|UTINYINT|USMALLINT|UINTEGER|UBIGINT|"
    r"DOUBLE|FLOAT|REAL|DECIMAL|NUMERIC",
    re.IGNORECASE,
)


def open_table(ctx: Ctx) -> tuple[Any, dict[str, Any]]:
    path = ctx.path()
    kind = sniff(path)
    if kind not in TABULAR_KINDS:
        raise OpError("UNSUPPORTED", f"'{kind}' is not a tabular type in v0.1")
    con = open_db()
    info = load_table(con, path, kind, ctx.args.get("sheet"))
    lock_db(con)
    return con, info


def columns(con: Any) -> list[tuple[str, str]]:
    _, rows = query(con, "DESCRIBE data")
    if not rows:
        raise OpError("VALIDATION_FAILED", "table has no columns")
    return [(str(r[0]), str(r[1])) for r in rows]


def check_column(cols: list[tuple[str, str]], name: object) -> str:
    """Return the column type, or raise if the column does not exist."""
    if not isinstance(name, str):
        raise OpError("VALIDATION_FAILED", "column names must be strings")
    for cname, ctype in cols:
        if cname == name:
            return ctype
    names = [c for c, _ in cols][:30]
    raise OpError("VALIDATION_FAILED", f"unknown column '{name}'; columns: {names}")


def to_float(value: Any, column: str) -> float | None:
    """Numeric conversion that fails loudly instead of coercing silently."""
    if value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        raise OpError("VALIDATION_FAILED", f"column '{column}' contains non-numeric values") from None
