"""Math operations: exact evaluation, simplify, derivative, limit, and equation solving with checks."""

from __future__ import annotations

import sympy as sp

from .context import Ctx, Op, Outcome
from .errors import OpError
from .mathparse import parse, parse_symbol_name


def _numeric(expr: sp.Expr) -> float | str | None:
    if expr.free_symbols:
        return None
    value = sp.N(expr, 15)
    if value.is_real and value.is_finite:
        return float(value)
    return str(value)


def _lambdas(expr: sp.Expr, var: sp.Symbol):
    others = {s: sp.Rational(1, 2) for s in expr.free_symbols if s != var}
    return sp.lambdify(var, expr.subs(others), "math")


def _derivative_check(expr: sp.Expr, var: sp.Symbol, derivative: sp.Expr) -> bool | None:
    """Compare the symbolic derivative with a central difference at several points."""
    try:
        f = _lambdas(expr, var)
        d = _lambdas(derivative, var)
    except Exception:  # noqa: BLE001 - if lambdify fails the check does not apply
        return None
    checked = 0
    h = 1e-6
    for point in (0.7, 1.3, 2.1):
        try:
            numeric = (f(point + h) - f(point - h)) / (2 * h)
            symbolic = d(point)
        except (ValueError, ZeroDivisionError, OverflowError, TypeError):
            continue
        checked += 1
        if abs(numeric - symbolic) > 1e-4 * (1 + abs(symbolic)):
            return False
    return True if checked else None


def _limit_check(expr: sp.Expr, var: sp.Symbol, point: sp.Expr, value: sp.Expr) -> bool | None:
    if not value.is_real or not value.is_finite or point.free_symbols or not point.is_real:
        return None
    try:
        f = _lambdas(expr, var)
        pt = float(point)
        left = f(pt - 1e-7)
        right = f(pt + 1e-7)
        target = float(value)
    except (ValueError, ZeroDivisionError, OverflowError, TypeError):
        return None
    if abs(left - right) > 1e-4 * (1 + abs(target)):
        return None  # two-sided limit does not look finite numerically
    return abs(target - (left + right) / 2) <= 1e-4 * (1 + abs(target))


def evaluate(ctx: Ctx) -> Outcome:
    expr = parse(ctx.args["expression"])
    mode = ctx.args["mode"]
    if mode not in ("eval", "simplify", "diff", "limit"):
        raise OpError("VALIDATION_FAILED", "mode must be eval, simplify, diff or limit")
    var = sp.Symbol(parse_symbol_name(ctx.args["variable"]))
    warnings: list[str] = []
    checks = ["expression parsed by AST whitelist (no eval)"]
    verification = "internal"
    if mode == "eval":
        value = expr
    elif mode == "simplify":
        value = sp.simplify(expr)
        checks.append("sympy.simplify")
    elif mode == "diff":
        value = sp.diff(expr, var)
        outcome = _derivative_check(expr, var, value)
        checks.append("symbolic derivative vs central finite difference at 3 points")
        if outcome is None:
            verification = "partial"
            warnings.append("finite-difference check not applicable")
        elif outcome:
            verification = "independent"
        else:
            verification = "unverified"
            warnings.append("finite-difference check disagrees; do not trust this derivative")
    else:
        point = parse(ctx.args["point"])
        value = sp.limit(expr, var, point)
        outcome = _limit_check(expr, var, point, value)
        checks.append("two-sided numeric approach at point +/- 1e-7")
        if outcome is None:
            verification = "partial"
            warnings.append("numeric limit check not applicable (symbolic point or infinite limit)")
        elif outcome:
            verification = "independent"
        else:
            verification = "unverified"
            warnings.append("numeric limit check disagrees; verify manually")
    result = {
        "exact": sp.sstr(value),
        "numeric": _numeric(value),
        "free_symbols": sorted(str(s) for s in value.free_symbols),
    }
    return Outcome(result, checks, warnings, verification)


def solve(ctx: Ctx) -> Outcome:
    equation = ctx.args["equation"]
    if equation.count("=") > 1:
        raise OpError("VALIDATION_FAILED", "equation may contain at most one '='")
    if "=" in equation:
        left, right = equation.split("=", 1)
        expr = parse(left) - parse(right)
    else:
        expr = parse(equation)
    name = parse_symbol_name(ctx.args["variable"])
    var = sp.Symbol(name)
    warnings: list[str] = []
    if var not in expr.free_symbols:
        warnings.append(f"'{name}' does not appear in the equation")
        return Outcome({"variable": name, "roots": [], "count": 0}, ["variable check"], warnings, "internal")
    roots = list(sp.solve(expr, var))
    if len(roots) > 50:
        warnings.append(f"{len(roots)} roots; showing the first 50")
        roots = roots[:50]
    records = []
    all_ok = True
    any_symbolic = False
    for root in roots:
        residual = sp.simplify(expr.subs(var, root))
        if residual == 0:
            ok: bool | None = True
        else:
            try:
                ok = abs(complex(sp.N(residual, 30))) < 1e-9
            except TypeError:
                ok = None
        if ok is None:
            any_symbolic = True
        elif not ok:
            all_ok = False
        numeric = _numeric(root)
        records.append({"value": sp.sstr(root), "numeric": numeric, "residual_ok": ok})
    parameters = sorted(str(s) for s in expr.free_symbols if s != var)
    result = {"variable": name, "roots": records, "count": len(records), "parameters": parameters}
    checks = ["each root substituted back into the equation (residual check)"]
    if not all_ok:
        warnings.append("at least one root fails the residual check")
        return Outcome(result, checks, warnings, "unverified", status="VALIDATION_FAILED")
    verification = "partial" if any_symbolic else "internal"
    if any_symbolic:
        warnings.append("some residuals are symbolic in parameters and were not numerically checked")
    return Outcome(result, checks, warnings, verification)


OPS = [
    Op(
        name="math.eval",
        fn=evaluate,
        params={
            "expression": ("str", True, None),
            "mode": ("str", False, "eval"),
            "variable": ("str", False, "x"),
            "point": ("str", False, "0"),
        },
        summary="Exact math. mode: eval | simplify | diff | limit (point=value). Operators + - * / ^, functions sqrt exp log ln sin cos tan asin acos atan abs; constants pi, e.",
    ),
    Op(
        name="math.solve",
        fn=solve,
        params={"equation": ("str", True, None), "variable": ("str", False, "x")},
        summary="Solve lhs = rhs (or expr = 0) for a variable; every root is substituted back.",
    ),
]
