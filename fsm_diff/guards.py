"""Small typed AST language for pure integer predicates. No eval/exec."""
import ast
import operator
from functools import lru_cache

import z3


def _kind(n: ast.AST) -> type:
    if isinstance(n, ast.Constant) and type(n.value) in (bool, int):
        return type(n.value)
    if isinstance(n, ast.Name) and n.id in ("x", "y"):
        return int
    if isinstance(n, ast.UnaryOp):
        if isinstance(n.op, ast.Not) and _kind(n.operand) is bool:
            return bool
        if isinstance(n.op, ast.USub) and _kind(n.operand) is int:
            return int
    if isinstance(n, ast.BinOp) and isinstance(n.op, (ast.Add, ast.Sub)):
        if _kind(n.left) is _kind(n.right) is int:
            return int
    if isinstance(n, ast.Compare):
        if (all(isinstance(op, (ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE))
                for op in n.ops) and all(_kind(v) is int for v in [n.left, *n.comparators])):
            return bool
    if isinstance(n, ast.BoolOp) and all(_kind(v) is bool for v in n.values):
        return bool
    raise ValueError("Unsupported node or type in guard")


@lru_cache(maxsize=4096)
def parse(text: str) -> ast.expr:
    if not isinstance(text, str) or not 1 <= len(text) <= 256:
        raise ValueError("Guard must be 1..256 characters")
    try:
        tree = ast.parse(text, mode="eval").body
    except SyntaxError as exc:
        raise ValueError("Malformed guard") from exc
    if _kind(tree) is not bool:
        raise ValueError("A guard must return bool")
    return tree


_COMPARE = {ast.Lt: operator.lt, ast.LtE: operator.le, ast.Gt: operator.gt,
            ast.GtE: operator.ge, ast.Eq: operator.eq, ast.NotEq: operator.ne}


def holds(text: str, x: int, y: int) -> bool:
    def value(n):
        if isinstance(n, ast.Name):
            return x if n.id == "x" else y
        if isinstance(n, ast.Constant):
            return n.value
        if isinstance(n, ast.UnaryOp):
            v = value(n.operand)
            return not v if isinstance(n.op, ast.Not) else -v
        if isinstance(n, ast.BinOp):
            a, b = value(n.left), value(n.right)
            return a + b if isinstance(n.op, ast.Add) else a - b
        if isinstance(n, ast.Compare):
            a = value(n.left)
            for op, other in zip(n.ops, n.comparators):
                b = value(other)
                if not _COMPARE[type(op)](a, b):
                    return False
                a = b
            return True
        if isinstance(n, ast.BoolOp):
            combine = all if isinstance(n.op, ast.And) else any
            return combine(value(v) for v in n.values)
        raise AssertionError(n)

    return value(parse(text))


X, Y = z3.Ints("x y")


@lru_cache(maxsize=4096)
def formula(text: str) -> z3.BoolRef:
    def translate(n):
        match n:
            case ast.Name(id=name):
                return {"x": X, "y": Y}[name]
            case ast.Constant(value=v):
                return z3.BoolVal(v) if type(v) is bool else z3.IntVal(v)
            case ast.UnaryOp(op=ast.Not(), operand=v):
                return z3.Not(translate(v))
            case ast.UnaryOp(operand=v):
                return -translate(v)
            case ast.BinOp(left=a, op=ast.Add(), right=b):
                return translate(a) + translate(b)
            case ast.BinOp(left=a, right=b):
                return translate(a) - translate(b)
            case ast.BoolOp(op=op, values=vs):
                combine = z3.And if isinstance(op, ast.And) else z3.Or
                return combine(*(translate(v) for v in vs))
            case ast.Compare(left=a, ops=ops, comparators=bs):
                exprs = list(map(translate, [a, *bs]))
                terms = []
                for left, op, right in zip(exprs, ops, exprs[1:]):
                    match op:
                        case ast.Eq(): term = left == right
                        case ast.NotEq(): term = left != right
                        case ast.Lt(): term = left < right
                        case ast.Gt(): term = left > right
                        case ast.LtE(): term = left <= right
                        case ast.GtE(): term = left >= right
                        case _: raise AssertionError(op)
                    terms.append(term)
                return z3.And(*terms)
            case _:
                raise AssertionError(n)

    return translate(parse(text))
