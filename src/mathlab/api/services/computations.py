"""The computing agents next to the search of a run (F-07.20 to F-07.23)."""

import logging
from collections.abc import Callable, Iterable, Sequence
from datetime import datetime

from mathlab import computing_agents
from mathlab.api.errors import ApiError, ErrorType
from mathlab.api.studies import AnyStudy, task_input
from mathlab.computing_agents import (
    CONJECTURE_AGENT,
    COUNTEREXAMPLE_AGENT,
    EXPERIMENTAL_AGENT,
    SYMBOLIC_AGENT,
    AgentContext,
    ComputingAgent,
    Engines,
)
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

COMPUTATION_TIMEOUT_SECONDS = 120.0
"""Longest time of a computing agent; at most half the run's time, so it never uses it up."""

log = logging.getLogger("mathlab.api.runs")
"""One logger for all run services, under the name of the routes."""


class ComputationPlanner:
    """Builds the registered computing agents and their tasks for one run."""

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
        self._engines = Engines(symbolic, numeric)
        self._registry: tuple[ComputingAgent, ...] = computing_agents.COMPUTING_AGENTS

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
        ``RunStarter.start`` adds to the run's limit (``model_calls``). If that call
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
        if not self._engines:
            return agents, tasks
        conjecture = conjecture_from_target(target)
        if conjecture is None and not studies:
            log.info("no computing agents for %s: target outside their fragment", title)
            return agents, tasks
        limit = min(COMPUTATION_TIMEOUT_SECONDS, runtime_seconds / 2)
        context = AgentContext(
            engines=self._engines,
            artifacts=self._artifacts,
            clock=self._clock,
            timeout_seconds=limit,
            model=(lambda: self._model(task)) if ask_model else None,
            model_name=self._model_name,
        )

        def add(registered: ComputingAgent, name: str, data: JsonObject) -> None:
            agent_id = registered.agent_id
            if agent_id not in agents:
                agents[agent_id] = registered.build(context)
            tasks.append(
                AgentTask(
                    task_id=f"{title}:{name}",
                    agent_id=agent_id,
                    input=data,
                    max_runtime_seconds=limit,
                )
            )

        if conjecture is None:
            log.info("no generators for %s: target outside their fragment", title)
        else:
            for registered in self._registry:
                if registered.conjecture_task and registered.available(self._engines):
                    assigned = registered.conjecture_task(target, conjecture)
                    add(registered, assigned.name, assigned.data)
        for number, study in enumerate(studies, start=1):
            add(self._runner(study), f"study-{number}", task_input(study, target))
        return agents, tasks

    def model_calls(self, agents: Iterable[str]) -> int:
        """Model calls the computing ``agents`` of a run with a model add to its limit."""
        ids = set(agents)
        return sum(r.model_calls for r in self._registry if r.agent_id in ids)

    def _runner(self, study: AnyStudy) -> ComputingAgent:
        return next(r for r in self._registry if study.study in r.studies)

    def _require_engines(self, studies: Iterable[AnyStudy]) -> None:
        """Reject a study whose engine is not configured, before anything is written.

        Raises:
            ApiError: ``UNAVAILABLE`` naming the missing engine.
        """
        for study in studies:
            runner = self._runner(study)
            if not runner.available(self._engines):
                raise ApiError(ErrorType.UNAVAILABLE, runner.missing_engine)


__all__ = [
    "COMPUTATION_TIMEOUT_SECONDS",
    "CONJECTURE_AGENT",
    "COUNTEREXAMPLE_AGENT",
    "EXPERIMENTAL_AGENT",
    "SYMBOLIC_AGENT",
    "ComputationPlanner",
]
