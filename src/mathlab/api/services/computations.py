"""The computing agents next to the search of a run (F-07.20 to F-07.23)."""

import logging
from collections.abc import Callable, Iterable, Sequence
from datetime import datetime

from mathlab.agents.conjecture_generator import ConjectureAgent
from mathlab.agents.counterexample_generator import CounterexampleAgent
from mathlab.agents.experimental_agent import ExperimentalAgent
from mathlab.agents.symbolic_agent import SymbolicAgent
from mathlab.api.errors import ApiError, ErrorType
from mathlab.api.studies import AnyStudy, CalculationStudy, task_input
from mathlab.core.contracts import (
    SimulationEngine,
    SymbolicEngine,
)
from mathlab.core.primitives import JsonObject
from mathlab.core.target import ConfirmedStatement
from mathlab.engines.smt_engine import SmtEngine
from mathlab.model_adapter import ModelAdapter
from mathlab.orchestrator import Agent, AgentTask
from mathlab.problems.golden import GoldenTask
from mathlab.problems.target_conjecture import conjecture_from_target
from mathlab.storage.artifacts import ArtifactStore

SYMBOLIC_AGENT = "symbolic-agent"
EXPERIMENTAL_AGENT = "experimental-agent"
CONJECTURE_AGENT = "conjecture-generator"
COUNTEREXAMPLE_AGENT = "counterexample-generator"
COMPUTATION_TIMEOUT_SECONDS = 120.0
"""Longest time of a computing agent; at most half the run's time, so it never uses it up."""

log = logging.getLogger("mathlab.api.runs")
"""One logger for all run services, under the name of the routes."""


class ComputationPlanner:
    """Builds the computing agents and their tasks for one run."""

    def __init__(
        self,
        model: Callable[[GoldenTask | None], ModelAdapter],
        model_name: str,
        artifacts: ArtifactStore,
        clock: Callable[[], datetime],
        symbolic: tuple[SymbolicEngine, SmtEngine] | None,
        numeric: SimulationEngine | None,
    ) -> None:
        self._model = model
        self._model_name = model_name
        self._artifacts = artifacts
        self._clock = clock
        self._symbolic = symbolic
        self._numeric = numeric

    def plan(
        self,
        title: str,
        target: ConfirmedStatement,
        runtime_seconds: float,
        task: GoldenTask | None,
        studies: Sequence[AnyStudy] = (),
        *,
        ask_model: bool,
    ) -> tuple[dict[str, Agent], list[AgentTask]]:
        """The computing agents with configured engines and one task on ``target`` for each.

        The Conjecture Generator works from its rules and needs no engine, but it belongs to the
        same opt-in: with neither engine configured a run keeps its events as before (F-07.22).
        With ``ask_model`` it also asks the model for conjectures, through an adapter of its own
        so it does not draw on the replies of the search (F-07.23). That is one model call, which
        ``RunStarter.start`` adds to the run's limit (``MODEL_CALLS_OF_GENERATOR``). If that call
        fails the generator keeps its rule conjectures and the run goes on (F-07.24). The
        Counterexample Generator needs the SMT and the numeric engine.

        Every requested study adds a task of its own for the Symbolic or the Experimental Agent,
        also when the target lies outside the fragment of the generators (F-07.21).

        Raises:
            ApiError: ``UNAVAILABLE`` if a study needs an engine that is not configured; the run
                does not start then.
        """
        self._require_engines(studies)
        agents: dict[str, Agent] = {}
        tasks: list[AgentTask] = []
        if self._symbolic is None and self._numeric is None:
            return agents, tasks
        conjecture = conjecture_from_target(target)
        if conjecture is None and not studies:
            log.info("no computing agents for %s: target outside their fragment", title)
            return agents, tasks
        limit = min(COMPUTATION_TIMEOUT_SECONDS, runtime_seconds / 2)

        def add(agent_id: str, agent: Agent, name: str, data: JsonObject) -> None:
            agents[agent_id] = agent
            tasks.append(
                AgentTask(
                    task_id=f"{title}:{name}",
                    agent_id=agent_id,
                    input=data,
                    max_runtime_seconds=limit,
                )
            )

        symbolic = (
            None
            if self._symbolic is None
            else SymbolicAgent(*self._symbolic, timeout_seconds=limit, clock=self._clock)
        )
        experimental = (
            None
            if self._numeric is None
            else ExperimentalAgent(
                self._numeric, store=self._artifacts, timeout_seconds=limit, clock=self._clock
            )
        )
        if conjecture is not None:

            def goal(kind: str) -> JsonObject:
                return {
                    "kind": kind,
                    "goal": conjecture.text,
                    "problem_id": str(target.problem_id),
                    "conjecture": conjecture.model_dump(mode="json"),
                }

            if symbolic is not None:
                add(SYMBOLIC_AGENT, symbolic, "solver", goal("solver"))
            if experimental is not None:
                add(EXPERIMENTAL_AGENT, experimental, "counterexample", goal("counterexample"))
            generator = (
                ConjectureAgent(
                    self._model(task), model_name=self._model_name, timeout_seconds=limit
                )
                if ask_model
                else ConjectureAgent(timeout_seconds=limit)
            )
            add(
                CONJECTURE_AGENT,
                generator,
                "conjectures",
                {
                    "kind": "conjectures",
                    "statement_id": str(target.id),
                    "lean_statement": target.lean_code,
                },
            )
            if self._symbolic is not None and self._numeric is not None:
                refuter = CounterexampleAgent(
                    self._symbolic[1],
                    self._numeric,
                    store=self._artifacts,
                    timeout_seconds=limit,
                    clock=self._clock,
                )
                add(
                    COUNTEREXAMPLE_AGENT,
                    refuter,
                    "refutation",
                    {
                        "kind": "refutation",
                        "problem_id": str(target.problem_id),
                        "conjecture": conjecture.model_dump(mode="json"),
                    },
                )
        else:
            log.info("no generators for %s: target outside their fragment", title)
        for number, study in enumerate(studies, start=1):
            if isinstance(study, CalculationStudy):
                assert symbolic is not None  # checked by _require_engines
                add(SYMBOLIC_AGENT, symbolic, f"study-{number}", task_input(study, target))
            else:
                assert experimental is not None  # checked by _require_engines
                add(EXPERIMENTAL_AGENT, experimental, f"study-{number}", task_input(study, target))
        return agents, tasks

    def _require_engines(self, studies: Iterable[AnyStudy]) -> None:
        """Reject a study whose engine is not configured, before anything is written.

        Raises:
            ApiError: ``UNAVAILABLE`` naming the missing engine.
        """
        for study in studies:
            if isinstance(study, CalculationStudy):
                if self._symbolic is None:
                    raise ApiError(
                        ErrorType.UNAVAILABLE, "a calculation needs the symbolic engine images"
                    )
            elif self._numeric is None:
                raise ApiError(ErrorType.UNAVAILABLE, "a parameter study needs the numeric image")
