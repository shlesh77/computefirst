"""Tabular operations: profile, aggregate and read-only SQL."""

from __future__ import annotations

from . import config
from .context import Ctx, Op, Outcome
from .db import qid, query
from .errors import OpError
from .security import validate_select_sql
from .tabular import NUMERIC_TYPE, check_column, columns, open_table

AGG_SQL = {
    "count": "count({c})",
    "sum": "sum({c})",
    "mean": "avg({c})",
    "min": "min({c})",
    "max": "max({c})",
    "median": "median({c})",
    "stddev": "stddev_samp({c})",
}
NUMERIC_FNS = {"sum", "mean", "median", "stddev"}
DEFAULT_GROUP_LIMIT = 100


def profile(ctx: Ctx) -> Outcome:
    con, info = open_table(ctx)
    cols = columns(con)
    n = query(con, "SELECT count(*) FROM data")[1][0][0]
    missing = query(
        con, "SELECT " + ", ".join(f"count(*) - count({qid(c)})" for c, _ in cols) + " FROM data"
    )[1][0]
    duplicates = n - query(con, "SELECT count(*) FROM (SELECT DISTINCT * FROM data)")[1][0][0]
    sample_cols, sample_rows = query(con, f"SELECT * FROM data LIMIT {ctx.row_limit}")
    column_info = [{"name": c, "type": t, "missing": int(m)} for (c, t), m in zip(cols, missing, strict=False)]
    warnings = list(info["warnings"])
    if duplicates:
        warnings.append(f"{duplicates} duplicate rows")
    with_missing = [str(c["name"]) for c in column_info if c["missing"]]
    if with_missing:
        warnings.append("missing values in: " + ", ".join(with_missing[:20]))
    result: dict[str, object] = {
        "rows": n,
        "columns": column_info,
        "duplicate_rows": duplicates,
        "sample": {"columns": sample_cols, "rows": sample_rows},
    }
    if info["sheets"] is not None:
        result.update(sheet=info["sheet"], sheets=info["sheets"])
    checks = ["row and missing counts via SQL", "duplicates = rows - distinct rows", *info["checks"]]
    return Outcome(result, checks, warnings, "internal")


def aggregate(ctx: Ctx) -> Outcome:
    con, info = open_table(ctx)
    cols = columns(con)
    group_by = ctx.args["group_by"] or []
    metrics = ctx.args["metrics"]
    if not isinstance(group_by, list) or not all(isinstance(g, str) for g in group_by):
        raise OpError("VALIDATION_FAILED", "group_by must be a list of column names")
    if not metrics or len(metrics) > 20:
        raise OpError("VALIDATION_FAILED", "metrics needs between 1 and 20 items")
    for g in group_by:
        check_column(cols, g)
    limit = DEFAULT_GROUP_LIMIT if ctx.args["limit"] is None else ctx.args["limit"]
    if not 1 <= limit <= config.MAX_GROUPS:
        raise OpError("VALIDATION_FAILED", f"limit must be between 1 and {config.MAX_GROUPS}")

    selects = [qid(g) for g in group_by]
    aliases: list[str] = []
    used: list[str] = []
    warnings = list(info["warnings"])
    for i, metric in enumerate(metrics):
        if not isinstance(metric, dict) or set(metric) - {"fn", "column"}:
            raise OpError("VALIDATION_FAILED", "each metric is an object with fn and optional column")
        fn = metric.get("fn")
        column = metric.get("column")
        if fn not in AGG_SQL:
            raise OpError("VALIDATION_FAILED", f"fn must be one of {sorted(AGG_SQL)}")
        if column is None:
            if fn != "count":
                raise OpError("VALIDATION_FAILED", f"{fn} needs a column")
            expr, alias = "count(*)", "count_rows"
        else:
            ctype = check_column(cols, column)
            if fn in NUMERIC_FNS and not NUMERIC_TYPE.search(ctype):
                raise OpError("VALIDATION_FAILED", f"{fn} needs a numeric column; '{column}' is {ctype}")
            expr = AGG_SQL[fn].format(c=qid(column))
            alias = f"{fn}_{column}"
            if column not in used:
                used.append(column)
        if alias in aliases:
            alias = f"{alias}_{i}"
        aliases.append(alias)
        selects.append(f"{expr} AS {qid(alias)}")

    if used:
        missing = query(
            con, "SELECT " + ", ".join(f"count(*) - count({qid(c)})" for c in used) + " FROM data"
        )[1][0]
        for column, m in zip(used, missing, strict=False):
            if m:
                warnings.append(f"{column}: {m} missing values excluded from aggregates")

    sql = "SELECT " + ", ".join(selects) + " FROM data"
    if group_by:
        group_sql = ", ".join(qid(g) for g in group_by)
        sql += f" GROUP BY {group_sql} ORDER BY {group_sql}"
    sql += f" LIMIT {limit + 1}"
    out_cols, rows = query(con, sql)
    truncated = len(rows) > limit
    rows = rows[:limit]
    if truncated:
        warnings.append(f"more than {limit} groups; raise limit (max {config.MAX_GROUPS}) or filter")
    rows_read = query(con, "SELECT count(*) FROM data")[1][0][0]
    result = {"columns": out_cols, "rows": rows, "truncated": truncated, "rows_read": rows_read}
    return Outcome(
        result,
        ["aggregates computed in SQL", "NULLs skipped by SQL aggregates and counted"],
        warnings,
        "internal",
    )


def sql(ctx: Ctx) -> Outcome:
    text = validate_select_sql(ctx.args["sql"])
    limit = ctx.row_limit if ctx.args["limit"] is None else ctx.args["limit"]
    if not 1 <= limit <= 1000:
        raise OpError("VALIDATION_FAILED", "limit must be between 1 and 1000")
    con, info = open_table(ctx)
    out_cols, rows = query(con, f"SELECT * FROM ({text}) AS q LIMIT {limit + 1}")
    truncated = len(rows) > limit
    rows = rows[:limit]
    warnings = list(info["warnings"])
    if truncated:
        warnings.append(f"result truncated to {limit} rows; use a narrower query or raise limit")
    result = {"columns": out_cols, "rows": rows, "truncated": truncated}
    checks = ["single read-only SELECT validated", "external access disabled before query", *info["checks"]]
    return Outcome(result, checks, warnings, "internal")


_SHEET = ("str", False, None)
_PATH = ("str", True, None)

OPS = [
    Op(
        name="data.profile",
        fn=profile,
        params={"path": _PATH, "sheet": _SHEET},
        summary="Row count, columns and types, missing and duplicate rows, small sample.",
        file_params=("path",),
    ),
    Op(
        name="data.aggregate",
        fn=aggregate,
        params={
            "path": _PATH,
            "sheet": _SHEET,
            "group_by": ("list", False, None),
            "metrics": ("list", True, None),
            "limit": ("int", False, None),
        },
        summary="Group and aggregate: metrics are {fn: count|sum|mean|min|max|median|stddev, column}.",
        file_params=("path",),
    ),
    Op(
        name="data.sql",
        fn=sql,
        params={"path": _PATH, "sql": ("str", True, None), "sheet": _SHEET, "limit": ("int", False, None)},
        summary="Read-only SELECT over table `data` (one statement, no comments or ';').",
        file_params=("path",),
    ),
]
