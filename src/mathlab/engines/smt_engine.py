"""SMT adapter for Z3 and cvc5 (ARCH §12.1, §7.5 step 3, §12.3; F-05.03).

Z3 serves model and counterexample search; cvc5 is the alternative backend and produces a proof
for ``unsat``. Both run in :func:`mathlab.engines.sandbox.run_sandboxed` with the image from
``docker/smt.Dockerfile``; ``smt_runner.py`` asserts the script and checks satisfiability.

The request is an SMT-LIB script of declarations and assertions. The adapter adds the check
itself, so a script must not contain ``check-sat``, ``get-*``, ``set-option``, ``set-logic``,
``push``, ``pop``, ``reset`` or ``exit``.

``sat``, ``unsat`` and ``unknown`` stay separate (``SmtStatus``):

* ``sat`` with a model: for a script asserting the negation of a statement the model is a
  counterexample candidate. ``counterexample_candidate`` builds the ``Counterexample`` and its
  ``counterexample.found`` payload (F-05.07); it is unchecked until ``counterexample.checked``.
* ``unsat``: no assignment satisfies the script. That is still evidence, not a proof, until a
  proof is checked (F-04.10).
* ``unknown``: says nothing. ``supports_statement`` is false and no candidate is built, so it is
  never taken as confirmation.

Errors as in the SymPy adapter: limits exceeded ``EngineTimeoutError``, script errors
``EngineFailureError`` with ``SYNTAX_ERROR``, Docker missing or a runner crash
``EngineUnavailableError``.
"""

import asyncio
import json
import re
import tempfile
from enum import StrEnum
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from mathlab.core.contracts import (
    EngineFailureError,
    EngineInfo,
    EngineTimeoutError,
    EngineUnavailableError,
    FailureCode,
    RequestContext,
    call_engine,
)
from mathlab.core.entities import Counterexample
from mathlab.core.event_types import CounterexampleFound
from mathlab.core.failures import FailureClass
from mathlab.core.provenance import SourceKind, SourceRef
from mathlab.engines.sandbox import SandboxLimits, run_sandboxed

IMAGE = "mathlab-smt:latest"
VERSIONS = {"z3": "4.15.4.0", "cvc5": "1.3.1"}
"""Pinned in ``docker/smt.Dockerfile``."""
_RUNNER = Path(__file__).with_name("smt_runner.py")
_FORBIDDEN = re.compile(r"\(\s*(check-sat|get-[a-z-]+|set-option|set-logic|push|pop|reset|exit)\b")


class SmtSolver(StrEnum):
    Z3 = "z3"
    CVC5 = "cvc5"


class SmtStatus(StrEnum):
    SAT = "sat"
    UNSAT = "unsat"
    UNKNOWN = "unknown"


class SmtRequest(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    script: str = Field(min_length=1)
    solver: SmtSolver = SmtSolver.Z3


class SmtResult(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    status: SmtStatus
    solver: SmtSolver
    solver_version: str
    model: dict[str, Any] = Field(default_factory=dict)
    """Assignment for ``sat``; empty otherwise."""
    reason: str | None = None
    """Why the solver answered ``unknown``."""
    proof: str | None = None
    """cvc5 proof of ``unsat``; unchecked."""


class SmtEngine:
    """Z3 and cvc5 in the container sandbox."""

    def __init__(self, image: str = IMAGE, limits: SandboxLimits | None = None) -> None:
        self._image = image
        self._limits = limits or SandboxLimits()

    def info(self, solver: SmtSolver) -> EngineInfo:
        return EngineInfo(name=solver.value, version=VERSIONS[solver.value])

    async def check(self, request: SmtRequest, ctx: RequestContext) -> SmtResult:
        if match := _FORBIDDEN.search(request.script):
            raise EngineFailureError(
                f"script must not contain {match[1]}",
                FailureCode.SYNTAX_ERROR,
                trace_id=ctx.trace_id,
            )
        return await call_engine(asyncio.to_thread(self._run, request, ctx), ctx)

    def _run(self, request: SmtRequest, ctx: RequestContext) -> SmtResult:
        limits = self._limits.model_copy(update={"timeout_seconds": ctx.timeout_seconds})
        with tempfile.TemporaryDirectory(prefix="mathlab-smt-") as tmp:
            work = Path(tmp)
            (work / "request.json").write_text(request.model_dump_json(), encoding="utf-8")
            (work / "runner.py").write_text(_RUNNER.read_text(encoding="utf-8"), encoding="utf-8")
            try:
                result = run_sandboxed(self._image, ["python", "runner.py"], work, limits)
            except FileNotFoundError as error:
                raise EngineUnavailableError(
                    f"sandbox unavailable: {error}", trace_id=ctx.trace_id
                ) from error
        if result.failure_class is FailureClass.RESOURCE_EXHAUSTION:
            raise EngineTimeoutError(
                "smt solver exceeded its sandbox limits", trace_id=ctx.trace_id
            )
        try:
            reply = json.loads(result.stdout.strip().splitlines()[-1])
        except (IndexError, json.JSONDecodeError) as error:
            raise EngineUnavailableError(
                f"smt runner failed: {result.stderr[-500:]}", trace_id=ctx.trace_id
            ) from error
        return parse_reply(reply, request.solver, ctx)


def parse_reply(reply: dict[str, Any], solver: SmtSolver, ctx: RequestContext) -> SmtResult:
    """The runner's JSON line as ``SmtResult``.

    Raises:
        EngineFailureError: If the runner reported a script error.
    """
    if "error" in reply:
        raise EngineFailureError(
            str(reply.get("message", reply["error"])),
            FailureCode.SYNTAX_ERROR,
            trace_id=ctx.trace_id,
        )
    return SmtResult(
        status=SmtStatus(reply["status"]),
        solver=solver,
        solver_version=VERSIONS[solver.value],
        model=reply.get("model") or {},
        reason=reply.get("reason"),
        proof=reply.get("proof"),
    )


def supports_statement(result: SmtResult) -> bool:
    """Whether a check of the negated statement speaks for the statement: only ``unsat``.

    ``unknown`` and ``sat`` never do; ``unsat`` is evidence, not a proof.
    """
    return result.status is SmtStatus.UNSAT


def counterexample_candidate(
    result: SmtResult,
    *,
    formal_statement_id: UUID,
    created_at: AwareDatetime,
    description: str = "",
) -> tuple[Counterexample, CounterexampleFound] | None:
    """The counterexample candidate of a ``sat`` model, ``None`` for any other status.

    The script is expected to assert the negation of the statement ``formal_statement_id``.
    """
    if result.status is not SmtStatus.SAT:
        return None
    source = SourceRef(
        kind=SourceKind.SYMBOLIC_ENGINE, identifier=f"{result.solver.value}@{result.solver_version}"
    )
    text = description or f"{result.solver.value} model of the negated statement"
    counterexample = Counterexample(
        id=uuid4(),
        version=1,
        created_at=created_at,
        formal_statement_id=formal_statement_id,
        assignment=dict(result.model),
        description=text,
        source=source,
    )
    payload = CounterexampleFound(
        counterexample_id=counterexample.id,
        formal_statement_id=formal_statement_id,
        assignment=dict(result.model),
        description=text,
        source=source,
    )
    return counterexample, payload


__all__ = [
    "IMAGE",
    "VERSIONS",
    "SmtEngine",
    "SmtRequest",
    "SmtResult",
    "SmtSolver",
    "SmtStatus",
    "counterexample_candidate",
    "parse_reply",
    "supports_statement",
]
