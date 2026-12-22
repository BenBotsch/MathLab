"""The registry of the computing agents next to the search of a run (F-07.20 to F-07.23; F-26.10).

A computing agent is registered in ``COMPUTING_AGENTS`` and nowhere else: its id, how it is built
and which task it gets. ``ComputationPlanner`` works through the registry, so neither the run
services nor ``server.build_app`` change for a new agent. An agent that needs an engine of a new
kind also needs that engine in ``Engines``.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime

from mathlab.agents.conjecture_generator import ConjectureAgent
from mathlab.agents.counterexample_generator import CounterexampleAgent
from mathlab.agents.experimental_agent import ExperimentalAgent
from mathlab.agents.symbolic_agent import SymbolicAgent
from mathlab.core.contracts import SimulationEngine, SymbolicEngine
from mathlab.core.primitives import JsonObject
from mathlab.core.target import ConfirmedStatement
from mathlab.engines.smt_engine import SmtEngine
from mathlab.model_adapter import ModelAdapter
from mathlab.orchestrator import Agent
from mathlab.refutation import Conjecture
from mathlab.storage.artifacts import ArtifactStore

SYMBOLIC_AGENT = "symbolic-agent"
EXPERIMENTAL_AGENT = "experimental-agent"
CONJECTURE_AGENT = "conjecture-generator"
COUNTEREXAMPLE_AGENT = "counterexample-generator"


@dataclass(frozen=True)
class Engines:
    """The engines configured for this server; a run has computing agents only with one."""

    symbolic: tuple[SymbolicEngine, SmtEngine] | None = None
    numeric: SimulationEngine | None = None

    def __bool__(self) -> bool:
        return self.symbolic is not None or self.numeric is not None


@dataclass(frozen=True)
class AgentContext:
    """What the agents of one run are built from."""

    engines: Engines
    artifacts: ArtifactStore
    clock: Callable[[], datetime]
    timeout_seconds: float
    model: Callable[[], ModelAdapter] | None
    """A fresh model adapter; ``None`` if the run must not ask a model."""
    model_name: str


@dataclass(frozen=True)
class Task:
    """The task an agent gets on the target of a run."""

    name: str
    data: JsonObject


@dataclass(frozen=True)
class ComputingAgent:
    """One registered agent."""

    agent_id: str
    available: Callable[[Engines], bool]
    build: Callable[[AgentContext], Agent]
    conjecture_task: Callable[[ConfirmedStatement, Conjecture], Task] | None = None
    """Its task on a target inside the fragment of the generators; ``None`` if it gets none."""
    studies: tuple[str, ...] = ()
    """The values of ``study`` in a request's studies that this agent runs."""
    missing_engine: str = ""
    """Why a requested study cannot run; needed with ``studies``."""
    model_calls: int = 0
    """Model calls of the agent in a run with a model; the run limit rises by this much."""


def _goal(kind: str, target: ConfirmedStatement, conjecture: Conjecture) -> Task:
    return Task(
        kind,
        {
            "kind": kind,
            "goal": conjecture.text,
            "problem_id": str(target.problem_id),
            "conjecture": conjecture.model_dump(mode="json"),
        },
    )


def _symbolic(context: AgentContext) -> Agent:
    assert context.engines.symbolic is not None  # see available
    return SymbolicAgent(
        *context.engines.symbolic, timeout_seconds=context.timeout_seconds, clock=context.clock
    )


def _experimental(context: AgentContext) -> Agent:
    assert context.engines.numeric is not None  # see available
    return ExperimentalAgent(
        context.engines.numeric,
        store=context.artifacts,
        timeout_seconds=context.timeout_seconds,
        clock=context.clock,
    )


def _generator(context: AgentContext) -> Agent:
    if context.model is None:
        return ConjectureAgent(timeout_seconds=context.timeout_seconds)
    return ConjectureAgent(
        context.model(), model_name=context.model_name, timeout_seconds=context.timeout_seconds
    )


def _refuter(context: AgentContext) -> Agent:
    assert context.engines.symbolic is not None and context.engines.numeric is not None
    return CounterexampleAgent(
        context.engines.symbolic[1],
        context.engines.numeric,
        store=context.artifacts,
        timeout_seconds=context.timeout_seconds,
        clock=context.clock,
    )


def _conjectures(target: ConfirmedStatement, _: Conjecture) -> Task:
    return Task(
        "conjectures",
        {"kind": "conjectures", "statement_id": str(target.id), "lean_statement": target.lean_code},
    )


def _refutation(target: ConfirmedStatement, conjecture: Conjecture) -> Task:
    return Task(
        "refutation",
        {
            "kind": "refutation",
            "problem_id": str(target.problem_id),
            "conjecture": conjecture.model_dump(mode="json"),
        },
    )


COMPUTING_AGENTS: tuple[ComputingAgent, ...] = (
    ComputingAgent(
        SYMBOLIC_AGENT,
        available=lambda engines: engines.symbolic is not None,
        build=_symbolic,
        conjecture_task=lambda target, conjecture: _goal("solver", target, conjecture),
        studies=("calculation",),
        missing_engine="a calculation needs the symbolic engine images",
    ),
    ComputingAgent(
        EXPERIMENTAL_AGENT,
        available=lambda engines: engines.numeric is not None,
        build=_experimental,
        conjecture_task=lambda target, conjecture: _goal("counterexample", target, conjecture),
        studies=("root_count", "sign_changes"),
        missing_engine="a parameter study needs the numeric image",
    ),
    ComputingAgent(
        CONJECTURE_AGENT,
        available=bool,
        build=_generator,
        conjecture_task=_conjectures,
        model_calls=1,  # F-07.23
    ),
    ComputingAgent(
        COUNTEREXAMPLE_AGENT,
        available=lambda engines: engines.symbolic is not None and engines.numeric is not None,
        build=_refuter,
        conjecture_task=_refutation,
    ),
)
"""Every computing agent, in the order their tasks on the target run."""
