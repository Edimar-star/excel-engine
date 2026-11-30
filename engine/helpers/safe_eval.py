"""
Safe AST-based expression evaluator for pandas Series operations.
Replaces pd.eval(..., engine="python") to prevent arbitrary code execution (RCE)
when evaluating user-provided YAML rules in public web demos.
"""
from __future__ import annotations
import ast
import operator
from typing import Any, Mapping

_BIN_OPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
    ast.BitAnd: operator.and_,
    ast.BitOr: operator.or_,
}

_UNARY_OPS = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
    ast.Invert: operator.invert,
}

_CMP_OPS = {
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
}


class UnsafeExpressionError(ValueError):
    """Raised when an expression contains disallowed syntax or identifiers."""


def safe_eval_expression(expression: str, context: Mapping[str, Any]) -> Any:
    if not isinstance(expression, str) or not expression.strip():
        raise UnsafeExpressionError("Expression must be a non-empty string")
    if len(expression) > 256:
        raise UnsafeExpressionError("Expression exceeds maximum allowed length (256)")

    try:
        tree = ast.parse(expression, mode="eval")
    except SyntaxError as exc:
        raise UnsafeExpressionError(f"Invalid expression syntax: {expression}") from exc

    return _eval_node(tree.body, context)


def _eval_node(node: ast.AST, context: Mapping[str, Any]) -> Any:
    if isinstance(node, ast.Constant):
        if isinstance(node.value, (int, float, str, bool)) or node.value is None:
            return node.value
        raise UnsafeExpressionError(f"Unsupported constant type: {type(node.value).__name__}")

    if isinstance(node, ast.Name):
        if node.id not in context:
            raise UnsafeExpressionError(f"Unknown or disallowed identifier: '{node.id}'")
        return context[node.id]

    if isinstance(node, ast.UnaryOp):
        op_fn = _UNARY_OPS.get(type(node.op))
        if op_fn is None:
            raise UnsafeExpressionError(f"Unsupported unary operator: {type(node.op).__name__}")
        return op_fn(_eval_node(node.operand, context))

    if isinstance(node, ast.BinOp):
        op_fn = _BIN_OPS.get(type(node.op))
        if op_fn is None:
            raise UnsafeExpressionError(f"Unsupported binary operator: {type(node.op).__name__}")
        return op_fn(_eval_node(node.left, context), _eval_node(node.right, context))

    if isinstance(node, ast.BoolOp):
        values = [_eval_node(v, context) for v in node.values]
        acc = values[0]
        comb = operator.and_ if isinstance(node.op, ast.And) else operator.or_
        for val in values[1:]:
            acc = comb(acc, val)
        return acc

    if isinstance(node, ast.Compare):
        left = _eval_node(node.left, context)
        combined = None
        for op_node, comparator in zip(node.ops, node.comparators):
            op_fn = _CMP_OPS.get(type(op_node))
            if op_fn is None:
                raise UnsafeExpressionError(f"Unsupported comparison operator: {type(op_node).__name__}")
            right = _eval_node(comparator, context)
            step_res = op_fn(left, right)
            combined = step_res if combined is None else (combined & step_res)
            left = right
        return combined

    raise UnsafeExpressionError(f"Disallowed expression construct: {type(node).__name__}")