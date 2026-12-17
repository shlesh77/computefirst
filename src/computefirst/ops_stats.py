"""Statistics: descriptives (stdlib), t-tests and chi-square (scipy), OLS (statsmodels).

Each result is cross-checked against a second implementation where one exists.
"""

from __future__ import annotations

import math
import statistics
from typing import Any

from .context import Ctx, Op, Outcome
from .db import qid, query
from .errors import OpError
from .tabular import check_column, columns, open_table, to_float


def _require_stats() -> tuple[Any, Any, Any]:
    try:
        import numpy as np
        import scipy.stats as st
        import statsmodels.api as sm
    except ImportError:
        raise OpError(
            "UNSUPPORTED", "statistics extra not installed; run: pip install 'computefirst[stats]'"
        ) from None
    return np, st, sm


def describe(ctx: Ctx) -> Outcome:
    con, info = open_table(ctx)
    cols = columns(con)
    name = ctx.args["column"]
    check_column(cols, name)
    c = qid(name)
    sql = (
        "SELECT count(v), count(*) - count(c), count(c) - count(v), avg(v), stddev_samp(v), min(v), "
        "quantile_cont(v, 0.25), median(v), quantile_cont(v, 0.75), max(v) FROM "
        f"(SELECT {c} AS c, try_cast({c} AS DOUBLE) AS v FROM data)"
    )
    n, missing, non_numeric, mean, sd, lo, p25, med, p75, hi = query(con, sql)[1][0]
    if non_numeric:
        raise OpError("VALIDATION_FAILED", f"column '{name}' has {non_numeric} non-numeric values")
    values = [
        float(r[0]) for r in query(con, f"SELECT try_cast({c} AS DOUBLE) FROM data")[1] if r[0] is not None
    ]
    warnings = list(info["warnings"])
    verification = "internal"
    if len(values) >= 2:
        ref_mean = statistics.fmean(values)
        ref_sd = statistics.stdev(values)
        quartiles = statistics.quantiles(values, n=4, method="inclusive")
        agree = (
            math.isclose(ref_mean, mean, rel_tol=1e-9, abs_tol=1e-12)
            and math.isclose(ref_sd, sd, rel_tol=1e-9, abs_tol=1e-12)
            and math.isclose(quartiles[1], med, rel_tol=1e-9, abs_tol=1e-12)
        )
        verification = "independent" if agree else "unverified"
    if missing:
        warnings.append(f"{missing} missing values excluded")
    result = {
        "column": name,
        "n": n,
        "missing": missing,
        "mean": mean,
        "sd": sd,
        "min": lo,
        "p25": p25,
        "median": med,
        "p75": p75,
        "max": hi,
    }
    return Outcome(
        result, ["SQL aggregates", "cross-checked with Python statistics module"], warnings, verification
    )


def _one_sample(
    values: list[float], mu: float, name: str, warnings: list[str], info: dict[str, Any]
) -> Outcome:
    _, st, _ = _require_stats()
    n = len(values)
    if n < 2:
        raise OpError("VALIDATION_FAILED", "need at least 2 non-missing values")
    mean = statistics.fmean(values)
    var = statistics.variance(values)
    if var == 0:
        raise OpError("VALIDATION_FAILED", "zero variance; t-test undefined")
    se = math.sqrt(var / n)
    t = (mean - mu) / se
    df = n - 1
    p = 2 * st.t.sf(abs(t), df)
    half = st.t.ppf(0.975, df) * se
    cross = st.ttest_1samp(values, mu)
    agree = abs(float(cross.pvalue) - p) <= 1e-9 * (1 + p)
    result = {
        "test": "one_sample_t",
        "column": name,
        "n": n,
        "mean": mean,
        "mu": mu,
        "t": t,
        "df": df,
        "p_value": p,
        "ci95": [mean - half, mean + half],
    }
    status = None if agree else "VALIDATION_FAILED"
    verification = "independent" if agree else "unverified"
    return Outcome(
        result, ["t statistic by formula, p-value cross-checked with scipy"], warnings, verification, status
    )


def ttest(ctx: Ctx) -> Outcome:
    con, info = open_table(ctx)
    cols = columns(con)
    name = ctx.args["column"]
    check_column(cols, name)
    mu = float(ctx.args["mu"])
    warnings = list(info["warnings"])
    group = ctx.args["group"]
    if group is None:
        _, rows = query(con, f"SELECT {qid(name)} FROM data")
        values = [v for v in (to_float(r[0], name) for r in rows) if v is not None]
        return _one_sample(values, mu, name, warnings, info)

    check_column(cols, group)
    _, rows = query(con, f"SELECT {qid(name)}, CAST({qid(group)} AS VARCHAR) FROM data")
    levels = sorted({r[1] for r in rows if r[1] is not None})
    a, b = ctx.args["group_a"], ctx.args["group_b"]
    if a is None or b is None:
        if len(levels) != 2:
            raise OpError(
                "VALIDATION_FAILED", f"group column has {len(levels)} levels; pass group_a and group_b"
            )
        a, b = levels
    x = [v for v, g in ((to_float(r[0], name), r[1]) for r in rows) if g == a and v is not None]
    y = [v for v, g in ((to_float(r[0], name), r[1]) for r in rows) if g == b and v is not None]
    if len(x) < 2 or len(y) < 2:
        raise OpError("VALIDATION_FAILED", "each group needs at least 2 non-missing values")
    _, st, _ = _require_stats()
    nx, ny = len(x), len(y)
    mx, my = statistics.fmean(x), statistics.fmean(y)
    vx, vy = statistics.variance(x), statistics.variance(y)
    se2 = vx / nx + vy / ny
    if se2 == 0:
        raise OpError("VALIDATION_FAILED", "zero variance; t-test undefined")
    diff = mx - my
    t = (diff - mu) / math.sqrt(se2)
    df = se2**2 / ((vx / nx) ** 2 / (nx - 1) + (vy / ny) ** 2 / (ny - 1))
    p = 2 * st.t.sf(abs(t), df)
    half = st.t.ppf(0.975, df) * math.sqrt(se2)
    cross = st.ttest_ind(x, y, equal_var=False)
    agree = abs(float(cross.pvalue) - p) <= 1e-9 * (1 + p)
    result = {
        "test": "welch_two_sample",
        "column": name,
        "group": group,
        "group_a": {"level": a, "n": nx, "mean": mx},
        "group_b": {"level": b, "n": ny, "mean": my},
        "difference": diff,
        "mu": mu,
        "t": t,
        "df": df,
        "p_value": p,
        "ci95": [diff - half, diff + half],
    }
    status = None if agree else "VALIDATION_FAILED"
    verification = "independent" if agree else "unverified"
    return Outcome(
        result, ["Welch t by formula, p-value cross-checked with scipy"], warnings, verification, status
    )


def chi2(ctx: Ctx) -> Outcome:
    con, info = open_table(ctx)
    cols = columns(con)
    a, b = ctx.args["col_a"], ctx.args["col_b"]
    check_column(cols, a)
    check_column(cols, b)
    total = query(con, "SELECT count(*) FROM data")[1][0][0]
    _, rows = query(
        con,
        f"SELECT CAST({qid(a)} AS VARCHAR), CAST({qid(b)} AS VARCHAR), count(*) FROM data "
        f"WHERE {qid(a)} IS NOT NULL AND {qid(b)} IS NOT NULL GROUP BY 1, 2",
    )
    row_levels = sorted({r[0] for r in rows})
    col_levels = sorted({r[1] for r in rows})
    if len(row_levels) < 2 or len(col_levels) < 2:
        raise OpError("VALIDATION_FAILED", "both columns need at least 2 levels")
    if len(row_levels) > 50 or len(col_levels) > 50:
        raise OpError("VALIDATION_FAILED", "too many levels (max 50 per column)")
    ri = {v: i for i, v in enumerate(row_levels)}
    ci = {v: j for j, v in enumerate(col_levels)}
    table = [[0] * len(col_levels) for _ in row_levels]
    for r0, r1, count in rows:
        table[ri[r0]][ci[r1]] += count
    n = sum(sum(row) for row in table)
    row_sums = [sum(row) for row in table]
    col_sums = [sum(table[i][j] for i in range(len(row_levels))) for j in range(len(col_levels))]
    expected = [
        [row_sums[i] * col_sums[j] / n for j in range(len(col_levels))] for i in range(len(row_levels))
    ]
    yates = len(row_levels) == 2 and len(col_levels) == 2
    _, st, _ = _require_stats()
    statistic = 0.0
    for i in range(len(row_levels)):
        for j in range(len(col_levels)):
            deviation = abs(table[i][j] - expected[i][j])
            if yates:
                deviation = max(deviation - 0.5, 0.0)
            statistic += deviation * deviation / expected[i][j]
    df = (len(row_levels) - 1) * (len(col_levels) - 1)
    p = float(st.chi2.sf(statistic, df))
    cross = st.chi2_contingency(table, correction=yates)
    agree = abs(float(cross.statistic) - statistic) <= 1e-9 * (1 + statistic)
    small = sum(1 for i in range(len(row_levels)) for j in range(len(col_levels)) if expected[i][j] < 5)
    warnings = list(info["warnings"])
    if small:
        warnings.append(f"{small} cells have expected count below 5; chi-square approximation may be poor")
    excluded = total - n
    if excluded:
        warnings.append(f"{excluded} rows with a missing value excluded")
    result = {
        "n": n,
        "rows": row_levels,
        "cols": col_levels,
        "table": table,
        "statistic": statistic,
        "df": df,
        "p_value": p,
        "yates_correction": yates,
    }
    status = None if agree else "VALIDATION_FAILED"
    verification = "internal" if agree else "unverified"
    return Outcome(result, ["statistic by formula, cross-checked with scipy"], warnings, verification, status)


def ols(ctx: Ctx) -> Outcome:
    con, info = open_table(ctx)
    cols = columns(con)
    y, xs = ctx.args["y"], ctx.args["x"]
    if not isinstance(xs, list) or not 1 <= len(xs) <= 20 or not all(isinstance(x, str) for x in xs):
        raise OpError("VALIDATION_FAILED", "x must be a list of 1 to 20 column names")
    check_column(cols, y)
    for x in xs:
        check_column(cols, x)
    if y in xs or len(set(xs)) != len(xs):
        raise OpError("VALIDATION_FAILED", "y and x must be distinct columns")
    names_in = [y, *xs]
    _, rows = query(con, "SELECT " + ", ".join(qid(c) for c in names_in) + " FROM data")
    kept: list[list[float]] = []
    excluded = 0
    for row in rows:
        values = [to_float(v, c) for v, c in zip(row, names_in, strict=False)]
        if any(v is None for v in values):
            excluded += 1
            continue
        kept.append(values)  # type: ignore[arg-type]
    n = len(kept)
    p = len(xs) + 1
    if n <= p:
        raise OpError("VALIDATION_FAILED", f"need more than {p} complete rows; have {n}")
    np, _, sm = _require_stats()
    arr = np.array(kept, dtype=float)
    yv = arr[:, 0]
    design = np.column_stack([np.ones(n), arr[:, 1:]])
    if np.linalg.matrix_rank(design) < p:
        raise OpError(
            "VALIDATION_FAILED", "design matrix is rank deficient (collinear predictors or a constant column)"
        )
    robust = bool(ctx.args["robust"])
    fit = sm.OLS(yv, design).fit(cov_type="HC1" if robust else "nonrobust")
    reference = np.linalg.lstsq(design, yv, rcond=None)[0]
    agree = bool(np.max(np.abs(fit.params - reference)) <= 1e-8 * (1 + np.max(np.abs(reference))))
    ci = fit.conf_int()
    terms = ["const", *xs]
    coefficients = [
        {
            "term": terms[i],
            "estimate": float(fit.params[i]),
            "std_error": float(fit.bse[i]),
            "t": float(fit.tvalues[i]),
            "p_value": float(fit.pvalues[i]),
            "ci95": [float(ci[i][0]), float(ci[i][1])],
        }
        for i in range(p)
    ]
    warnings = list(info["warnings"])
    if excluded:
        warnings.append(f"{excluded} rows with missing values excluded (listwise deletion)")
    result = {
        "y": y,
        "n": n,
        "excluded_rows": excluded,
        "r_squared": float(fit.rsquared),
        "adj_r_squared": float(fit.rsquared_adj),
        "df_resid": float(fit.df_resid),
        "se": "HC1" if robust else "nonrobust",
        "coefficients": coefficients,
    }
    checks = ["OLS via statsmodels", "coefficients cross-checked with numpy least squares"]
    status = None if agree else "VALIDATION_FAILED"
    return Outcome(result, checks, warnings, "independent" if agree else "unverified", status)


_PATH = ("str", True, None)
_SHEET = ("str", False, None)

OPS = [
    Op(
        name="stats.describe",
        fn=describe,
        params={"path": _PATH, "column": ("str", True, None), "sheet": _SHEET},
        summary="Count, missing, mean, sd, quartiles, min and max of one numeric column.",
        file_params=("path",),
    ),
    Op(
        name="stats.ttest",
        fn=ttest,
        params={
            "path": _PATH,
            "column": ("str", True, None),
            "group": ("str", False, None),
            "group_a": ("str", False, None),
            "group_b": ("str", False, None),
            "mu": ("float", False, 0.0),
            "sheet": _SHEET,
        },
        summary="One-sample t-test (no group) or Welch two-sample t-test (group column). Reports df, p, 95% CI.",
        file_params=("path",),
    ),
    Op(
        name="stats.chi2",
        fn=chi2,
        params={"path": _PATH, "col_a": ("str", True, None), "col_b": ("str", True, None), "sheet": _SHEET},
        summary="Chi-square test of independence for two categorical columns; Yates correction for 2x2.",
        file_params=("path",),
    ),
    Op(
        name="stats.ols",
        fn=ols,
        params={
            "path": _PATH,
            "y": ("str", True, None),
            "x": ("list", True, None),
            "robust": ("bool", False, False),
            "sheet": _SHEET,
        },
        summary="OLS regression with listwise deletion. robust=true uses HC1 standard errors.",
        file_params=("path",),
    ),
]
