"""Safe AST arithmetic evaluator. No eval(), names, calls, or huge exponents."""

from __future__ import annotations

import ast
import operator
import re
from decimal import Decimal, InvalidOperation, localcontext
from typing import Any

from pydantic import BaseModel, Field

from app.tools.registry import tool

MAX_EXPONENT = 12
MAX_NODES = 40
MAX_ABS = Decimal("1e18")

BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
}
UNARY_OPS = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
}


class CalcArgs(BaseModel):
    expression: str = Field(..., min_length=1, max_length=200)


class MathError(ValueError):
    pass


def _to_decimal(value: Any) -> Decimal:
    if isinstance(value, Decimal):
        return value
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise MathError("unsupported numeric value")
    try:
        return Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise MathError("invalid number") from exc


def _eval(node: ast.AST, depth: int = 0) -> Decimal:
    if depth > MAX_NODES:
        raise MathError("expression is too complex")
    if isinstance(node, ast.Expression):
        return _eval(node.body, depth + 1)
    if isinstance(node, ast.Constant):
        if isinstance(node.value, bool) or not isinstance(node.value, (int, float)):
            raise MathError("only numbers are allowed")
        return _to_decimal(node.value)
    if isinstance(node, ast.UnaryOp) and type(node.op) in UNARY_OPS:
        return UNARY_OPS[type(node.op)](_eval(node.operand, depth + 1))
    if isinstance(node, ast.BinOp) and type(node.op) in BIN_OPS:
        left = _eval(node.left, depth + 1)
        right = _eval(node.right, depth + 1)
        if isinstance(node.op, ast.Pow):
            if right != right.to_integral_value():
                raise MathError("exponent must be an integer")
            exp = int(right)
            if abs(exp) > MAX_EXPONENT:
                raise MathError("exponent is too large")
            if left == 0 and exp < 0:
                raise MathError("division by zero")
        if isinstance(node.op, (ast.Div, ast.FloorDiv, ast.Mod)) and right == 0:
            raise MathError("division by zero")
        with localcontext() as ctx:
            ctx.prec = 28
            result = BIN_OPS[type(node.op)](left, right)
        result = _to_decimal(result)
        if abs(result) > MAX_ABS:
            raise MathError("result is too large")
        return result
    raise MathError("unsupported expression")


_MOD_RE = re.compile(r"(?<=\d)\s*mod\s*(?=\d)|\bmod\b", re.IGNORECASE)


def safe_eval(expression: str) -> Decimal:
    text = (expression or "").strip()
    if not text:
        raise MathError("empty expression")
    if len(text) > 200:
        raise MathError("expression is too long")
    # Small models often emit "2 mod 1" instead of Python's % operator.
    text = _MOD_RE.sub("%", text)
    try:
        tree = ast.parse(text, mode="eval")
    except SyntaxError as exc:
        raise MathError("could not parse expression") from exc
    for node in ast.walk(tree):
        if isinstance(
            node,
            (
                ast.Call,
                ast.Attribute,
                ast.Name,
                ast.Subscript,
                ast.Lambda,
                ast.List,
                ast.Dict,
                ast.Set,
                ast.Tuple,
                ast.Compare,
                ast.BoolOp,
                ast.IfExp,
            ),
        ):
            raise MathError("only arithmetic is allowed")
    return _eval(tree)


def format_decimal(value: Decimal) -> str:
    normalized = value.normalize()
    text = format(normalized, "f")
    if "." in text:
        text = text.rstrip("0").rstrip(".")
    return text or "0"


@tool(
    name="calculate",
    description="Evaluate a basic arithmetic expression. Use this for every numeric calculation.",
    pack="math",
    args_model=CalcArgs,
    priority=10,
)
def calculate(args: CalcArgs, ctx: dict[str, Any]) -> dict[str, Any]:
    try:
        value = safe_eval(args.expression)
    except MathError as exc:
        return {"status": "error", "error": str(exc)}
    return {
        "status": "ok",
        "expression": args.expression,
        "result": format_decimal(value),
    }
