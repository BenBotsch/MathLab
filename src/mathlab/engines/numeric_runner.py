"""Numeric runner, executed inside the sandbox image only (F-05.04).

Reads ``request.json`` (``experiment``, ``parameters``, ``seed``) and prints one JSON line with
the result or ``{"error": "SYNTAX_ERROR", "message": ...}``. Not imported by the host package.

Expressions are parsed with :mod:`ast` and evaluated by a whitelist (numbers, variable names,
``+ - * / **``, unary minus and a few NumPy functions); nothing is passed to ``eval``.

Experiments:

``sample``
    ``expression``, ``ranges`` (``{name: [low, high]}``), ``samples``, optional ``claim``
    (``{"relation": ">", "bound": 0}``). Points are drawn with ``numpy.random.default_rng(seed)``.
``real_root_count``
    ``coefficients`` (polynomial coefficients, highest degree first, as expressions in
    ``parameter``), ``parameter``, ``range`` (``[low, high]``) and ``steps``. Counts the real
    roots on an even grid and reports where the count changes.

``scan``
    ``expression`` in ``variable`` over ``range`` with ``steps`` even grid points. Reports the
    intervals where the value changes sign, discontinuities, minimum and maximum.
``series``
    Partial sums of ``term`` in ``index`` (default ``k``) from ``start`` (default 1) up to every
    integer ``variable`` (default ``n``) in ``range``, compared with ``compare`` in ``variable``.
    Rows whose relative difference exceeds ``tolerance`` are counterexample candidates.

Common parameters: ``precision`` (``float32`` or ``float64``) and ``tolerance``.
"""

import ast
import itertools
import json
import math
from pathlib import Path
from typing import Any

import numpy as np  # type: ignore[import-not-found, unused-ignore]

FUNCTIONS = {
    "sin": np.sin,
    "cos": np.cos,
    "tan": np.tan,
    "exp": np.exp,
    "log": np.log,
    "sqrt": np.sqrt,
    "abs": np.abs,
    "cbrt": np.cbrt,
}
CONSTANTS = {"pi": math.pi, "e": math.e}
BINARY = {
    ast.Add: np.add,
    ast.Sub: np.subtract,
    ast.Mult: np.multiply,
    ast.Div: np.divide,
    ast.Pow: np.power,
}
RELATIONS = {">", ">=", "<", "<=", "=="}
PRECISIONS = {"float32": np.float32, "float64": np.float64}
MAX_SAMPLES = 100_000
MAX_SERIES = 100_000
MAX_REPORTED = 50
OUTLIER_Z = 4.0
BISECTIONS = 30


class RequestError(ValueError):
    pass


def evaluate(node: ast.AST, env: dict[str, Any], dtype: Any) -> Any:
    if isinstance(node, ast.Expression):
        return evaluate(node.body, env, dtype)
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return dtype(node.value)
    if isinstance(node, ast.Name):
        if node.id in env:
            return env[node.id]
        if node.id in CONSTANTS:
            return dtype(CONSTANTS[node.id])
        raise RequestError(f"unknown name {node.id}")
    if isinstance(node, ast.BinOp) and type(node.op) in BINARY:
        left, right = evaluate(node.left, env, dtype), evaluate(node.right, env, dtype)
        return BINARY[type(node.op)](left, right)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub | ast.UAdd):
        value = evaluate(node.operand, env, dtype)
        return -value if isinstance(node.op, ast.USub) else value
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id in FUNCTIONS
        and len(node.args) == 1
        and not node.keywords
    ):
        return FUNCTIONS[node.func.id](evaluate(node.args[0], env, dtype))
    raise RequestError(f"unsupported expression: {ast.dump(node)[:80]}")


def parse(expression: str) -> ast.Expression:
    try:
        return ast.parse(str(expression).replace("^", "**"), mode="eval")
    except SyntaxError as error:
        raise RequestError(f"cannot parse {expression!r}") from error


def number(value: Any) -> float | None:
    value = float(value)
    return value if math.isfinite(value) else None


def thin(items: list[Any]) -> list[Any]:
    """At most ``MAX_REPORTED`` evenly spread items, always including the first and last."""
    if len(items) <= MAX_REPORTED:
        return items
    step = (len(items) - 1) / (MAX_REPORTED - 1)
    return [items[round(i * step)] for i in range(MAX_REPORTED)]


def holds(value: float, relation: str, bound: float, tolerance: float) -> bool:
    if relation == ">":
        return value > bound - tolerance
    if relation == ">=":
        return value >= bound - tolerance
    if relation == "<":
        return value < bound + tolerance
    if relation == "<=":
        return value <= bound + tolerance
    return abs(value - bound) <= tolerance


def sample(
    p: dict[str, Any], rng: np.random.Generator, dtype: Any, tolerance: float
) -> dict[str, Any]:
    tree = parse(p["expression"])
    ranges = p.get("ranges") or {}
    if not ranges:
        raise RequestError("ranges must name at least one variable")
    n = int(p.get("samples", 1000))
    if not 1 <= n <= MAX_SAMPLES:
        raise RequestError(f"samples must lie in 1..{MAX_SAMPLES}")
    names = sorted(ranges)
    points = {}
    for name in names:
        low, high = (float(v) for v in ranges[name])
        if not low <= high:
            raise RequestError(f"empty range for {name}")
        points[name] = rng.uniform(low, high, n).astype(dtype)
    with np.errstate(all="ignore"):
        values = np.broadcast_to(np.asarray(evaluate(tree, points, dtype), dtype=dtype), (n,))
    rows: list[dict[str, Any]] = [
        {"index": i, "point": {k: float(points[k][i]) for k in names}, "value": number(values[i])}
        for i in range(n)
    ]
    finite = np.isfinite(values)
    result: dict[str, Any] = {"samples": thin(rows), "count": n, "non_finite": int((~finite).sum())}
    if finite.any():
        good = values[finite].astype(np.float64)
        low_i, high_i = (int(np.flatnonzero(finite)[j]) for j in (good.argmin(), good.argmax()))
        result["minimum"] = rows[low_i]
        result["maximum"] = rows[high_i]
        mean, std = float(good.mean()), float(good.std())
        result["mean"], result["std"] = mean, std
        outliers = [
            r
            for r in rows
            if r["value"] is None or (std > 0 and abs(r["value"] - mean) / std > OUTLIER_Z)
        ]
    else:
        outliers = rows
    result["outliers"] = thin(outliers)
    claim = p.get("claim")
    if claim is not None:
        relation, bound = claim["relation"], float(claim["bound"])
        if relation not in RELATIONS:
            raise RequestError(f"unknown relation {relation}")
        violations = [
            r
            for r in rows
            if r["value"] is None or not holds(r["value"], relation, bound, tolerance)
        ]
        result["counterexamples"] = thin(violations)
        result["violations"] = len(violations)
    return result


def real_root_count(p: dict[str, Any], dtype: Any, tolerance: float) -> dict[str, Any]:
    trees = [parse(c) for c in p["coefficients"]]
    if len(trees) < 2:
        raise RequestError("a polynomial needs at least two coefficients")
    name = str(p["parameter"])
    low, high = (float(v) for v in p["range"])
    steps = int(p.get("steps", 1000))
    if not (2 <= steps <= MAX_SAMPLES and low < high):
        raise RequestError("invalid range or steps")
    grid = np.linspace(low, high, steps, dtype=dtype)
    rows: list[dict[str, Any]] = []
    transitions: list[dict[str, Any]] = []
    previous: dict[str, Any] | None = None
    for i, a in enumerate(grid):
        coefficients = [float(evaluate(t, {name: a}, dtype)) for t in trees]
        roots = np.roots(coefficients)
        real = sorted(float(r.real) for r in roots if abs(r.imag) <= tolerance)
        count = len(real)
        rows.append({"index": i, "point": {name: float(a)}, "value": count, "roots": real})
        if previous is not None and count != previous["value"]:
            transitions.append(
                {
                    "between": [previous["point"][name], float(a)],
                    "from": previous["value"],
                    "to": count,
                }
            )
        previous = rows[-1]
    return {"samples": thin(rows), "count": steps, "transitions": transitions}


def _gap(a: float, b: float) -> float:
    if math.isfinite(a) != math.isfinite(b):
        return math.inf
    return abs(b - a) if math.isfinite(a) else 0.0


def discontinuities(grid: Any, values: Any, f: Any) -> list[dict[str, Any]]:
    """Grid intervals over which the function seems to jump or to leave its domain.

    A step much larger than its neighbours is bisected towards the larger gap. For a continuous
    function the gap shrinks with the interval; if half of it remains, the interval is reported.
    This is a numerical finding: jumps between grid points that leave no large step are missed.
    """
    gaps = [_gap(float(a), float(b)) for a, b in itertools.pairwise(values)]
    found: list[dict[str, Any]] = []
    for i, gap in enumerate(gaps):
        neighbours = [g for g in gaps[max(i - 1, 0) : i] + gaps[i + 1 : i + 2] if g < math.inf]
        if gap == 0 or (gap < math.inf and gap <= 2 * max(neighbours, default=0.0)):
            continue
        a, b = grid[i], grid[i + 1]
        fa, fb = float(values[i]), float(values[i + 1])
        for _ in range(BISECTIONS):
            middle = (a + b) / 2
            if middle in (a, b):
                break
            fm = float(f(middle))
            if _gap(fa, fm) >= _gap(fm, fb):
                b, fb = middle, fm
            else:
                a, fa = middle, fm
        if _gap(fa, fb) < gap / 2:
            continue
        if found and found[-1]["between"][1] == float(a):
            found[-1]["between"][1] = float(b)  # both sides of one undefined grid point
        else:
            found.append({"between": [float(a), float(b)]})
    return found


def scan(p: dict[str, Any], dtype: Any) -> dict[str, Any]:
    tree = parse(p["expression"])
    name = str(p["variable"])
    low, high = (float(v) for v in p["range"])
    steps = int(p.get("steps", 1000))
    if not (2 <= steps <= MAX_SAMPLES and low < high):
        raise RequestError("invalid range or steps")
    grid = np.linspace(low, high, steps, dtype=dtype)
    with np.errstate(all="ignore"):
        values = np.broadcast_to(
            np.asarray(evaluate(tree, {name: grid}, dtype), dtype=dtype), (steps,)
        )
    rows: list[dict[str, Any]] = [
        {"index": i, "point": {name: float(grid[i])}, "value": number(values[i])}
        for i in range(steps)
    ]
    changes: list[dict[str, Any]] = []
    for a, b in itertools.pairwise(rows):
        if a["value"] is not None and b["value"] is not None and a["value"] * b["value"] < 0:
            changes.append({"between": [a["point"][name], b["point"][name]]})

    def at(x: Any) -> Any:
        with np.errstate(all="ignore"):
            return evaluate(tree, {name: x}, dtype)

    result: dict[str, Any] = {
        "samples": thin(rows),
        "count": steps,
        "sign_changes": changes,
        "discontinuities": thin(discontinuities(grid, values, at)),
        "non_finite": sum(r["value"] is None for r in rows),
    }
    finite = [r for r in rows if r["value"] is not None]
    if finite:
        result["minimum"] = min(finite, key=lambda r: r["value"])
        result["maximum"] = max(finite, key=lambda r: r["value"])
    return result


def series(p: dict[str, Any], dtype: Any, tolerance: float) -> dict[str, Any]:
    term = parse(p["term"])
    compare = parse(p["compare"])
    index, variable = str(p.get("index", "k")), str(p.get("variable", "n"))
    start = int(p.get("start", 1))
    low, high = (int(v) for v in p["range"])
    if not (start <= low <= high and high - start < MAX_SERIES):
        raise RequestError("invalid range or start")
    ks = np.arange(start, high + 1).astype(dtype)
    with np.errstate(all="ignore"):
        terms = np.broadcast_to(
            np.asarray(evaluate(term, {index: ks}, dtype), dtype=dtype), ks.shape
        )
        partial = np.cumsum(terms, dtype=dtype)
        ns = np.arange(low, high + 1).astype(dtype)
        expected = np.broadcast_to(
            np.asarray(evaluate(compare, {variable: ns}, dtype), dtype=dtype), ns.shape
        )
    rows: list[dict[str, Any]] = []
    for i, n in enumerate(range(low, high + 1)):
        value, other = number(partial[n - start]), number(expected[i])
        match = (
            value is not None
            and other is not None
            and abs(value - other) <= tolerance * max(1.0, abs(other))
        )
        rows.append(
            {"index": i, "point": {variable: n}, "value": value, "compare": other, "match": match}
        )
    violations = [r for r in rows if not r["match"]]
    return {
        "samples": thin(rows),
        "count": len(rows),
        "violations": len(violations),
        "counterexamples": thin(violations),
    }


def run(request: dict[str, Any]) -> dict[str, Any]:
    p = request.get("parameters") or {}
    try:
        precision = p.get("precision", "float64")
        if precision not in PRECISIONS:
            raise RequestError(f"unknown precision {precision}")
        dtype = PRECISIONS[precision]
        tolerance = float(p.get("tolerance", 1e-9))
        if request["experiment"] == "sample":
            rng = np.random.default_rng(int(request["seed"]))
            result = sample(p, rng, dtype, tolerance)
        elif request["experiment"] == "scan":
            result = scan(p, dtype)
        elif request["experiment"] == "real_root_count":
            result = real_root_count(p, dtype, tolerance)
        elif request["experiment"] == "series":
            result = series(p, dtype, tolerance)
        else:
            raise RequestError(f"unknown experiment {request['experiment']}")
    except (RequestError, KeyError, TypeError, ValueError, np.linalg.LinAlgError) as error:
        return {"error": "SYNTAX_ERROR", "message": f"{type(error).__name__}: {error}"}
    return {"precision": precision, "tolerance": tolerance, **result}


def main() -> None:
    request = json.loads(Path("request.json").read_text(encoding="utf-8"))
    print(json.dumps(run(request), allow_nan=False))


if __name__ == "__main__":
    main()
