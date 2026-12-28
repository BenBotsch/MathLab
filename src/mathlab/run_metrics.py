"""Run metrics of UI §12.1 derived from the event log (ARCH §10.1; F-09.05).

``RunMetricsProjection`` follows the ``Projection`` protocol and keeps one ``RunMetrics`` per
run. Every value is computed from events only, so replaying the log (``rebuild_run_metrics``)
gives exactly the state the projection reached live.

Definitions:

* Agents are active while ``RUNNING`` or ``PAUSED``, completed in any terminal status; the
  status comes from :class:`mathlab.storage.projections.AgentStateProjection`.
* Open obligations are goals of the proof graph whose node is not ``VERIFIED``. ARCH §10.1
  warns that this number can rise with a good decomposition, so it is not a progress value.
* A check is one checker verdict: ``proof.step.verified``/``rejected``, ``proof.completed`` or
  ``proof.verification.failed``. A ``proof.completed`` that names the result of a verified step
  repeats that step's check and is not counted again (F-04.19). The solver error rate
  and the rate per failure class (F-09.03) are failed checks divided by all checks. A rejection
  without ``failure_code`` counts as ``UNCLASSIFIED``.
* Times are seconds from the run's first event to the first ``lemma.verified`` or
  ``proof.completed``.
* Resources and costs come from ``usage.recorded``, one event per call (F-23.05): tokens, cost,
  CPU and GPU seconds are summed per run and per agent (``usage_by_agent``). A model call
  (``model.complete``) without a token count is counted in ``calls_without_token_count`` instead of
  being read as 0. Cost, CPU and GPU stay ``None`` until a call reports them (ADR-0003: not
  measured is not free). Lean checks report their sandbox CPU time as ``lean.verify`` calls
  without a model (F-09.08).
  ``attempts_without_token_count`` still counts finished attempts that report no tokens; their
  token figures are not added, because the calls already carry them. Memory is the largest peak
  reported by a call or an attempt.
* ``verified_progress`` is modelled in :mod:`mathlab.proofs.verified_progress` (F-09.07). It rises
  only on checker verdicts and is 1 exactly when the checker confirmed a target of the run.
* ``estimated_solvability`` is an ``Estimate`` (F-12.03 will provide calibrated values), never a
  verified quantity (UI §12.2).
"""

from collections import Counter
from collections.abc import Iterable
from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import (
    LemmaVerified,
    ProofAttemptFinished,
    ProofAttemptStarted,
    ProofBranchCreated,
    ProofCompleted,
    ProofStepRejected,
    ProofStepVerified,
    ProofVerificationFailed,
    UsageRecorded,
    validate_payload,
)
from mathlab.core.failures import FailureClass
from mathlab.core.revocation import effective_events
from mathlab.core.status import AgentStatus, ProofNodeStatus
from mathlab.proofs.verified_progress import VerifiedProgress
from mathlab.storage.projections import AgentStateProjection, ProofGraphProjection

_ACTIVE = {AgentStatus.RUNNING, AgentStatus.PAUSED}
_CLOSED = frozenset({ProofNodeStatus.VERIFIED, ProofNodeStatus.REFUTED, ProofNodeStatus.ABANDONED})


def is_open_goal(status: ProofNodeStatus) -> bool:
    """A goal is open unless it is verified, refuted or abandoned (F-14.19)."""
    return status not in _CLOSED


class _View(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Estimate(_View):
    """A model estimate, labelled as such; ``source_attempt_id`` reported it."""

    kind: Literal["ESTIMATE"] = "ESTIMATE"
    value: float
    source_attempt_id: UUID


MODEL_OPERATION = "model.complete"
"""``operation`` of a model call; the value of ``Tool.MODEL_COMPLETE``."""


class Usage(_View):
    """Summed resources and cost of the calls of one agent or one run (F-23.05)."""

    calls: int = 0
    model_calls: int = 0
    """``model.complete`` calls; tool calls such as ``lean.verify`` report no tokens."""
    tokens: int = 0
    calls_without_token_count: int = 0
    cost: float | None = None
    cpu_seconds: float | None = None
    gpu_seconds: float | None = None
    peak_memory_bytes: int | None = None

    def add(self, p: UsageRecorded) -> "Usage":
        """This usage plus the call ``p``."""
        measured = p.input_tokens is not None or p.output_tokens is not None
        model = p.operation == MODEL_OPERATION
        return Usage(
            calls=self.calls + 1,
            model_calls=self.model_calls + model,
            tokens=self.tokens + (p.input_tokens or 0) + (p.output_tokens or 0),
            calls_without_token_count=self.calls_without_token_count + (model and not measured),
            cost=_sum(self.cost, p.cost),
            cpu_seconds=_sum(self.cpu_seconds, p.cpu_seconds),
            gpu_seconds=_sum(self.gpu_seconds, p.gpu_seconds),
            peak_memory_bytes=_max(self.peak_memory_bytes, p.peak_memory_bytes),
        )


def _sum[T: (int, float)](a: T | None, b: T | None) -> T | None:
    return a if b is None else b if a is None else a + b


def _max(a: int | None, b: int | None) -> int | None:
    return a if b is None else b if a is None else max(a, b)


class RunMetrics(_View):
    """UI §12.1 metrics of one run."""

    agents_active: int = 0
    agents_completed: int = 0
    proof_attempts: int = 0
    search_branches: int = 0
    verified_lemmas: int = 0
    verified_proofs: int = 0
    open_obligations: int = 0
    tokens_used: int = 0
    calls_without_token_count: int = 0
    attempts_without_token_count: int = 0
    cost: float | None = None
    peak_memory_bytes: int | None = None
    cpu_seconds: float | None = None
    gpu_seconds: float | None = None
    usage_by_agent: dict[str, Usage] = {}
    time_to_first_valid_lemma_seconds: float | None = None
    time_to_proof_seconds: float | None = None
    checks: int = 0
    failed_checks: int = 0
    failures_by_class: dict[FailureClass, int] = {}
    retries: int = 0
    verified_progress: float = 0.0
    """Confirmed share of the proof, 0 to 1; not a probability (F-09.07)."""
    estimated_solvability: Estimate | None = None

    @property
    def solver_error_rate(self) -> float | None:
        """Failed checks per check; ``None`` before the first check."""
        return self.failed_checks / self.checks if self.checks else None

    def failure_rate(self, failure_class: FailureClass) -> float | None:
        """Checks failed with ``failure_class`` per check; ``None`` before the first check."""
        return self.failures_by_class.get(failure_class, 0) / self.checks if self.checks else None


class _RunCounters:
    def __init__(self, started_at: datetime) -> None:
        self.started_at = started_at
        self.attempts: set[UUID] = set()
        self.branches: set[UUID] = set()
        self.lemmas: set[UUID] = set()
        self.proofs: set[UUID] = set()
        self.failures: Counter[FailureClass] = Counter()
        self.checks = 0
        self.step_results: set[UUID] = set()
        self.usage = Usage()
        self.by_agent: dict[str, Usage] = {}
        self.unmeasured = 0
        self.peak_memory: int | None = None
        self.retries = 0
        self.first_lemma: float | None = None
        self.first_proof: float | None = None
        self.progress = VerifiedProgress()
        self.estimate: Estimate | None = None


class RunMetricsProjection:
    """``RunMetrics`` per run."""

    def __init__(self) -> None:
        self._agents = AgentStateProjection()
        self._graphs = ProofGraphProjection()
        self._runs: dict[UUID, _RunCounters] = {}

    def apply(self, event: EventEnvelope) -> None:
        self._agents.apply(event)
        self._graphs.apply(event)
        payload = validate_payload(event)
        c = self._runs.setdefault(event.run_id, _RunCounters(event.timestamp))
        c.progress.apply(event)
        elapsed = (event.timestamp - c.started_at).total_seconds()
        if isinstance(payload, ProofAttemptStarted):
            c.attempts.add(payload.attempt_id)
        elif isinstance(payload, ProofBranchCreated):
            c.branches.add(payload.branch_id)
        elif isinstance(payload, LemmaVerified):
            c.lemmas.add(payload.lemma_id)
            c.first_lemma = elapsed if c.first_lemma is None else c.first_lemma
        elif isinstance(payload, ProofStepVerified):
            c.checks += 1
            c.step_results.add(payload.verification_result_id)
        elif isinstance(payload, ProofCompleted):
            c.checks += payload.verification_result_id not in c.step_results
            c.proofs.add(payload.attempt_id)
            c.first_proof = elapsed if c.first_proof is None else c.first_proof
        elif isinstance(payload, ProofStepRejected | ProofVerificationFailed):
            c.checks += 1
            code = payload.failure_code
            c.failures[FailureClass.UNCLASSIFIED if code is None else FailureClass(code.value)] += 1
        elif isinstance(payload, UsageRecorded):
            c.usage = c.usage.add(payload)
            c.by_agent[payload.agent_id] = c.by_agent.get(payload.agent_id, Usage()).add(payload)
        elif isinstance(payload, ProofAttemptFinished):
            self._finish(c, payload)

    @staticmethod
    def _finish(c: _RunCounters, p: ProofAttemptFinished) -> None:
        if p.input_tokens is None or p.output_tokens is None:
            c.unmeasured += 1
        c.peak_memory = _max(c.peak_memory, p.peak_memory_bytes)
        c.retries += p.retries
        if p.estimated_solvability is not None:
            c.estimate = Estimate(value=p.estimated_solvability, source_attempt_id=p.attempt_id)

    def get(self, run_id: UUID) -> RunMetrics | None:
        c = self._runs.get(run_id)
        if c is None:
            return None
        agents = self._agents.state().get(run_id, {}).values()
        graph = self._graphs.state().get(run_id)
        nodes = graph.nodes.values() if graph else ()
        active = sum(a.status in _ACTIVE for a in agents)
        return RunMetrics(
            agents_active=active,
            agents_completed=len(agents) - active,
            proof_attempts=len(c.attempts),
            search_branches=len(c.branches),
            verified_lemmas=len(c.lemmas),
            verified_proofs=len(c.proofs),
            open_obligations=sum(is_open_goal(n.status) for n in nodes),
            tokens_used=c.usage.tokens,
            calls_without_token_count=c.usage.calls_without_token_count,
            attempts_without_token_count=c.unmeasured,
            cost=c.usage.cost,
            peak_memory_bytes=_max(c.peak_memory, c.usage.peak_memory_bytes),
            cpu_seconds=c.usage.cpu_seconds,
            gpu_seconds=c.usage.gpu_seconds,
            usage_by_agent=dict(sorted(c.by_agent.items())),
            time_to_first_valid_lemma_seconds=c.first_lemma,
            time_to_proof_seconds=c.first_proof,
            checks=c.checks,
            failed_checks=sum(c.failures.values()),
            failures_by_class=dict(sorted(c.failures.items(), key=lambda kv: kv[0].value)),
            retries=c.retries,
            verified_progress=c.progress.value(),
            estimated_solvability=c.estimate,
        )

    def state(self) -> dict[UUID, RunMetrics]:
        return {run: m for run in self._runs if (m := self.get(run)) is not None}


def rebuild_run_metrics(events: Iterable[EventEnvelope]) -> RunMetricsProjection:
    """Project ``events`` in order into a fresh projection."""
    projection = RunMetricsProjection()
    for event in effective_events(events):
        projection.apply(event)
    return projection


__all__ = [
    "Estimate",
    "RunMetrics",
    "RunMetricsProjection",
    "Usage",
    "is_open_goal",
    "rebuild_run_metrics",
]
