"""Safe arithmetic formulas. Parsed with `ast` against a whitelist; user text is never executed."""
from __future__ import annotations

import ast
import math
from functools import lru_cache
from typing import Mapping

MAX_LENGTH = 300
_BIN = {ast.Add: lambda a, b: a + b, ast.Sub: lambda a, b: a - b, ast.Mult: lambda a, b: a * b, ast.Div: lambda a, b: a / b}


class FormulaError(ValueError):
    pass


@lru_cache(maxsize=1024)
def parse(formula: str) -> ast.expr:
    if not formula or len(formula) > MAX_LENGTH:
        raise FormulaError(f"Formula must be 1-{MAX_LENGTH} characters.")
    try:
        tree = ast.parse(formula, mode="eval").body
    except (SyntaxError, ValueError, RecursionError) as e:
        raise FormulaError(f"Cannot parse formula '{formula}'.") from e
    for node in ast.walk(tree):
        ok = (
            (isinstance(node, ast.BinOp) and type(node.op) in _BIN)
            or (isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub))
            or (isinstance(node, ast.Constant) and type(node.value) in (int, float))
            or isinstance(node, (ast.Name, ast.Load, ast.USub, *_BIN))
        )
        if not ok:
            raise FormulaError(f"'{type(node).__name__}' is not allowed. Use names, numbers, + - * / and parentheses.")
    return tree


def names(formula: str) -> list[str]:
    return sorted({n.id for n in ast.walk(parse(formula)) if isinstance(n, ast.Name)})


def evaluate(formula: str, values: Mapping[str, float | None]) -> float | None:
    """None when an input is unknown or a denominator is zero: 'cannot be computed', never 0."""
    def ev(n: ast.expr) -> float | None:
        if isinstance(n, ast.Constant):
            return float(n.value)
        if isinstance(n, ast.Name):
            v = values.get(n.id)
            return None if v is None or not math.isfinite(v) else float(v)
        if isinstance(n, ast.UnaryOp):
            v = ev(n.operand)
            return None if v is None else -v
        a, b = ev(n.left), ev(n.right)
        if a is None or b is None or (isinstance(n.op, ast.Div) and b == 0):
            return None
        return _BIN[type(n.op)](a, b)

    out = ev(parse(formula))
    return out if out is not None and math.isfinite(out) else None
