"""Safe evaluation of function formulas such as "x**2 - 4*x + 3" or "2*sin(x) + a".

Only arithmetic, the variable x, spec variables and a fixed set of functions are allowed;
anything else is rejected, so formulas written by the model can never run arbitrary code.
"""
import ast
import math

import numpy as np

FUNCS = {
    "sin": np.sin, "cos": np.cos, "tan": np.tan, "asin": np.arcsin, "acos": np.arccos, "atan": np.arctan,
    "sqrt": np.sqrt, "abs": np.abs, "exp": np.exp, "ln": np.log, "log": np.log, "lg": np.log10,
    "log2": np.log2, "floor": np.floor, "ceil": np.ceil, "sign": np.sign,
}
CONSTS = {"pi": math.pi, "e": math.e}
BINOPS = {ast.Add: np.add, ast.Sub: np.subtract, ast.Mult: np.multiply, ast.Div: np.divide, ast.Pow: np.power}


class ExprError(ValueError):
    pass


def compile_expr(src, variables=None):
    """Return f(x) -> float or numpy array; NaN where undefined (e.g. sqrt of a negative)."""
    variables = dict(variables or {})
    try:
        tree = ast.parse(src.replace("^", "**"), mode="eval")
    except SyntaxError as e:
        raise ExprError(f"cannot parse formula '{src}': {e.msg}") from None

    def ev(node, x):
        if isinstance(node, ast.Expression):
            return ev(node.body, x)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return float(node.value)
        if isinstance(node, ast.Name):
            if node.id == "x":
                return x
            if node.id in CONSTS:
                return CONSTS[node.id]
            if node.id in variables:
                return float(variables[node.id])
            raise ExprError(f"unknown name '{node.id}' in formula '{src}'")
        if isinstance(node, ast.BinOp) and type(node.op) in BINOPS:
            return BINOPS[type(node.op)](ev(node.left, x), ev(node.right, x))
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
            v = ev(node.operand, x)
            return -v if isinstance(node.op, ast.USub) else v
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in FUNCS \
                and len(node.args) == 1 and not node.keywords:
            return FUNCS[node.func.id](ev(node.args[0], x))
        raise ExprError(f"formula '{src}' contains something not allowed: {ast.dump(node)[:60]}")

    ev(tree, 1.2345)   # fail early on bad names

    def f(x):
        with np.errstate(all="ignore"):
            v = ev(tree, np.asarray(x, dtype=float))
        return np.where(np.isfinite(v), v, np.nan) if isinstance(v, np.ndarray) else (v if math.isfinite(v) else math.nan)
    return f
