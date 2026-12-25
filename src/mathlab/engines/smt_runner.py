"""SMT runner, executed inside the sandbox image only (F-05.03).

Reads ``request.json`` (``solver``, ``script``) from the working directory, asserts the SMT-LIB
script, checks satisfiability and prints one JSON line::

    {"status": "sat" | "unsat" | "unknown", "model": {...}, "reason": ..., "proof": ...}

or ``{"error": "SYNTAX_ERROR", "message": ...}``. Model values are JSON numbers, booleans or, for
anything else, the solver's text; rationals are strings like ``"1/2"``. ``proof`` is set only for
``unsat`` with cvc5. Not imported by the host package.
"""

import json
from fractions import Fraction
from pathlib import Path
from typing import Any


def _text(value: object) -> str:
    """cvc5 returns some strings as bytes."""
    return value.decode() if isinstance(value, bytes) else str(value)


def _number(value: Fraction) -> int | str:
    return value.numerator if value.denominator == 1 else f"{value.numerator}/{value.denominator}"


def run_z3(script: str) -> dict[str, Any]:
    import z3  # type: ignore[import-not-found, unused-ignore]

    solver = z3.Solver()
    try:
        solver.from_string(script)
    except z3.Z3Exception as error:
        return {"error": "SYNTAX_ERROR", "message": str(error)}
    status = str(solver.check())
    reply: dict[str, Any] = {"status": status}
    if status == "sat":
        model = solver.model()
        values: dict[str, Any] = {}
        for decl in model.decls():
            value = model[decl]
            if z3.is_int_value(value):
                values[decl.name()] = value.as_long()
            elif z3.is_rational_value(value):
                values[decl.name()] = _number(value.as_fraction())
            elif z3.is_true(value) or z3.is_false(value):
                values[decl.name()] = z3.is_true(value)
            else:
                values[decl.name()] = str(value)
        reply["model"] = values
    elif status == "unknown":
        reply["reason"] = solver.reason_unknown()
    return reply


def run_cvc5(script: str) -> dict[str, Any]:
    import cvc5  # type: ignore[import-not-found, unused-ignore]

    solver = cvc5.Solver()
    solver.setOption("produce-models", "true")
    solver.setOption("produce-proofs", "true")
    symbols = cvc5.SymbolManager(solver)
    parser = cvc5.InputParser(solver, symbols)
    parser.setStringInput(cvc5.InputLanguage.SMT_LIB_2_6, "(set-logic ALL)\n" + script, "q")
    try:
        while not (command := parser.nextCommand()).isNull():
            command.invoke(solver, symbols)
    except Exception as error:  # cvc5 raises its own API exception types
        return {"error": "SYNTAX_ERROR", "message": str(error)}
    result = solver.checkSat()
    status = "sat" if result.isSat() else "unsat" if result.isUnsat() else "unknown"
    reply: dict[str, Any] = {"status": status}
    if status == "sat":
        values: dict[str, Any] = {}
        for term in symbols.getDeclaredTerms():
            value = solver.getValue(term)
            if value.isIntegerValue():
                values[str(term)] = value.getIntegerValue()
            elif value.isRealValue():
                values[str(term)] = _number(value.getRealValue())
            elif value.isBooleanValue():
                values[str(term)] = value.getBooleanValue()
            else:
                values[str(term)] = str(value)
        reply["model"] = values
    elif status == "unsat":
        reply["proof"] = solver.proofToString(solver.getProof()[0])
    else:
        reply["reason"] = str(result.getUnknownExplanation())
    return reply


def main() -> None:
    request: dict[str, Any] = json.loads(Path("request.json").read_text(encoding="utf-8"))
    run = run_z3 if request["solver"] == "z3" else run_cvc5
    print(json.dumps(run(request["script"]), default=_text))


if __name__ == "__main__":
    main()
