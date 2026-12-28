"""Research Overview: one row per problem, aggregated from its runs (UI §2.1, §13.1; F-15.11).

``build_overview`` folds the event logs of all runs and the problem register into the overview
of UI §13.1: per problem status, date, agent activity, last insight, cost, benchmark and
recommended action, plus the active runs, warnings and success metrics of UI §2.1.

The rows are problems (user decision of 2026-12-03). A project is no entity of its own but an
optional name on a run (ADR-0014), so a row lists the distinct names of its runs. Every value comes
from events:

* ``status`` is ``PROVED`` only after a ``proof.completed`` of the verification backend. Otherwise
  it is ``IN_PROGRESS`` while a run is running or paused, ``OPEN`` after runs that ended without
  proof, and ``NOT_STARTED`` for an imported problem without run. It is a problem status of the
  overview, not a verification status.
* ``last_activity`` is the timestamp of the latest event of the problem's runs, or of its import.
* The last insight is the latest ``proof.completed``, ``lemma.verified`` or
  ``counterexample.checked`` with ``VERIFIED``, i.e. only results the checker confirmed.
* The cost sums the ``usage.recorded`` calls of all runs (F-23.05). Tokens and cost stay ``None`` as
  long as no call reported them, as in ``RunMetrics``; not measured is not free (ADR-0003).
* ``projects`` are the names of the runs' ``run.created``, compared exactly and sorted; it is empty
  if no run carries one.
* A run that post-processes another one (F-22.11) tries no proof. It appears among the active runs
  and warnings but counts neither in a row nor in the success metrics.
* ``benchmark`` names the golden list and task when a run's title is a task id of that list.
* ``recommendation`` is a fixed rule on these facts, never a model output, and says so with
  ``kind = "RULE"``. The rules are listed in ``_recommend``.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import Enum
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import (
    CounterexampleChecked,
    LemmaDiscovered,
    LemmaVerified,
    ProblemCreated,
    ProofCompleted,
    RunCompleted,
    RunCreated,
    validate_payload,
)
from mathlab.core.revocation import effective_events
from mathlab.core.run import RunStatus, StopReason
from mathlab.run_metrics import RunMetrics, rebuild_run_metrics

_LIVE = frozenset({RunStatus.RUNNING, RunStatus.PAUSED})
_BUDGET_STOPS = frozenset(
    {
        StopReason.MODEL_CALL_BUDGET,
        StopReason.TOKEN_BUDGET,
        StopReason.RUNTIME_BUDGET,
        StopReason.COST_BUDGET,
        StopReason.CPU_BUDGET,
        StopReason.GPU_BUDGET,
    }
)


class _Body(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class ProblemStatus(Enum):
    PROVED = "PROVED"
    IN_PROGRESS = "IN_PROGRESS"
    OPEN = "OPEN"
    NOT_STARTED = "NOT_STARTED"


class Insight(_Body):
    """A result the checker confirmed."""

    kind: Literal["PROOF", "LEMMA", "COUNTEREXAMPLE"]
    label: str
    run_id: UUID
    at: datetime


class OverviewCost(_Body):
    model_calls: int = 0
    tokens: int | None = None
    """``None`` until a call reports tokens."""
    cost: float | None = None
    """``None`` until a call reports cost."""


class BenchmarkRef(_Body):
    list: str
    task_id: str


class Recommendation(_Body):
    kind: Literal["RULE"] = "RULE"
    code: str
    reason: str


class ProblemRow(_Body):
    problem_id: UUID
    title: str
    projects: tuple[str, ...]
    """Project names of the problem's runs (ADR-0014); empty if none is recorded."""
    status: ProblemStatus
    last_activity: datetime | None
    runs: int
    active_runs: int
    agents_active: int
    last_insight: Insight | None
    cost: OverviewCost
    latest_run_id: UUID | None
    """Run with the newest event; ``None`` without a run."""
    benchmark: BenchmarkRef | None
    recommendation: Recommendation


class ActiveRun(_Body):
    run_id: UUID
    problem_id: UUID
    title: str
    status: RunStatus
    agents_active: int
    last_activity: datetime


class OverviewWarning(_Body):
    code: Literal["RUN_FAILED", "RUN_PAUSED", "BUDGET_EXHAUSTED"]
    run_id: UUID
    problem_id: UUID
    message: str


class SuccessMetrics(_Body):
    problems: int
    problems_proved: int
    runs: int
    runs_with_proof: int
    verified_lemmas: int
    checked_counterexamples: int


class Overview(_Body):
    problems: tuple[ProblemRow, ...]
    active_runs: tuple[ActiveRun, ...]
    warnings: tuple[OverviewWarning, ...]
    success: SuccessMetrics


@dataclass(frozen=True)
class RunInput:
    """One run: its events and its status as the read model replays it."""

    run_id: UUID
    status: RunStatus
    events: list[EventEnvelope]


@dataclass
class _Run:
    run_id: UUID
    problem_id: UUID
    title: str
    project: str | None
    status: RunStatus
    last_activity: datetime
    metrics: RunMetrics
    insight: Insight | None
    stop_reason: StopReason | None
    counterexamples: int
    tries_proof: bool
    """False for a run that post-processes another one (F-22.11) or takes a problem in (F-22.10)."""


def build_overview(
    runs: Iterable[RunInput],
    problem_register: Iterable[EventEnvelope] = (),
    golden: Mapping[str, str] | None = None,
) -> Overview:
    """The overview of ``runs`` and the imported problems of ``problem_register``.

    Args:
        runs: Every run with its full event log.
        problem_register: Events of the problem register (``PROBLEM_STREAM_ID``).
        golden: Task id to the name of its golden list.
    """
    golden = {} if golden is None else golden
    folded = [r for r in (_fold(run) for run in runs) if r is not None]
    titles: dict[UUID, tuple[str, datetime]] = {}
    for event in problem_register:
        payload = validate_payload(event)
        if isinstance(payload, ProblemCreated):
            titles.setdefault(payload.problem_id, (payload.title, event.timestamp))
    by_problem: dict[UUID, list[_Run]] = {}
    research = [r for r in folded if r.tries_proof]
    for run in research:
        by_problem.setdefault(run.problem_id, []).append(run)
    for problem_id in titles:
        by_problem.setdefault(problem_id, [])

    rows = []
    for problem_id, problem_runs in by_problem.items():
        title, imported_at = titles.get(problem_id, (None, None))
        rows.append(_row(problem_id, problem_runs, title, imported_at, golden))
    rows.sort(key=lambda r: (r.last_activity is None, -(r.last_activity or _EPOCH).timestamp()))

    active = tuple(
        ActiveRun(
            run_id=r.run_id,
            problem_id=r.problem_id,
            title=r.title,
            status=r.status,
            agents_active=r.metrics.agents_active,
            last_activity=r.last_activity,
        )
        for r in sorted(folded, key=lambda r: r.last_activity, reverse=True)
        if r.status in _LIVE
    )
    return Overview(
        problems=tuple(rows),
        active_runs=active,
        warnings=tuple(w for r in folded for w in _warnings(r)),
        success=SuccessMetrics(
            problems=len(rows),
            problems_proved=sum(r.status is ProblemStatus.PROVED for r in rows),
            runs=len(research),
            runs_with_proof=sum(r.metrics.verified_proofs > 0 for r in research),
            verified_lemmas=sum(r.metrics.verified_lemmas for r in research),
            checked_counterexamples=sum(r.counterexamples for r in research),
        ),
    )


_EPOCH = datetime.fromtimestamp(0, UTC)


def _fold(run: RunInput) -> _Run | None:
    if not run.events:
        return None
    created: RunCreated | None = None
    problem: ProblemCreated | None = None
    names: dict[UUID, str] = {}
    insight: Insight | None = None
    stop_reason: StopReason | None = None
    counterexamples = 0
    for event in effective_events(run.events):
        payload = validate_payload(event)
        if isinstance(payload, RunCreated):
            created = created or payload
        elif isinstance(payload, ProblemCreated):
            problem = problem or payload
        elif isinstance(payload, LemmaDiscovered):
            names.setdefault(payload.lemma_id, payload.name)
        elif isinstance(payload, ProofCompleted):
            insight = Insight(kind="PROOF", label="Beweis", run_id=run.run_id, at=event.timestamp)
        elif isinstance(payload, LemmaVerified):
            label = names.get(payload.lemma_id, str(payload.lemma_id))
            insight = Insight(kind="LEMMA", label=label, run_id=run.run_id, at=event.timestamp)
        elif isinstance(payload, CounterexampleChecked) and (
            payload.verification_status == "VERIFIED"
        ):
            counterexamples += 1
            insight = Insight(
                kind="COUNTEREXAMPLE",
                label="Gegenbeispiel",
                run_id=run.run_id,
                at=event.timestamp,
            )
        elif isinstance(payload, RunCompleted):
            stop_reason = payload.stop_reason
    first = run.events[0]
    problem_id = (
        created.problem_id
        if created is not None
        else problem.problem_id
        if problem is not None
        else first.problem_id
    )
    if problem_id is None:
        return None
    title = created.title if created is not None else problem.title if problem else str(problem_id)
    return _Run(
        run_id=run.run_id,
        problem_id=problem_id,
        title=title,
        project=created.project if created is not None else None,
        status=run.status,
        last_activity=run.events[-1].timestamp,
        metrics=rebuild_run_metrics(run.events).get(run.run_id) or RunMetrics(),
        insight=insight,
        stop_reason=stop_reason,
        counterexamples=counterexamples,
        tries_proof=created is None
        or (created.post_processes is None and created.statement_id is not None),
    )


def _row(
    problem_id: UUID,
    runs: list[_Run],
    title: str | None,
    imported_at: datetime | None,
    golden: Mapping[str, str],
) -> ProblemRow:
    latest = max(runs, key=lambda r: r.last_activity, default=None)
    if any(r.metrics.verified_proofs > 0 for r in runs):
        status = ProblemStatus.PROVED
    elif any(r.status in _LIVE for r in runs):
        status = ProblemStatus.IN_PROGRESS
    elif runs:
        status = ProblemStatus.OPEN
    else:
        status = ProblemStatus.NOT_STARTED
    insights = [r.insight for r in runs if r.insight is not None]
    name = title or (latest.title if latest is not None else str(problem_id))
    task_ids = [r.title for r in runs if r.title in golden]
    return ProblemRow(
        problem_id=problem_id,
        title=name,
        projects=tuple(sorted({r.project for r in runs if r.project is not None})),
        status=status,
        last_activity=latest.last_activity if latest is not None else imported_at,
        runs=len(runs),
        active_runs=sum(r.status in _LIVE for r in runs),
        agents_active=sum(r.metrics.agents_active for r in runs),
        last_insight=max(insights, key=lambda i: i.at, default=None),
        cost=_cost(runs),
        latest_run_id=latest.run_id if latest is not None else None,
        benchmark=BenchmarkRef(list=golden[task_ids[0]], task_id=task_ids[0]) if task_ids else None,
        recommendation=_recommend(status, latest),
    )


def _cost(runs: list[_Run]) -> OverviewCost:
    calls, tokens, cost = 0, None, None
    for run in runs:
        for usage in run.metrics.usage_by_agent.values():
            calls += usage.model_calls
            if usage.model_calls > usage.calls_without_token_count:
                tokens = (tokens or 0) + usage.tokens
            if usage.cost is not None:
                cost = (cost or 0.0) + usage.cost
    return OverviewCost(model_calls=calls, tokens=tokens, cost=cost)


def _recommend(status: ProblemStatus, latest: _Run | None) -> Recommendation:
    """Fixed rules, checked in this order; the first that applies wins."""
    if status is ProblemStatus.PROVED:
        return Recommendation(code="REVIEW_PROOF", reason="Ein Beweis ist formal geprüft.")
    if status is ProblemStatus.NOT_STARTED or latest is None:
        return Recommendation(code="START_RUN", reason="Für das Problem gibt es noch keinen Run.")
    if latest.status is RunStatus.PAUSED:
        return Recommendation(code="RESUME_OR_STOP", reason="Der letzte Run ist pausiert.")
    if latest.status is RunStatus.RUNNING:
        return Recommendation(code="OBSERVE", reason="Ein Run läuft.")
    if latest.status is RunStatus.FAILED:
        return Recommendation(code="INSPECT_FAILURE", reason="Der letzte Run ist fehlgeschlagen.")
    if latest.stop_reason in _BUDGET_STOPS:
        return Recommendation(
            code="RAISE_BUDGET", reason="Der letzte Run endete am Budget ohne Beweis."
        )
    return Recommendation(code="CHANGE_STRATEGY", reason="Der letzte Run endete ohne Beweis.")


def _warnings(run: _Run) -> list[OverviewWarning]:
    warnings = []
    if run.status is RunStatus.FAILED:
        warnings.append(
            OverviewWarning(
                code="RUN_FAILED",
                run_id=run.run_id,
                problem_id=run.problem_id,
                message=f"Run zu {run.title} ist fehlgeschlagen.",
            )
        )
    if run.status is RunStatus.PAUSED:
        warnings.append(
            OverviewWarning(
                code="RUN_PAUSED",
                run_id=run.run_id,
                problem_id=run.problem_id,
                message=f"Run zu {run.title} ist pausiert.",
            )
        )
    if run.stop_reason in _BUDGET_STOPS and run.metrics.verified_proofs == 0:
        warnings.append(
            OverviewWarning(
                code="BUDGET_EXHAUSTED",
                run_id=run.run_id,
                problem_id=run.problem_id,
                message=f"Run zu {run.title} hat sein Budget ohne Beweis verbraucht.",
            )
        )
    return warnings


__all__ = [
    "ActiveRun",
    "BenchmarkRef",
    "Insight",
    "Overview",
    "OverviewCost",
    "OverviewWarning",
    "ProblemRow",
    "ProblemStatus",
    "Recommendation",
    "RunInput",
    "SuccessMetrics",
    "build_overview",
]
