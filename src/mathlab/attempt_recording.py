"""Attempt events of a proof agent: ``proof.attempt.started`` and ``.finished`` (F-07.17).

A proof agent (Tactic Generator, Search Agent) writes ``proof.attempt.started`` before its first
model call and ``proof.attempt.finished`` when its task ends, both with the ``attempt_id`` of the
task. The counter "Suchversuche" of ``GET /runs/{run_id}`` counts these attempts (UI §3.2).

``AttemptSpec`` carries what the agent cannot know itself: the problem, the environment, the
hardware and the budget of the attempt (ARCH §9.2). ``RunLauncher`` and the golden suite capture
the environment once per process with ``current_environment``.

Assumptions: The model CLI reports no weight checksum, so ``weights`` is the requested model
name, which the CLI resolves to fixed weights. An agent without random draws records seed 0.
"""

import os
import platform
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path
from uuid import UUID

from mathlab.core.attempt_protocol import AttemptBudget, AttemptSetup, ModelSetup
from mathlab.core.environment import EnvironmentInfo, collect_environment, fingerprint
from mathlab.core.event_types import ProofAttemptFinished, ProofAttemptStarted
from mathlab.model_adapter import InferenceConfig, ModelCall
from mathlab.orchestrator import AgentContext


@cache
def current_environment() -> EnvironmentInfo:
    """The environment of this process, captured once; Git is read in the working directory."""
    return collect_environment(Path.cwd())


def hardware() -> str:
    """Short description of the machine, e.g. ``AMD64:16 cpus``."""
    return f"{platform.machine() or 'unknown'}:{os.cpu_count() or 0} cpus"


@dataclass(frozen=True)
class AttemptSpec:
    """Context of the attempts of one run that the agent cannot derive itself."""

    problem_id: UUID
    budget: AttemptBudget
    environment: EnvironmentInfo = field(default_factory=current_environment)
    hardware: str = field(default_factory=hardware)
    dataset_version: str | None = None


@dataclass
class _Open:
    began: float
    model_calls: int = 0
    input_tokens: int | None = None
    output_tokens: int | None = None
    retries: int = 0


def _add(total: int | None, value: int | None) -> int | None:
    if value is None:
        return total
    return (total or 0) + value


class AttemptLog:
    """Writes exactly one start and one end event per attempt of an agent.

    A paused task is cancelled and requeued (F-07.03); the rerun calls ``start`` again, which is
    a no-op for an attempt already open.
    """

    def __init__(
        self,
        spec: AttemptSpec,
        *,
        agent_version: str,
        strategy_id: str,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self.spec = spec
        self._agent_version = agent_version
        self._strategy_id = strategy_id
        self._monotonic = monotonic
        self._open: dict[UUID, _Open] = {}

    def start(
        self,
        ctx: AgentContext,
        attempt_id: UUID,
        formal_statement_id: UUID,
        config: InferenceConfig,
        seed: int = 0,
    ) -> None:
        """Write ``proof.attempt.started`` unless the attempt is already open."""
        if attempt_id in self._open:
            return
        spec = self.spec
        setup = AttemptSetup(
            environment=spec.environment,
            environment_fingerprint=fingerprint(spec.environment),
            model=ModelSetup(
                name=config.model,
                version=config.model,
                weights=config.model,
                prompt_version=config.prompt_version,
                quantization=None,
                parameters=config.parameters,
            ),
            dataset_version=spec.dataset_version,
            benchmark_version=None,
            seed=seed,
            hardware=spec.hardware,
            budget=spec.budget,
        )
        ctx.emit(
            "proof.attempt.started",
            ProofAttemptStarted(
                attempt_id=attempt_id,
                problem_id=spec.problem_id,
                formal_statement_id=formal_statement_id,
                parent_attempt_id=None,
                agent_id=ctx.task.agent_id,
                agent_version=self._agent_version,
                strategy_id=self._strategy_id,
                strategy_parameters={},
                setup=setup,
            ),
        )
        self._open[attempt_id] = _Open(began=self._monotonic())

    def model_call(self, attempt_id: UUID, call: ModelCall) -> None:
        """Count one model call of an open attempt."""
        open_ = self._open[attempt_id]
        open_.model_calls += 1
        open_.input_tokens = _add(open_.input_tokens, call.input_tokens)
        open_.output_tokens = _add(open_.output_tokens, call.output_tokens)
        open_.retries += call.attempts - 1

    def finish(
        self, ctx: AgentContext, attempt_id: UUID, stop_reason: str, unresolved_goals: int
    ) -> None:
        """Write ``proof.attempt.finished`` for an open attempt and close it."""
        open_ = self._open.pop(attempt_id)
        elapsed = max(0.0, self._monotonic() - open_.began)
        budget = self.spec.budget
        tokens_used = _add(open_.input_tokens, open_.output_tokens)
        ctx.emit(
            "proof.attempt.finished",
            ProofAttemptFinished(
                attempt_id=attempt_id,
                unresolved_goals=unresolved_goals,
                duration_ms=int(elapsed * 1000),
                model_calls=open_.model_calls,
                input_tokens=open_.input_tokens,
                output_tokens=open_.output_tokens,
                peak_memory_bytes=None,
                retries=open_.retries,
                stop_reason=stop_reason,
                remaining_budget=AttemptBudget(
                    model_calls=max(0, budget.model_calls - open_.model_calls),
                    tokens=None
                    if budget.tokens is None
                    else max(0, budget.tokens - (tokens_used or 0)),
                    runtime_seconds=max(0.0, budget.runtime_seconds - elapsed),
                ),
                recommended_next_experiment=None,
            ),
        )


__all__ = ["AttemptLog", "AttemptSpec", "current_environment", "hardware"]
