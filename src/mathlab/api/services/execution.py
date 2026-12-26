"""Executing runs in the background and keeping the recently ended ones."""

import asyncio
import contextlib
import functools
import logging
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Mapping
from datetime import datetime
from uuid import UUID, uuid4

from mathlab.api.errors import ApiError, ErrorType
from mathlab.api.services.checkers import RunCheckers
from mathlab.api.services.ledger import RunLedger
from mathlab.benchmarks.golden_suite import (
    SEARCH_AGENT,
)
from mathlab.bus import DeferredSink, EventWriteError, ResearchEventBus
from mathlab.core.contracts import (
    RequestContext,
)
from mathlab.core.event_types import (
    Payload,
    RunCompleted,
    RunCreated,
    SymbolicCalculationCompleted,
    SymbolicReconstructionCompleted,
)
from mathlab.core.event_versions import current_version
from mathlab.core.run import (
    Run,
    RunStatus,
    StopReason,
)
from mathlab.core.target import ConfirmedStatement
from mathlab.core.tracing import bound_trace
from mathlab.orchestrator import Agent, AgentTask, Driver, EventSink, Orchestrator
from mathlab.problems.problem_classifier import CLASSIFIED, RuleClassifier, classified
from mathlab.proofs.reconstruction import reconstruct_calculation
from mathlab.proposal_run import ProposalWaiter
from mathlab.run_control import RunControl
from mathlab.search_budget import SearchBudgetController
from mathlab.storage.artifacts import ArtifactStore
from mathlab.storage.events import EventDraft

RECONSTRUCTION_TIMEOUT_SECONDS = 300.0
"""Limit per tactic; the run's own time limit applies as well."""
DEFAULT_ENDED_RUNS = 1024
"""Ended runs whose target the launcher keeps, so proposals to them can still be checked."""

log = logging.getLogger("mathlab.api.runs")
"""One logger for all run services, under the name of the routes."""


RunDriver = Callable[[Orchestrator, EventSink], Awaitable[None]]
"""A driver of one run, given its orchestrator and the sink of its events (F-22.09)."""


class RunExecutor:
    """Holds the running orchestrators, their tasks and their targets."""

    def __init__(
        self,
        bus: ResearchEventBus,
        artifacts: ArtifactStore,
        clock: Callable[[], datetime],
        checkers: RunCheckers,
        ledger: RunLedger,
        control_timeout: float,
        investigators: Mapping[str, str] | None,
        on_run_end: Callable[[UUID], None] | None,
        on_late_proof: Callable[[UUID], None] | None,
        ended_runs: int,
    ) -> None:
        if ended_runs < 0:
            raise ValueError("ended_runs must not be negative")
        self._ended_runs = ended_runs
        self._bus = bus
        self._artifacts = artifacts
        self._clock = clock
        self._checkers = checkers
        self._ledger = ledger
        self._control_timeout = control_timeout
        self._investigators = dict(
            {"default": SEARCH_AGENT} if investigators is None else investigators
        )
        self._on_run_end = on_run_end
        self._on_late_proof = on_late_proof
        self._ended: OrderedDict[UUID, None] = OrderedDict()
        """Ended runs whose target and attempt are still held for proposals, oldest first."""
        self._end_hooks: dict[UUID, bool] = {}
        """Runs whose end hook has not finished; ``True`` while it runs."""
        self._late_proofs: set[UUID] = set()
        """Runs a proposal proved while their end hook ran; it may have missed the proof."""
        self.controllers: dict[UUID, RunControl] = {}
        """Controls of the executing runs; pass this mapping to the ``CommandService``."""
        self.tasks: dict[UUID, asyncio.Task[object]] = {}
        self.runs: dict[UUID, tuple[ConfirmedStatement, UUID]] = {}
        """Target and attempt of executing and recently ended runs; proposals check against them."""
        self.waiters: dict[UUID, ProposalWaiter] = {}
        """Waiting agents of the executing proposals-only runs."""

    async def launch(
        self,
        run: Run,
        created: RunCreated,
        target: ConfirmedStatement | None,
        attempt_id: UUID,
        *,
        agents: dict[str, Agent],
        computing: dict[str, Agent],
        tasks: list[AgentTask],
        search: SearchBudgetController | None,
        waiter: ProposalWaiter | None,
        driver: RunDriver | None = None,
    ) -> None:
        """Store ``run.created`` and execute ``tasks`` in the background.

        A run without ``target`` proves nothing (F-22.11): its problem is not classified, and it
        takes no proposals.

        The ledger entry is made before the first ``await``, so a quota check made right before
        this call cannot be overtaken by another start.

        Raises:
            ApiError: ``UNAVAILABLE`` if ``run.created`` cannot be stored; no run starts then.
        """
        self._ledger.created[run.id] = created
        if target is not None:
            self._checkers.targets[target.id] = target
            self.runs[run.id] = (target, attempt_id)
        self._end_hooks[run.id] = False
        if waiter is not None:
            self.waiters[run.id] = waiter
        sink = DeferredSink(self._bus)  # writes do not stall stream and control API (F-14.15)
        orchestrator = Orchestrator(
            run,
            sink,
            {**agents, **computing},
            clock=self._clock,
            control_timeout=self._control_timeout,
            fail_run_on_agent_failure=True,  # a crashed agent fails the run (F-14.17)
            investigators=self._investigators,
            search_budget=search,
            reconstruct=self._reconstruct,
            auxiliary=computing,
        )
        self.controllers[run.id] = orchestrator.control
        try:
            # Event 1 of the run (F-14.18), stored before the answer and the first agent (F-14.26).
            await self._publish(orchestrator, "run.created", created)
        except BaseException as error:
            del self.controllers[run.id], self._ledger.created[run.id]
            self.runs.pop(run.id, None)
            del self._end_hooks[run.id]
            self.waiters.pop(run.id, None)
            if target is not None:
                self._forget_target(target)
            if not isinstance(error, Exception):
                raise
            log.exception("could not store run.created of run %s", run.id)
            raise ApiError(ErrorType.UNAVAILABLE, "the run could not be stored") from error
        drive = None if driver is None else functools.partial(driver, orchestrator, sink)
        running: asyncio.Task[object] = asyncio.create_task(
            self._execute(run.id, orchestrator, tasks, drive)
        )
        self.tasks[run.id] = running

        def finished(_: asyncio.Task[object]) -> None:
            # Executing runs and the last ``ended_runs`` ended ones stay in memory (F-14.16), so
            # proposals to a recently ended run still find its target.
            self.controllers.pop(run.id, None)
            self.tasks.pop(run.id, None)
            self.waiters.pop(run.id, None)
            self._ended[run.id] = None
            while len(self._ended) > self._ended_runs:
                oldest = self._ended.popitem(last=False)[0]
                forgotten = self.runs.pop(oldest, None)
                if forgotten is not None:
                    self._forget_target(forgotten[0])
            self._ledger.forget_ended(run.id)

        running.add_done_callback(finished)

    def _forget_target(self, target: ConfirmedStatement) -> None:
        """Drop ``target`` unless another held run uses it; runs on a problem share its target."""
        if all(held.id != target.id for held, _ in self.runs.values()):
            self._checkers.targets.pop(target.id, None)

    async def _reconstruct(
        self, calculation: SymbolicCalculationCompleted, trace_id: UUID
    ) -> SymbolicReconstructionCompleted | None:
        """Check the identity of a run's calculation in Lean, as its own lemma (F-05.12)."""
        return await reconstruct_calculation(
            calculation,
            self._checkers.lemmas,
            self._checkers.lemma_checker,
            self._artifacts,
            RequestContext(
                trace_id=trace_id,
                idempotency_key=f"reconstruct-{calculation.evidence_id}",
                timeout_seconds=RECONSTRUCTION_TIMEOUT_SECONDS,
            ),
            created_at=self._clock(),
        )

    async def _execute(
        self,
        run_id: UUID,
        orchestrator: Orchestrator,
        tasks: list[AgentTask],
        driver: Driver | None,
    ) -> object:
        try:
            await self._classify(orchestrator)
            if driver is None:
                return await orchestrator.execute(tasks)
            return await orchestrator.execute(tasks, driver=driver)
        except Exception:
            await self._record_crash(run_id, orchestrator)
            return None
        finally:
            # The run has ended only once its queued events are stored (F-14.15). A failed
            # write is already logged by the bus and must not skip the run-end hook.
            with contextlib.suppress(EventWriteError):
                await self._bus.flush(run_id)
            self._end_hooks[run_id] = True
            if self._on_run_end is not None:
                await asyncio.to_thread(self._on_run_end, run_id)
            del self._end_hooks[run_id]
            if run_id in self._late_proofs:
                self._late_proofs.discard(run_id)
                await self.late_proof(run_id)

    async def late_proof(self, run_id: UUID) -> None:
        """Hand a proof the end hook did not see to ``on_late_proof`` (F-10.29).

        Before the hook has started there is nothing to do: the proof is stored already, so
        the hook reads it. While it runs, the call waits until it has finished.
        """
        if self._on_late_proof is None:
            return
        running = self._end_hooks.get(run_id)
        if running is None:
            await asyncio.to_thread(self._on_late_proof, run_id)
        elif running:
            self._late_proofs.add(run_id)

    async def _classify(self, orchestrator: Orchestrator) -> None:
        """Write ``problem.classified`` for a started run (ARCH §7.1 step 6; F-21.14).

        The classifier reads only the target statement. The result describes the problem and
        steers nothing here, so a run whose classification cannot be written goes on without.
        """
        run = orchestrator.run
        if run.id not in self.runs:  # no target
            return
        try:
            classifier = RuleClassifier()
            classification = classifier.classify(self.runs[run.id][0].lean_code)
            payload = classified(run.problem_id, classification, classifier)
            await self._publish(orchestrator, CLASSIFIED, payload)
        except Exception:
            log.exception("could not classify the problem of run %s", run.id)

    async def _record_crash(self, run_id: UUID, orchestrator: Orchestrator) -> None:
        """Log the exception being handled and end the run ``FAILED`` with ``INTERNAL_ERROR``.

        Nobody awaits a background run, so without this the exception would surface only as an
        asyncio warning and the run would stay ``RUNNING`` in the read model (F-14.17).
        ``publish`` bypasses the failed-run mark of the writer queue, so the closing event is
        stored even when the crash was a failed write.
        """
        with bound_trace(orchestrator.trace_id):
            log.exception("run %s crashed", run_id)
            completed = RunCompleted(
                final_status=RunStatus.FAILED, stop_reason=StopReason.INTERNAL_ERROR
            )
            try:
                await self._publish(orchestrator, "run.completed", completed)
            except Exception:
                # The next server start closes the run with BACKEND_RESTART (F-14.13).
                log.exception("could not store run.completed for crashed run %s", run_id)

    async def _publish(self, orchestrator: Orchestrator, type_: str, payload: Payload) -> None:
        """Write an event of the run itself and wait until it is stored."""
        await self._bus.publish(
            EventDraft(
                event_id=uuid4(),
                timestamp=self._clock(),
                type=type_,
                schema_version=current_version(type_),
                run_id=orchestrator.run.id,
                trace_id=orchestrator.trace_id,
                payload=payload.model_dump(mode="json"),
                problem_id=orchestrator.run.problem_id,
            )
        )

    async def close(self) -> None:
        """Cancel every executing run and wait until its events are stored (F-00.12).

        Call it while the loop still works. When the loop itself cancels the runs at its end, an
        agent may report its status only after the worker threads are gone, and it is lost.
        """
        running = list(self.tasks.values())
        for task in running:
            task.cancel()
        await asyncio.gather(*running, return_exceptions=True)
        await self._bus.flush()

    async def wait(self, run_id: UUID) -> None:
        """Wait until ``run_id`` has ended; returns at once if it is not executing."""
        running = self.tasks.get(run_id)
        if running is not None:
            await asyncio.shield(running)
