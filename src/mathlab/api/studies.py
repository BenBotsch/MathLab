"""Studies a client asks a started run to carry out next to its search (F-07.21).

``POST /runs`` takes a list ``studies``. Each entry is one of

``root_count``
    Where does the number of real roots of a polynomial change with a parameter? (F-05.05)
``sign_changes``
    Where does an expression change its sign in one variable? (F-05.05)
``calculation``
    CAS operations on one expression (F-05.02).

The first two go to the Experimental Agent as a ``sweep`` task and give hypotheses at most at
``NUMERICALLY_SUPPORTED``, the last one to the Symbolic Agent and gives a calculation at most at
``SYMBOLICALLY_DERIVED``. Both stay evidence and no proof.

The client names expressions and ranges only. A study is bound to the run's own target: a
calculation is evidence about the confirmed statement of the run, never about another one, and a
study sets neither a level nor a status. The texts come from outside and reach engines that parse
them (SymPy evaluates Python). The sandbox without network is the boundary; the limits here keep
quotes, brackets, double underscores and long inputs away as well.
"""

from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

from mathlab.core.primitives import JsonObject
from mathlab.core.target import ConfirmedStatement

MAX_STUDIES = 8
"""Studies in one request; each runs as a task of its own and starts engine containers."""
MAX_FORMULA_CHARS = 500
MAX_COEFFICIENTS = 16
MAX_OPERATIONS = 8
MAX_NAME_CHARS = 32


def _without_dunder(text: str) -> str:
    if "__" in text:
        raise ValueError("a formula must not contain a double underscore")
    return text


Formula = Annotated[
    str,
    StringConstraints(
        min_length=1, max_length=MAX_FORMULA_CHARS, pattern=r"^[A-Za-z0-9_ +\-*/^().,]+$"
    ),
    AfterValidator(_without_dunder),
]
"""Plain text of a formula: names, numbers, ``+ - * / ^``, parentheses, ``.`` and ``,``."""
Name = Annotated[
    str, StringConstraints(pattern=rf"^[A-Za-z][A-Za-z0-9_]{{0,{MAX_NAME_CHARS - 1}}}$")
]
Bound = Annotated[float, Field(allow_inf_nan=False)]
Operation = Literal["simplify", "expand", "factor", "solve", "evaluate"]
"""The CAS operations of ``mathlab.engines.sympy_engine.OPERATIONS``."""


class _Study(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class _Interval(_Study):
    low: Bound
    high: Bound

    @model_validator(mode="after")
    def _ordered(self) -> Self:
        if not self.low < self.high:
            raise ValueError("low must be smaller than high")
        return self


class RootCountStudy(_Interval):
    """Where does the number of real roots change as ``parameter`` runs from ``low`` to ``high``?"""

    study: Literal["root_count"]
    polynomial: Formula
    coefficients: tuple[Formula, ...] = Field(
        min_length=2,
        max_length=MAX_COEFFICIENTS,
        description="Coefficients from the highest power down; they may depend on the parameter.",
    )
    parameter: Name


class SignChangeStudy(_Interval):
    """Where does ``expression`` change its sign as ``variable`` runs from ``low`` to ``high``?"""

    study: Literal["sign_changes"]
    expression: Formula
    variable: Name


class CalculationStudy(_Study):
    """CAS ``operations`` applied in order to ``expression``, as evidence about the run's target."""

    study: Literal["calculation"]
    expression: Formula
    operations: tuple[Operation, ...] = Field(min_length=1, max_length=MAX_OPERATIONS)


AnyStudy = RootCountStudy | SignChangeStudy | CalculationStudy
Study = Annotated[AnyStudy, Field(discriminator="study")]


def task_input(study: AnyStudy, target: ConfirmedStatement) -> JsonObject:
    """The input of the agent task for ``study`` on the run's confirmed ``target``."""
    if isinstance(study, CalculationStudy):
        return {
            "kind": "calculation",
            "formal_statement_id": str(target.id),
            "expression": study.expression,
            "operations": list(study.operations),
        }
    return {
        "kind": "sweep",
        "problem_id": str(target.problem_id),
        "sweep": study.model_dump(mode="json"),
    }


__all__ = [
    "MAX_STUDIES",
    "AnyStudy",
    "CalculationStudy",
    "RootCountStudy",
    "SignChangeStudy",
    "Study",
    "task_input",
]
