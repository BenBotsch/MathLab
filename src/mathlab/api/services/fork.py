"""Forking a run from a historical state, or re-running it (F-19.08)."""

import json
from collections.abc import Callable, Iterable
from uuid import UUID

from pydantic import (
    ValidationError,
)

from mathlab.access import (
    Principal,
)
from mathlab.api.errors import ApiError, ErrorType
from mathlab.api.run_models import ForkRunRequest, StartedRun, StartRunRequest
from mathlab.api.services.register import ProblemRegister
from mathlab.api.services.start import RunStarter
from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import (
    ProofAttemptStarted,
    RunCreated,
    RunFork,
)
from mathlab.problems.problem_targets import (
    is_registered,
)
from mathlab.search.run_fork import VerifiedPrefixError, fork_state


def requested_model_calls(limit: int, events: Iterable[EventEnvelope]) -> int:
    """The ``model_calls`` a run with ``max_model_calls`` of ``limit`` was started with, at least 1.

    The run limit in ``run.created`` lies above the request: ``prepare_run`` adds one call for
    the check of the last proposal, and the Conjecture Generator one more (F-07.23). The first
    attempt of the search records the request itself in its budget, so a fork takes it from
    there and does not drift upwards by one call per generation. Without that event (the run
    ended before its search began) the limit minus the call of ``prepare_run`` is the best
    estimate; it may exceed the request by the call of the generator.
    """
    for event in events:
        if event.type != "proof.attempt.started":
            continue
        try:
            started = ProofAttemptStarted.model_validate_json(json.dumps(event.payload))
        except ValidationError:
            break
        return max(started.setup.budget.model_calls, 1)
    return max(limit - 1, 1)


class ForkService:
    """Turns a fork request into a start request on the source's target."""

    def __init__(
        self,
        history: Callable[[UUID], list[EventEnvelope]] | None,
        register: ProblemRegister,
        starter: RunStarter,
    ) -> None:
        self._history = history
        self._register = register
        self._starter = starter

    async def fork(
        self, source_id: UUID, request: ForkRunRequest, principal: Principal | None = None
    ) -> StartedRun:
        """Start a new run on the source run's task with provenance on source and sequence.

        The new run names ``source_id`` and ``request.sequence`` in ``run.created``. Limits the
        request leaves out and the project name come from the source's ``run.created``. Nothing
        is written to the source run. The search starts afresh on the same confirmed target; it
        does not yet rebuild the source's search state up to ``sequence``.
        """
        if self._history is None:
            raise ApiError(ErrorType.UNAVAILABLE, "run history not configured")
        events = self._history(source_id)
        created = next((e for e in events if e.type == "run.created"), None)
        if created is None:
            raise ApiError(ErrorType.NOT_FOUND, f"run {source_id} has no run.created")
        last = max(e.sequence for e in events)
        if request.sequence is not None and request.sequence > last:
            raise ApiError(
                ErrorType.VALIDATION_ERROR,
                f"sequence {request.sequence} is after the last event {last} of run {source_id}",
            )
        source = RunCreated.model_validate_json(json.dumps(created.payload))
        if source.post_processes is not None:
            raise ApiError(
                ErrorType.CONFLICT,
                f"run {source_id} post-processes run {source.post_processes} and has no search",
            )
        if source.statement_id is None:
            raise ApiError(
                ErrorType.CONFLICT, f"run {source_id} takes a problem in and has no search"
            )
        state = None
        if request.sequence is not None:
            started = next((e for e in events if e.type == "proof.attempt.started"), None)
            attempt = None if started is None else UUID(str(started.payload["attempt_id"]))
            try:
                state = fork_state(events, request.sequence, attempt)
            except VerifiedPrefixError as error:
                raise ApiError(ErrorType.VALIDATION_ERROR, f"run {source_id} {error}") from error
        imported = is_registered(self._register.events(), source.problem_id)
        return await self._starter.start(
            StartRunRequest(
                golden_task_id=None if imported else source.title,
                problem_id=source.problem_id if imported else None,
                # Only a proposals-only run has no model calls; a fork may ask for some.
                proposals_only=source.max_model_calls == 0 and request.model_calls is None,
                model_calls=request.model_calls
                or requested_model_calls(source.max_model_calls, events),
                runtime_seconds=request.runtime_seconds or source.max_runtime_seconds,
                max_tokens=source.max_tokens,
                max_cost=source.max_cost,
                max_cpu_seconds=source.max_cpu_seconds,
                max_gpu_seconds=source.max_gpu_seconds,
                agent=source.agent_quota,
                project=source.project,
            ),
            forked_from=RunFork(run_id=source_id, sequence=request.sequence),
            fork=state,
            principal=principal,
        )
