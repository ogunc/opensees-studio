"""The ``expr`` of an imported Tcl script, with Tcl's arithmetic.

Split from :mod:`services.tcl_import`. Tcl is interpreted, never executed:
an expression is parsed by :mod:`ast`, checked against a short list of nodes
and functions, and evaluated without builtins. ``/`` of two integers is an
integer division (towards minus infinity), ``^`` is a bitwise XOR, ``**`` a
power with a bounded integer exponent, and a float result keeps its point as
Tcl prints it. Conditions mypy's grammar rejects (``$kind == "quad"``) fall
back to :func:`string_expression`.
"""

from __future__ import annotations

import ast
import math
import re
from typing import Any

#: Tcl operators Python spells differently.
_OPERATOR_WORDS = (
    (re.compile(r"\beq\b"), "=="),
    (re.compile(r"\bne\b"), "!="),
    (re.compile(r"\btrue\b"), "1"),
    (re.compile(r"\bfalse\b"), "0"),
)

#: Largest integer exponent ``**`` and ``pow`` take: Python integers have no
#: bound, so ``9**9**9`` would keep the import busy for minutes.
_MAX_INT_EXPONENT = 1024


def _tcl_div(a: Any, b: Any) -> Any:
    """Tcl ``/``: integer division (towards minus infinity) when both are integers."""
    if isinstance(a, int) and isinstance(b, int):
        return a // b
    return a / b


def _tcl_pow(a: Any, b: Any) -> Any:
    """Tcl ``**`` and ``pow``: refuses an integer power too large to be a model input."""
    if isinstance(b, int) and abs(b) > _MAX_INT_EXPONENT and abs(a) > 1:
        raise OverflowError("exponent too large")
    return a**b


def _tcl_round(x: float) -> int:
    """Tcl ``round``: halves away from zero (Python's ``round`` goes to even)."""
    return math.floor(x + 0.5) if x >= 0 else -math.floor(-x + 0.5)


_ALLOWED_FUNCTIONS: dict[str, Any] = {
    "abs": abs,
    "acos": math.acos,
    "asin": math.asin,
    "atan": math.atan,
    "atan2": math.atan2,
    "ceil": lambda x: float(math.ceil(x)),
    "cos": math.cos,
    "cosh": math.cosh,
    "double": float,
    "entier": int,
    "exp": math.exp,
    "floor": lambda x: float(math.floor(x)),
    "fmod": math.fmod,
    "hypot": math.hypot,
    "int": int,
    "log": math.log,
    "log10": math.log10,
    "max": max,
    "min": min,
    "pow": lambda a, b: float(_tcl_pow(a, b)),
    "round": _tcl_round,
    "sin": math.sin,
    "sinh": math.sinh,
    "sqrt": math.sqrt,
    "tan": math.tan,
    "tanh": math.tanh,
    "wide": int,
}

_ALLOWED_NODES = (
    ast.Expression,
    ast.BinOp,
    ast.UnaryOp,
    ast.Constant,
    ast.Call,
    ast.Name,
    ast.Load,
    ast.Add,
    ast.Sub,
    ast.Mult,
    ast.Div,
    ast.FloorDiv,
    ast.Mod,
    ast.Pow,
    ast.BitXor,
    ast.USub,
    ast.UAdd,
    ast.Compare,
    ast.Eq,
    ast.NotEq,
    ast.Lt,
    ast.LtE,
    ast.Gt,
    ast.GtE,
    ast.BoolOp,
    ast.And,
    ast.Or,
    ast.UnaryOp,
    ast.Not,
)


def arithmetic(text: str) -> str:
    """Evaluate the arithmetic subset of Tcl ``expr`` without ``eval``."""
    expression = text.strip()
    if not expression:
        return ""
    expression = re.sub(r"&&", " and ", expression)
    expression = re.sub(r"\|\|", " or ", expression)
    expression = re.sub(r"!(?!=)", " not ", expression)
    for pattern, replacement in _OPERATOR_WORDS:
        expression = pattern.sub(replacement, expression)
    try:
        tree = ast.parse(expression, mode="eval")
    except SyntaxError:
        return string_expression(expression)
    for node in ast.walk(tree):
        if not isinstance(node, _ALLOWED_NODES):
            return string_expression(expression)
        if isinstance(node, ast.Call) and (
            not isinstance(node.func, ast.Name) or node.func.id not in _ALLOWED_FUNCTIONS
        ):
            return string_expression(expression)
        if isinstance(node, ast.Name) and node.id not in _ALLOWED_FUNCTIONS:
            return string_expression(expression)
    tree = ast.fix_missing_locations(_TclOperators().visit(tree))
    try:
        result = eval(compile(tree, "<expr>", "eval"), {"__builtins__": {}}, _EVAL_NAMES)
    except (ArithmeticError, ValueError, TypeError):
        return string_expression(expression)
    if isinstance(result, bool):
        return "1" if result else "0"
    # A float keeps its point ("6.0"), as Tcl prints it, so a later division
    # by an integer stays a float division; a command argument that wants a
    # whole number takes "6.0" as 6 (whole_number).
    return repr(result) if isinstance(result, float) else str(result)


class _TclOperators(ast.NodeTransformer):
    """``a / b`` and ``a ** b`` with Tcl's meaning (:func:`_tcl_div`, :func:`_tcl_pow`)."""

    def visit_BinOp(self, node: ast.BinOp) -> ast.AST:
        self.generic_visit(node)
        helper = {ast.Div: "_tcl_div", ast.Pow: "_tcl_pow"}.get(type(node.op))
        if helper is None:
            return node
        return ast.Call(
            func=ast.Name(id=helper, ctx=ast.Load()), args=[node.left, node.right], keywords=[]
        )


_EVAL_NAMES: dict[str, Any] = {**_ALLOWED_FUNCTIONS, "_tcl_div": _tcl_div, "_tcl_pow": _tcl_pow}


def whole_number(text: str) -> str:
    """``"6.0"`` as ``"6"``: a float result that is a whole number, for a command argument.

    ``expr`` keeps a float's point the way Tcl does; OpenSees takes ``6.0``
    where it wants a tag, so a command word that reads as a whole float is
    passed on as the integer. Anything else is left as it is.
    """
    if "." not in text and "e" not in text.lower():
        return text
    try:
        value = float(text)
    except ValueError:
        return text
    if math.isfinite(value) and value.is_integer() and abs(value) < 2**53:
        return str(int(value))
    return text


def strip_quotes(text: str) -> str:
    value = text.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {'"', "'"}:
        return value[1:-1]
    return value


def string_expression(text: str) -> str:
    """Tcl conditions such as ``$kind == "quad"``, which mypy's grammar rejects."""
    expression = text.strip()
    for separator, want_all in (("||", False), ("&&", True)):
        if separator in expression:
            parts = [truth(arithmetic(part)) for part in expression.split(separator)]
            return "1" if (all(parts) if want_all else any(parts)) else "0"
    if expression.startswith("!") and not expression.startswith("!="):
        return "0" if truth(arithmetic(expression[1:])) else "1"
    match = re.match(r"^(.*?)\s*(==|!=|eq|ne)\s*(.*)$", expression)
    if match is None:
        return text.strip()
    left = strip_quotes(match.group(1))
    right = strip_quotes(match.group(3))
    try:
        equal = float(left) == float(right)
    except ValueError:
        equal = left == right
    positive = match.group(2) in {"==", "eq"}
    return "1" if equal == positive else "0"


def truth(value: str) -> bool:
    try:
        return float(value) != 0.0
    except ValueError:
        return value.strip().lower() in {"true", "yes"}


def is_on(value: str) -> bool:
    try:
        return float(value) != 0.0
    except ValueError:
        return value.strip().lower() in {"true", "yes"}
