"""Interventions of people into a running run (F-26.08; UI §5.3, §10).

``RunControl`` checks each intervention and records its request. It reaches the run only through
``ControlledRun``: scheduling, agent start and the end of the run stay in
``mathlab.orchestrator``. So do ``run.paused``, ``run.resumed`` and ``budget.updated``, which
only the orchestrator writes (ADR-0009).
"""

from collections.abc import Collection, Mapping
from typing import Protocol
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, ValidationError

from mathlab.agent_task import AgentTask
from mathlab.core.event_types import (
    AgentFollowUpRequested,
    BranchInvestigationRequested,
    BranchPrioritized,
    ExperimentVersionRequested,
    HintAdded,
    HumanEscalationResolved,
    LemmaRecheckRequested,
    Payload,
)
from mathlab.core.levels import EpistemicLevel
from mathlab.core.primitives import ArtifactRef, JsonObject
from mathlab.core.provenance import SourceRef
from mathlab.core.run import BranchPriority, Run, RunBudget, RunStatus
from mathlab.search_budget import SearchBudgetController
from mathlab.simulation import SimulationSpec

_CHANGEABLE_LIMITS = frozenset(
    {"max_model_calls", "max_tokens", "max_runtime_seconds", "max_cpu_seconds", "max_gpu_seconds"}
)
"""Limits a person may change during a run (F-20.02): time, tokens and compute."""


class BranchPriorityError(ValueError):
    """A priority change the run cannot take (F-20.13)."""


class InvestigationError(ValueError):
    """A new linked attempt the run cannot take (F-20.04)."""


class HintError(ValueError):
    """A hint the run cannot take (F-20.05)."""


class Hint(BaseModel):
    """The current version of a hint as an agent sees it in its context (F-20.05)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    hint_id: UUID
    version: int
    text: str
    proof_node_id: UUID | None
    agent_id: str | None
    epistemic_level: EpistemicLevel


class AgentStopError(ValueError):
    """An agent execution the run cannot stop (F-18.06)."""


class FollowUpError(ValueError):
    """A follow-up task or alternative model run the run cannot take (F-20.06)."""


class LemmaRecheckError(ValueError):
    """A lemma the run cannot verify again (F-20.07)."""


EXPERIMENT_CHANGES = frozenset({"parameters", "seed", "precision", "tolerance"})
"""Settings of a simulation a person may change; the experiment itself stays (F-20.08)."""


class ExperimentChangeError(ValueError):
    """Experiment settings the run cannot change into a new version (F-20.08)."""


class EscalationError(ValueError):
    """An escalation the run cannot resolve (F-20.11)."""


class BudgetChangeError(ValueError):
    """A budget change the run cannot take (F-20.02)."""


class ControlledRun(Protocol):
    """What the interventions need from the run they act on."""

    @property
    def run(self) -> Run: ...

    @property
    def ended(self) -> bool:
        """The run has its final status."""
        ...

    @property
    def agents(self) -> Collection[str]: ...

    @property
    def launched(self) -> Mapping[UUID, AgentTask]:
        """Task of every execution the run started."""
        ...

    @property
    def verified_lemmas(self) -> Mapping[UUID, tuple[UUID, UUID]]:
        """Per lemma the execution and verification result of its latest ``lemma.verified``."""
        ...

    @property
    def simulations(self) -> Mapping[UUID, tuple[UUID, int, UUID | None]]:
        """Per simulation run its execution, experiment version and origin run."""
        ...

    async def pause(self, reason: str | None) -> None: ...

    async def resume(self) -> None: ...

    def stop(self) -> None: ...

    def cancel_execution(self, execution_id: UUID, reason: str) -> bool:
        """Cancel one active execution; ``False`` if it is not active."""
        ...

    def used(self) -> dict[str, float | None]:
        """Consumption per changeable limit; ``None`` when not measured."""
        ...

    def apply_budget(
        self,
        budget: RunBudget,
        changed: Collection[str],
        runtime_used: float,
        reason: str | None,
    ) -> None: ...

    def escalated_node(self, escalation_id: UUID) -> UUID | None:
        """Proof node of an open escalation."""
        ...

    def close_escalation(self, escalation_id: UUID, resolution: str) -> None: ...

    def enqueue(self, task: AgentTask) -> None: ...

    def emit(self, type_: str, payload: Payload, *, proof_node_id: UUID | None = None) -> None: ...


class RunControl:
    """Control surface of one run; ``api.control.RunController`` describes it."""

    def __init__(
        self,
        run: ControlledRun,
        *,
        investigators: Mapping[str, str] | None = None,
        search_budget: SearchBudgetController | None = None,
    ) -> None:
        """``investigators`` names the agent of each model profile."""
        self._run = run
        self._investigators = dict(investigators or {})
        self._search_budget = search_budget
        self._hints: dict[UUID, Hint] = {}
        self._instructions: dict[UUID, int] = {}
        self._experiment_versions: dict[UUID, int] = {}
        """Per first run of an experiment the highest version asked for so far (F-20.08)."""

    @property
    def run(self) -> Run:
        return self._run.run

    def execution_agent(self, execution_id: UUID) -> str | None:
        """The agent of an execution of this run, ``None`` if unknown."""
        task = self._run.launched.get(execution_id)
        return None if task is None else task.agent_id

    async def pause(self, reason: str | None = None) -> None:
        """Pause all agents within ``control_timeout``; laggards are cancelled and requeued."""
        if self.run.status is not RunStatus.RUNNING or self._run.ended:
            return
        await self._run.pause(reason)

    async def resume(self) -> None:
        """Let paused agents continue and start queued tasks again."""
        if self.run.status is not RunStatus.PAUSED or self._run.ended:
            return
        await self._run.resume()

    def stop(self) -> None:
        """End the run as ``CANCELLED``."""
        self._run.stop()

    def stop_agent(self, execution_id: UUID, reason: str | None = None) -> None:
        """Cancel one running agent execution; the run and the other agents go on (F-18.06).

        The agent ends with ``agent.status.changed`` ``CANCELLED`` and the reason "stopped by a
        person", followed by ``reason`` if given. Its events stay; a new attempt is a follow-up.

        Raises:
            AgentStopError: The run has ended or the execution is not active.
        """
        if self._run.ended:
            raise AgentStopError("run has ended")
        stop_reason = "stopped by a person" + (f": {reason}" if reason else "")
        if not self._run.cancel_execution(execution_id, stop_reason):
            raise AgentStopError(f"agent execution {execution_id} is not active")

    def change_budget(self, limits: Mapping[str, int | float], reason: str | None = None) -> None:
        """Raise or lower limits of the run budget while it runs or is paused (F-20.02).

        ``limits`` maps ``RunBudget`` fields to their new value. The change is written as
        ``budget.updated`` with the new ``limits`` and ``reason``; a new runtime limit moves the
        deadline of the running ``execute``. The caller checks quotas and rights.

        Raises:
            BudgetChangeError: The run has ended, a field is unknown or a limit would fall below
                what the run has used already.
        """
        if self._run.ended:
            raise BudgetChangeError("run has ended")
        unknown = set(limits) - _CHANGEABLE_LIMITS
        if unknown:
            raise BudgetChangeError(f"limits cannot be changed: {', '.join(sorted(unknown))}")
        used = self._run.used()
        for field, value in limits.items():
            spent = used[field]
            if spent is not None and value < spent:
                raise BudgetChangeError(f"{field} {value} is below the {spent:g} used")
        try:
            budget = RunBudget.model_validate(
                self.run.budget.model_dump() | dict(limits), strict=False
            )
        except ValidationError as error:
            raise BudgetChangeError(str(error.errors()[0]["msg"])) from None
        self._run.apply_budget(budget, limits.keys(), used["max_runtime_seconds"] or 0.0, reason)

    def prioritize(
        self, branch_id: UUID, priority: BranchPriority, reason: str | None = None
    ) -> BranchPrioritized:
        """Change the priority of a branch of the run's proof search (UI §10.1; F-20.13).

        ``search_budget`` is the budget controller of the proof search this run drives. The
        orchestrator writes the returned ``branch.prioritized`` to the run log, so that
        controller must not write it to the run log itself.

        Raises:
            BranchPriorityError: The run has ended or has no proof search, the branch is unknown
                to the search, or it already has ``priority``.
        """
        if self._run.ended:
            raise BranchPriorityError("run has ended")
        search = self._search_budget
        if search is None:
            raise BranchPriorityError("run has no proof search")
        if not search.knows(branch_id):
            raise BranchPriorityError(f"branch {branch_id} is unknown to the proof search")
        try:
            payload = search.prioritize(branch_id, priority, reason)
        except ValueError as error:
            raise BranchPriorityError(str(error)) from None
        self._run.emit("branch.prioritized", payload)
        return payload

    def investigate(
        self,
        parent_branch_id: UUID,
        *,
        strategy: str,
        max_runtime_seconds: float,
        model_profile: str,
        proof_node_id: UUID | None = None,
        reason: str | None = None,
    ) -> UUID:
        """Start a new attempt linked to ``parent_branch_id`` (UI §10.3; F-20.04).

        ``model_profile`` names the agent through ``investigators``. The request is written as
        ``branch.investigation.requested`` with the new branch id, then a task with its own time
        budget is queued; a paused run starts it on resume. Nothing of the existing branch
        changes: the agent writes the new attempt with its own events.

        Returns:
            The id of the new branch.

        Raises:
            InvestigationError: The run has ended or the profile has no agent.
        """
        if self._run.ended:
            raise InvestigationError("run has ended")
        agent_id = self._investigators.get(model_profile)
        if agent_id is None or agent_id not in self._run.agents:
            raise InvestigationError(f"model profile {model_profile!r} has no agent")
        branch_id = uuid4()
        task = AgentTask(
            task_id=f"investigate-{branch_id}",
            agent_id=agent_id,
            input={
                "branch_id": str(branch_id),
                "parent_branch_id": str(parent_branch_id),
                "proof_node_id": None if proof_node_id is None else str(proof_node_id),
                "strategy": strategy,
                "model_profile": model_profile,
            },
            max_runtime_seconds=max_runtime_seconds,
        )
        self._run.emit(
            "branch.investigation.requested",
            BranchInvestigationRequested(
                branch_id=branch_id,
                parent_branch_id=parent_branch_id,
                proof_node_id=proof_node_id,
                task_id=task.task_id,
                agent_id=agent_id,
                strategy=strategy,
                max_runtime_seconds=max_runtime_seconds,
                model_profile=model_profile,
                reason=reason,
            ),
        )
        self._run.enqueue(task)
        return branch_id

    def add_hint(
        self,
        *,
        text: str,
        artifact: ArtifactRef,
        author: SourceRef,
        command_id: str,
        proof_node_id: UUID | None = None,
        agent_id: str | None = None,
        hint_id: UUID | None = None,
    ) -> HintAdded:
        """Record a hint for a subgoal or an agent (UI §5.3, §10.1; F-20.05).

        Without ``hint_id`` this is version 1 of a new hint; with it, the next version of that
        hint, which must keep its target. ``hint.added`` is written first; attempts that start
        afterwards see the current version in ``AgentContext.hints``. Running attempts and
        earlier versions are not changed.

        Raises:
            HintError: The run has ended, the agent or the hint is unknown, or a new version
                changes the target.
        """
        if self._run.ended:
            raise HintError("run has ended")
        if agent_id is not None and agent_id not in self._run.agents:
            raise HintError(f"unknown agent {agent_id!r}")
        version = 1
        if hint_id is None:
            hint_id = uuid4()
        else:
            previous = self._hints.get(hint_id)
            if previous is None:
                raise HintError(f"unknown hint {hint_id}")
            if (previous.proof_node_id, previous.agent_id) != (proof_node_id, agent_id):
                raise HintError("a new version of a hint keeps its target")
            version = previous.version + 1
        try:
            payload = HintAdded(
                hint_id=hint_id,
                version=version,
                artifact=artifact,
                proof_node_id=proof_node_id,
                agent_id=agent_id,
                author=author,
                command_id=command_id,
            )
        except ValidationError as error:
            raise HintError(str(error)) from None
        self._run.emit("hint.added", payload)
        self._hints[hint_id] = Hint(
            hint_id=hint_id,
            version=version,
            text=text,
            proof_node_id=proof_node_id,
            agent_id=agent_id,
            epistemic_level=payload.epistemic_level,
        )
        return payload

    def hints_for(self, agent_id: str) -> tuple[Hint, ...]:
        """Current versions of all subgoal hints and of the hints addressed to ``agent_id``."""
        return tuple(h for h in self._hints.values() if h.agent_id in (None, agent_id))

    def follow_up(
        self,
        origin_execution_id: UUID,
        *,
        instruction: str | None = None,
        model_profile: str | None = None,
        strategy: str | None = None,
        max_runtime_seconds: float | None = None,
        reason: str | None = None,
    ) -> str:
        """Queue a new agent run linked to an earlier execution (UI §5.3, §10.1; F-20.06).

        With ``instruction`` the run gets a new versioned instruction (follow-up task); with
        ``model_profile`` it runs on the agent of that profile instead of the original agent
        (alternative model). ``strategy`` and ``max_runtime_seconds`` change the strategy and the
        time budget of the new attempt (F-18.06). The new task repeats the original input and adds
        the link fields. The request is written as ``agent.follow_up.requested``; the original
        execution and its events are not touched.

        Returns:
            The task id of the new run; its ``agent.started`` names it.

        Raises:
            FollowUpError: The run has ended, the execution is unknown, nothing is changed, or
                the profile has no agent.
        """
        if self._run.ended:
            raise FollowUpError("run has ended")
        if all(c is None for c in (instruction, model_profile, strategy, max_runtime_seconds)):
            raise FollowUpError(
                "a follow-up needs an instruction, a model profile, a strategy or a runtime"
            )
        origin = self._run.launched.get(origin_execution_id)
        if origin is None:
            raise FollowUpError(f"unknown agent execution {origin_execution_id}")
        agent_id = origin.agent_id
        if model_profile is not None:
            profile_agent = self._investigators.get(model_profile)
            if profile_agent is None or profile_agent not in self._run.agents:
                raise FollowUpError(f"model profile {model_profile!r} has no agent")
            agent_id = profile_agent
        version = None
        if instruction is not None:
            version = self._instructions.get(origin_execution_id, 0) + 1
            self._instructions[origin_execution_id] = version
        task = AgentTask(
            task_id=f"follow-up-{uuid4()}",
            agent_id=agent_id,
            workflow_step=origin.workflow_step,
            input={
                **origin.input,
                "follow_up_of": str(origin_execution_id),
                "instruction": instruction,
                "instruction_version": version,
                "model_profile": model_profile,
                **({} if strategy is None else {"strategy": strategy}),
            },
            parent_task_id=origin.task_id,
            max_runtime_seconds=(
                origin.max_runtime_seconds if max_runtime_seconds is None else max_runtime_seconds
            ),
        )
        self._run.emit(
            "agent.follow_up.requested",
            AgentFollowUpRequested(
                origin_execution_id=origin_execution_id,
                origin_agent_id=origin.agent_id,
                origin_task_id=origin.task_id,
                task_id=task.task_id,
                agent_id=agent_id,
                model_profile=model_profile,
                instruction=instruction,
                instruction_version=version,
                strategy=strategy,
                max_runtime_seconds=max_runtime_seconds,
                reason=reason,
            ),
        )
        self._run.enqueue(task)
        return task.task_id

    def recheck_lemma(self, lemma_id: UUID, reason: str | None = None) -> str:
        """Queue a new verification run of a lemma verified in this run (UI §10.1; F-20.07).

        The task of the execution that wrote the latest ``lemma.verified`` for ``lemma_id`` runs
        again on the same agent, with ``recheck_of`` naming the earlier verification result. The
        request is written as ``lemma.recheck.requested``. The new check archives its own result;
        the earlier result, its archive and its events are not touched.

        Returns:
            The task id of the new run; its ``agent.started`` names it.

        Raises:
            LemmaRecheckError: The run has ended or has no verified lemma ``lemma_id``.
        """
        if self._run.ended:
            raise LemmaRecheckError("run has ended")
        verified = self._run.verified_lemmas.get(lemma_id)
        if verified is None:
            raise LemmaRecheckError(f"lemma {lemma_id} has no verification in this run")
        execution_id, result_id = verified
        origin = self._run.launched[execution_id]
        task = AgentTask(
            task_id=f"lemma-recheck-{uuid4()}",
            agent_id=origin.agent_id,
            workflow_step=origin.workflow_step,
            input={**origin.input, "recheck_of": str(result_id)},
            parent_task_id=origin.task_id,
            max_runtime_seconds=origin.max_runtime_seconds,
        )
        self._run.emit(
            "lemma.recheck.requested",
            LemmaRecheckRequested(
                lemma_id=lemma_id,
                origin_execution_id=execution_id,
                origin_verification_result_id=result_id,
                task_id=task.task_id,
                agent_id=origin.agent_id,
                reason=reason,
            ),
        )
        self._run.enqueue(task)
        return task.task_id

    def change_experiment(
        self, simulation_run_id: UUID, changes: JsonObject, reason: str | None = None
    ) -> str:
        """Queue a new version of a simulation with changed settings (UI §10.1; F-20.08).

        ``changes`` may hold ``parameters`` (merged key by key into the settings of the run),
        ``seed``, ``precision`` and ``tolerance``. The task of the execution that wrote
        ``simulation.run.completed`` for ``simulation_run_id`` runs again on the same agent with
        the changed settings, so the new run starts from the settings of the run it is based on,
        also when that run was a version itself. The request is written as
        ``experiment.version.requested``. The new run has its own id, samples and result
        artifact and writes ``simulation.run.completed`` with ``version`` and ``derived_from``;
        the earlier run, its samples, artifact and events are not touched. A version number
        belongs to a request: if the run fails, its number stays unused.

        Returns:
            The task id of the new run; its ``agent.started`` names it.

        Raises:
            ExperimentChangeError: The run has ended, ``simulation_run_id`` is no simulation of
                this run, the task was no single ``simulation``, the settings are invalid or
                ``changes`` changes nothing.
        """
        if self._run.ended:
            raise ExperimentChangeError("run has ended")
        known = self._run.simulations.get(simulation_run_id)
        if known is None:
            raise ExperimentChangeError(f"simulation {simulation_run_id} is not part of this run")
        execution_id = known[0]
        unknown = sorted(set(changes) - EXPERIMENT_CHANGES)
        if unknown:
            raise ExperimentChangeError(
                f"unknown settings {unknown}; changeable: {sorted(EXPERIMENT_CHANGES)}"
            )
        origin = self._run.launched[execution_id]
        old = origin.input.get("spec")
        if origin.input.get("kind") != "simulation" or not isinstance(old, dict):
            raise ExperimentChangeError(
                "only the settings of a single simulation task can be changed"
            )
        new: JsonObject = {**old, **{k: v for k, v in changes.items() if k != "parameters"}}
        if "parameters" in changes:
            extra = changes["parameters"]
            before = old.get("parameters", {})
            if not isinstance(extra, dict) or not isinstance(before, dict):
                raise ExperimentChangeError("changes.parameters must be an object")
            new["parameters"] = {**before, **extra}
        try:
            SimulationSpec.model_validate(new)
        except ValueError as error:
            raise ExperimentChangeError(f"the changed settings are invalid: {error}") from None
        if new == old:
            raise ExperimentChangeError("the changes leave the settings as they are")
        root = self._root_simulation(simulation_run_id)
        version = self._experiment_versions.get(root, self._run.simulations[root][1]) + 1
        self._experiment_versions[root] = version
        task = AgentTask(
            task_id=f"experiment-version-{uuid4()}",
            agent_id=origin.agent_id,
            workflow_step=origin.workflow_step,
            input={
                **origin.input,
                "spec": new,
                "version": version,
                "derived_from": str(simulation_run_id),
            },
            parent_task_id=origin.task_id,
            max_runtime_seconds=origin.max_runtime_seconds,
        )
        self._run.emit(
            "experiment.version.requested",
            ExperimentVersionRequested(
                origin_simulation_run_id=simulation_run_id,
                origin_execution_id=execution_id,
                version=version,
                changes=dict(changes),
                task_id=task.task_id,
                agent_id=origin.agent_id,
                reason=reason,
            ),
        )
        self._run.enqueue(task)
        return task.task_id

    def _root_simulation(self, simulation_run_id: UUID) -> UUID:
        """The first run of the chain ``simulation_run_id`` belongs to."""
        current = simulation_run_id
        while (
            origin := self._run.simulations[current][2]
        ) is not None and origin in self._run.simulations:
            current = origin
        return current

    def resolve_escalation(self, escalation_id: UUID, resolution: str) -> None:
        """Answer an open escalation; its branch is searched again (UI §10; F-20.11).

        Writes ``human.escalation.resolved`` and wakes agents waiting in
        ``AgentContext.wait_for_resolution``.

        Raises:
            EscalationError: The run has ended or ``escalation_id`` is not open.
        """
        if self._run.ended:
            raise EscalationError("run has ended")
        node_id = self._run.escalated_node(escalation_id)
        if node_id is None:
            raise EscalationError(f"escalation {escalation_id} is not open")
        self._run.emit(
            "human.escalation.resolved",
            HumanEscalationResolved(
                escalation_id=escalation_id, proof_node_id=node_id, resolution=resolution
            ),
            proof_node_id=node_id,
        )
        self._run.close_escalation(escalation_id, resolution)
