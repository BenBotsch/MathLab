"""Running the golden suite (F-11.03) on request."""

import asyncio
from collections.abc import Callable
from datetime import datetime
from uuid import UUID

from mathlab.api.errors import ApiError, ErrorType
from mathlab.api.run_models import (
    GoldenSuiteRequest,
)
from mathlab.api.services.checkers import RunCheckers
from mathlab.benchmarks.golden_suite import (
    SuiteResult,
    confirm_task,
    run_suite,
)
from mathlab.core.attempt_protocol import AttemptBudget
from mathlab.core.target import ConfirmedStatement
from mathlab.model_adapter import ModelAdapter
from mathlab.problems.golden import GoldenList, GoldenTask
from mathlab.storage.artifacts import ArtifactStore


class GoldenSuiteService:
    """Runs golden tasks with their own checker and targets."""

    def __init__(
        self,
        model: Callable[[GoldenTask | None], ModelAdapter],
        model_name: str,
        artifacts: ArtifactStore,
        clock: Callable[[], datetime],
        golden: GoldenList,
        checkers: RunCheckers,
    ) -> None:
        self._model = model
        self._model_name = model_name
        self._artifacts = artifacts
        self._clock = clock
        self._golden = golden
        self._checkers = checkers

    async def golden_suite(self, request: GoldenSuiteRequest) -> SuiteResult:
        """Run the golden suite in a worker thread with its own checker and targets."""
        wanted = request.task_ids
        tasks = [t for t in self._golden.tasks if wanted is None or t.id in wanted]
        missing = set(wanted or ()) - {t.id for t in tasks}
        if missing:
            raise ApiError(ErrorType.NOT_FOUND, f"unknown golden tasks {sorted(missing)}")
        if request.samples < max(request.ks):
            raise ApiError(ErrorType.VALIDATION_ERROR, "samples must be at least the largest k")
        targets: dict[UUID, ConfirmedStatement] = {}
        confirmed: dict[str, ConfirmedStatement] = {}

        def target(task: GoldenTask) -> ConfirmedStatement:
            if task.id not in confirmed:
                confirmed[task.id] = confirm_task(task, self._clock())
                targets[confirmed[task.id].id] = confirmed[task.id]
            return confirmed[task.id]

        budget = AttemptBudget(
            model_calls=request.model_calls, tokens=None, runtime_seconds=request.runtime_seconds
        )
        return await asyncio.to_thread(
            run_suite,
            tasks,
            target,
            self._model,
            self._checkers.factory(targets.get),
            self._artifacts,
            budget=budget,
            samples=request.samples,
            ks=sorted(set(request.ks)),
            model_name=self._model_name,
            benchmark_version=f"v{self._golden.version}",
            clock=self._clock,
        )
