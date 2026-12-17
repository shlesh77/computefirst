"""Safe expression parser. Walks a validated Python AST and builds SymPy objects.

No eval, no exec, no attribute access. Only numbers, symbols, the constants below,
the arithmetic operators, and a fixed set of one-argument functions are accepted.
"""

from __future__ import annotations

import ast
import re

import sympy as sp

from . import config
from .errors import OpError

_IDENT = re.compile(r"[A-Za-z][A-Za-z0-9_]{0,15}")
FUNCS = {
    "sqrt": sp.sqrt,
    "exp": sp.exp,
    "log": sp.log,
    "ln": sp.log,
    "sin": sp.sin,
    "cos": sp.cos,
    "tan": sp.tan,
    "asin": sp.asin,
    "acos": sp.acos,
    "atan": sp.atan,
    "abs": sp.Abs,
}
CONSTS = {"pi": sp.pi, "e": sp.E}
MAX_EXPONENT = 1000
_BINARY = {
    ast.Add: lambda a, b: a + b,
    ast.Sub: lambda a, b: a - b,
    ast.Mult: lambda a, b: a * b,
    ast.Div: lambda a, b: a / b,
    ast.Pow: lambda a, b: a**b,
}


def _bad(message: str) -> OpError:
    return OpError("VALIDATION_FAILED", message)


def parse_symbol_name(name: object) -> str:
    if not isinstance(name, str) or not _IDENT.fullmatch(name):
        raise _bad("variable name must be a letter followed by up to 15 letters, digits or _")
    if name in FUNCS or name in CONSTS:
        raise _bad(f"'{name}' is reserved")
    return name


def parse(text: object) -> sp.Expr:
    if not isinstance(text, str) or not text.strip():
        raise _bad("expression is empty")
    if len(text) > config.MAX_EXPR_CHARS:
        raise _bad("expression is too long")
    source = text.replace("^", "**").strip()
    try:
        tree = ast.parse(source, mode="eval")
    except SyntaxError:
        raise _bad("syntax error in expression") from None
    return _walk(tree.body)


def _walk(node: ast.AST) -> sp.Expr:
    if isinstance(node, ast.Constant):
        value = node.value
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise _bad("only numeric constants are allowed")
        if isinstance(value, int):
            return sp.Integer(value)
        try:
            return sp.Rational(str(value))
        except (TypeError, ValueError):
            return sp.Float(value)
    if isinstance(node, ast.Name):
        if node.id in CONSTS:
            return CONSTS[node.id]
        return sp.Symbol(parse_symbol_name(node.id))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        operand = _walk(node.operand)
        return -operand if isinstance(node.op, ast.USub) else operand
    if isinstance(node, ast.BinOp) and type(node.op) in _BINARY:
        left = _walk(node.left)
        right = _walk(node.right)
        if isinstance(node.op, ast.Pow) and right.is_number and abs(right) > MAX_EXPONENT:
            raise _bad(f"exponent larger than {MAX_EXPONENT} is not allowed")
        return _BINARY[type(node.op)](left, right)
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id in FUNCS
        and len(node.args) == 1
        and not node.keywords
    ):
        return FUNCS[node.func.id](_walk(node.args[0]))
    raise _bad(f"unsupported syntax in expression: {type(node).__name__}")
