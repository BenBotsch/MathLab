"""Model registry and adoption gate (ARCH §10.4, §19 Phase 4, §17.1; ADR-0011; F-12.13).

A model is adopted only if it is measurably better on untouched test sets and violates no
regression rule (ARCH §10.4). Following ADR-0011 the registry lives in PostgreSQL; MLflow and DVC
only hold copies to look at (``mathlab.tracking``).

Every registered model (``RegisteredModel``) is traceable to

* its training data: name, version and content hash of the ``DatasetSplit`` (F-11.08),
* its code: the full Git commit hash,
* its evaluation: the ``EvaluationRun`` ID, the hash of the split it was measured on and the
  benchmark report (F-11.03).

``adoption_gate`` decides whether a candidate may replace the active model of a registry:

1. The evaluation was measured on the candidate's own split, so the test set is the one held out
   from its training data.
2. The test set is untouched: ``find_leaks`` (F-11.08) reported no near variant in training.
3. ``regressions`` (F-11.03) against the accepted baseline is empty. With ``Baseline.exceed`` the
   candidate must do better than the baseline, for example than a fixed rule (ADR-0019).
4. If a model is active, the candidate was measured with the same test split and budget and is
   measurably better (F-12.15): its success rate exceeds the active one by more than
   ``min_improvement``, and so does the whole confidence interval of the difference over repeated
   seeds (``compare``, F-11.12). Fewer than two seeds on either side are a rejection.
5. If a model is active, nothing is forgotten (F-12.11): the candidate was measured on every task
   the active model was adopted with and solves each of them the active model solved. A better
   average does not make up for a lost task, and missing outcomes per task are a rejection.
6. If a model is active, the lead is no accident of the test tasks (F-12.17): of the tasks only one
   of the two models solves, the candidate must win more than chance explains (``compare_tasks``,
   exact McNemar test at the 5% level). Without a loss that takes six tasks. A task the active model
   solved at its adoption counts as solved, so a poor second measurement feigns no lead.

A new dataset version changes the split, so the active model has to be measured again on the
candidate's test split. ``adopt`` takes that as ``active_evaluation``, rejects it if it is not of
the model active by then, and stores it with the decision. What the active model solved when it was
adopted still counts, so the budget must be that of its adoption too: a larger one would hide a
loss. A registry therefore keeps its budget; another budget needs another registry.

What a seed varies is up to the caller: the sampling of one model or the training that made it. The
interval covers only that spread and collapses to a point if every seed gives the same rate. Rule 6
covers the choice of the test tasks instead. It asks whether there is a lead at all, not whether the
lead exceeds ``min_improvement``, and it looks at the candidate itself, not at the other seeds. The
decision stores both comparisons.

A model switch is technically impossible without a passed gate. ``PostgresModelRegistry.adopt``
runs the gate itself and has no bypass; the database enforces it as well. Every decision, passed
or not, is a row in ``model_gate_decisions``. An adoption in ``model_adoptions`` references a
decision through the key ``(decision_id, passed)`` and must have ``passed`` true, so a rejected
decision can never back an adoption. The active model of a registry is the model of its latest
adoption. All three tables are append-only: triggers reject ``UPDATE``, ``DELETE`` and
``TRUNCATE``, so the history of adoptions is never rewritten.
"""

from collections.abc import Sequence
from datetime import datetime
from typing import Self
from uuid import UUID, uuid4

from psycopg.types.json import Jsonb
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from mathlab.benchmarks.benchmark_metrics import BenchmarkReport
from mathlab.benchmarks.comparison import (
    ComparisonReport,
    SeededReport,
    TaskComparison,
    compare,
    compare_tasks,
)
from mathlab.benchmarks.golden_suite import Baseline, regressions
from mathlab.core.primitives import JsonObject
from mathlab.problems.leakage import DatasetSplit, Leak
from mathlab.storage.connection import connect
from mathlab.storage.migrations import migrate

_EPS = 1e-9


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class ModelEvaluation(_Frozen):
    """The evaluation a model is judged by: an ``EvaluationRun`` on a test split."""

    evaluation_run_id: UUID
    test_split_hash: str = Field(min_length=1)
    report: BenchmarkReport
    outcomes: dict[str, bool] | None = None
    """Solved or not per task of the test split; without it no active model can be replaced."""
    repeats: tuple[SeededReport, ...] = ()
    """The same measurement per seed, ``report`` included; the gate needs at least two."""

    @model_validator(mode="after")
    def _outcomes_match_report(self) -> Self:
        if self.outcomes is not None and (len(self.outcomes), sum(self.outcomes.values())) != (
            self.report.problems,
            self.report.solved_problems,
        ):
            raise ValueError("outcomes do not add up to the report")
        return self

    @model_validator(mode="after")
    def _repeats_match_report(self) -> Self:
        if not self.repeats:
            return self
        if len({r.seed for r in self.repeats}) != len(self.repeats):
            raise ValueError("a seed is repeated")
        if self.report not in [r.report for r in self.repeats]:
            raise ValueError("the report is not among its repeats")
        if {(r.report.budget, r.report.problems) for r in self.repeats} != {
            (self.report.budget, self.report.problems)
        }:
            raise ValueError("the repeats differ in budget or number of problems")
        return self


class ActiveEvaluation(ModelEvaluation):
    """The active model measured again."""

    model_id: UUID


class RegisteredModel(_Frozen):
    """An immutable registry entry, traceable to training data, code commit and evaluation."""

    model_id: UUID
    registry: str = Field(min_length=1)
    """The role the model fills, e.g. ``tactic-generator``; one active model per registry."""
    provider: str = Field(min_length=1)
    name: str = Field(min_length=1)
    model_version: str = Field(min_length=1)
    parameters: JsonObject = Field(default_factory=dict)
    code_commit: str = Field(pattern=r"^[0-9a-f]{40}$")
    split_name: str = Field(min_length=1)
    split_version: int = Field(ge=1)
    split_hash: str = Field(min_length=1)
    evaluation: ModelEvaluation
    registered_at: AwareDatetime

    @classmethod
    def create(
        cls,
        *,
        registry: str,
        provider: str,
        name: str,
        model_version: str,
        code_commit: str,
        split: DatasetSplit,
        evaluation: ModelEvaluation,
        registered_at: datetime,
        parameters: JsonObject | None = None,
    ) -> "RegisteredModel":
        """A new entry whose training data is ``split``.

        Raises:
            ValueError: The outcomes claim to be measured on ``split`` but name other tasks.
        """
        if (
            evaluation.outcomes is not None
            and evaluation.test_split_hash == split.split_hash
            and set(evaluation.outcomes) != set(split.test)
        ):
            raise ValueError("outcomes must name exactly the test tasks of the split")
        return cls(
            model_id=uuid4(),
            registry=registry,
            provider=provider,
            name=name,
            model_version=model_version,
            parameters=parameters or {},
            code_commit=code_commit,
            split_name=split.name,
            split_version=split.version,
            split_hash=split.split_hash,
            evaluation=evaluation,
            registered_at=registered_at,
        )


class GateDecision(_Frozen):
    """The outcome of ``adoption_gate``; ``passed`` exactly when ``reasons`` is empty."""

    decision_id: UUID
    registry: str
    candidate_id: UUID
    active_id: UUID | None
    reasons: tuple[str, ...]
    leaks: int = Field(ge=0)
    decided_at: AwareDatetime
    active_evaluation: ActiveEvaluation | None = None
    """The active model measured again, if the decision used that instead of its entry."""
    comparison: ComparisonReport | None = None
    """Candidate against active model with seed counts and intervals; ``None`` without an active
    model or if the two measurements are not comparable."""
    task_comparison: TaskComparison | None = None
    """Candidate against active model task by task; ``None`` as above or without outcomes."""

    @property
    def passed(self) -> bool:
        return not self.reasons


def adoption_gate(
    candidate: RegisteredModel,
    active: RegisteredModel | None,
    baseline: Baseline,
    leaks: Sequence[Leak],
    decided_at: datetime,
    *,
    min_improvement: float = 0.0,
    active_evaluation: ActiveEvaluation | None = None,
) -> GateDecision:
    """Decides whether ``candidate`` may replace ``active``; see the module docstring.

    Args:
        candidate: The model to adopt.
        active: The currently active model of the registry, ``None`` for the first adoption.
        baseline: The accepted metrics no model may fall behind.
        leaks: ``find_leaks`` for the candidate's split; any leak means a touched test set.
        decided_at: Time of the decision.
        min_improvement: Required success-rate gain over ``active``.
        active_evaluation: ``active`` measured again, needed if the test split has changed.
    """
    if min_improvement < 0:
        raise ValueError(f"min_improvement must be >= 0, got {min_improvement}")
    if active is not None and active.registry != candidate.registry:
        raise ValueError(f"registries differ: {active.registry!r} != {candidate.registry!r}")
    if active is None and active_evaluation is not None:
        raise ValueError("active_evaluation without an active model")
    reasons: list[str] = []
    comparison: ComparisonReport | None = None
    task_comparison: TaskComparison | None = None
    report = candidate.evaluation.report
    if candidate.evaluation.test_split_hash != candidate.split_hash:
        reasons.append("evaluation was not measured on the test set of the training split")
    if leaks:
        reasons.append(f"test set is not untouched: {len(leaks)} near variants in training")
    reasons.extend(regressions(report, baseline))
    if active is not None:
        previous = active_evaluation or active.evaluation
        if active_evaluation is not None and active_evaluation.model_id != active.model_id:
            reasons.append("the second measurement is not of the active model")
        if previous.test_split_hash != candidate.evaluation.test_split_hash:
            reasons.append("candidate and active model were measured on different test splits")
        elif {previous.report.budget, active.evaluation.report.budget} != {report.budget}:
            reasons.append("candidate and active model were measured with different budgets")
        else:
            if report.success_rate <= previous.report.success_rate + min_improvement + _EPS:
                reasons.append(
                    f"success rate {report.success_rate:.3f} not better than active model "
                    f"{previous.report.success_rate:.3f} (+{min_improvement:.3f})"
                )
            if min(len(candidate.evaluation.repeats), len(previous.repeats)) < 2:
                reasons.append("not measurably better: an evaluation has fewer than two seeds")
            else:
                comparison = compare(candidate.evaluation.repeats, previous.repeats)
                if comparison.difference_ci_low <= min_improvement + _EPS:
                    reasons.append(
                        f"not measurably better: the {comparison.confidence:.0%} interval "
                        f"[{comparison.difference_ci_low:.3f}, {comparison.difference_ci_high:.3f}]"
                        f" of the difference does not lie above {min_improvement:.3f}"
                    )
            ours, theirs = candidate.evaluation.outcomes, previous.outcomes
            if ours is not None and theirs is not None:  # else ``_forgetting`` rejects
                if set(ours) != set(theirs):
                    reasons.append("candidate and active model were measured on different tasks")
                else:
                    # what the active model solved at its adoption counts as in ``_forgetting``
                    adopted = active.evaluation.outcomes or {}
                    task_comparison = compare_tasks(
                        ours, {t: ok or adopted.get(t, False) for t, ok in theirs.items()}
                    )
                    if not task_comparison.a_is_better:
                        reasons.append(
                            f"the lead may be chance: {task_comparison.only_a} tasks solved only by"
                            f" the candidate, {task_comparison.only_b} only by the active model"
                            f" (exact McNemar test, p = {task_comparison.p_value:.3f})"
                        )
        reasons.extend(_forgetting(candidate.evaluation, active.evaluation, previous))
    return GateDecision(
        decision_id=uuid4(),
        registry=candidate.registry,
        candidate_id=candidate.model_id,
        active_id=None if active is None else active.model_id,
        reasons=tuple(reasons),
        leaks=len(leaks),
        decided_at=decided_at,
        active_evaluation=active_evaluation,
        comparison=comparison,
        task_comparison=task_comparison,
    )


def _forgetting(
    candidate: ModelEvaluation, adopted: ModelEvaluation, current: ModelEvaluation
) -> list[str]:
    """Why ``candidate`` may have forgotten a task the active model was ``adopted`` with.

    A task counts as solved before if the active model solved it at its adoption or in its
    ``current`` evaluation, so a poor second measurement hides nothing.
    """
    if candidate.outcomes is None or adopted.outcomes is None or current.outcomes is None:
        return ["forgetting cannot be ruled out: an evaluation has no outcomes per task"]
    found: list[str] = []
    missing = sorted(set(adopted.outcomes) - set(candidate.outcomes))
    if missing:
        found.append(f"{len(missing)} old tasks were not measured: {', '.join(missing)}")
    lost = sorted(
        task
        for task, solved in adopted.outcomes.items()
        if (solved or current.outcomes.get(task, False)) and candidate.outcomes.get(task) is False
    )
    if lost:
        found.append(f"{len(lost)} old tasks are no longer solved: {', '.join(lost)}")
    return found


class ModelRegistryConflictError(Exception):
    """A model ID is already registered with different content."""


class UnknownModelError(LookupError):
    """The model is not registered."""


class PostgresModelRegistry:
    """Registered models, gate decisions and adoptions in PostgreSQL."""

    def __init__(self, conninfo: str) -> None:
        self._conninfo = conninfo

    def migrate(self) -> None:
        """Bring the whole database to the latest schema version; safe to run repeatedly."""
        migrate(self._conninfo)

    def register(self, model: RegisteredModel) -> RegisteredModel:
        """Store ``model``; registering identical content again is a no-op.

        Raises:
            ModelRegistryConflictError: If ``model_id`` is stored with different content.
        """
        with connect(self._conninfo) as conn:
            conn.execute(
                "INSERT INTO model_registry_models (model_id, registry, entry, code_commit,"
                " split_hash, evaluation_run_id, registered_at)"
                " VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT (model_id) DO NOTHING",
                (
                    model.model_id,
                    model.registry,
                    Jsonb(model.model_dump(mode="json")),
                    model.code_commit,
                    model.split_hash,
                    model.evaluation.evaluation_run_id,
                    model.registered_at,
                ),
            )
        stored = self.get(model.model_id)
        if stored != model:
            raise ModelRegistryConflictError(f"model {model.model_id} has different content")
        return stored

    def get(self, model_id: UUID) -> RegisteredModel:
        """The registered model.

        Raises:
            UnknownModelError: If ``model_id`` is not registered.
        """
        with connect(self._conninfo) as conn:
            row = conn.execute(
                "SELECT entry FROM model_registry_models WHERE model_id = %s", (model_id,)
            ).fetchone()
        if row is None:
            raise UnknownModelError(f"model {model_id} is not registered")
        return RegisteredModel.model_validate(row[0])

    def models(self) -> list[RegisteredModel]:
        """Every registered model of all registries, oldest first."""
        with connect(self._conninfo) as conn:
            rows = conn.execute(
                "SELECT entry FROM model_registry_models ORDER BY registered_at, model_id"
            ).fetchall()
        return [RegisteredModel.model_validate(row[0]) for row in rows]

    def active_ids(self) -> set[UUID]:
        """The active model of every registry that has one."""
        with connect(self._conninfo) as conn:
            rows = conn.execute(
                "SELECT DISTINCT ON (registry) model_id FROM model_adoptions"
                " ORDER BY registry, adoption_seq DESC"
            ).fetchall()
        return {row[0] for row in rows}

    def active(self, registry: str) -> RegisteredModel | None:
        """The model of the latest adoption in ``registry``; ``None`` before the first one."""
        with connect(self._conninfo) as conn:
            row = conn.execute(
                "SELECT model_id FROM model_adoptions WHERE registry = %s"
                " ORDER BY adoption_seq DESC LIMIT 1",
                (registry,),
            ).fetchone()
        return None if row is None else self.get(row[0])

    def adopt(
        self,
        model_id: UUID,
        baseline: Baseline,
        leaks: Sequence[Leak],
        decided_at: datetime,
        *,
        min_improvement: float = 0.0,
        active_evaluation: ActiveEvaluation | None = None,
    ) -> GateDecision:
        """Runs ``adoption_gate`` against the active model and adopts on success.

        The decision is stored in either case. The active model and the new adoption are read
        and written in one transaction, which locks the registry against concurrent adoptions.

        Raises:
            UnknownModelError: If ``model_id`` is not registered.
            ValueError: If ``active_evaluation`` is given without an active model.
        """
        candidate = self.get(model_id)
        with connect(self._conninfo) as conn:
            conn.execute("SELECT pg_advisory_xact_lock(hashtext(%s))", (candidate.registry,))
            row = conn.execute(
                "SELECT model_id FROM model_adoptions WHERE registry = %s"
                " ORDER BY adoption_seq DESC LIMIT 1",
                (candidate.registry,),
            ).fetchone()
            active = None if row is None else self.get(row[0])
            decision = adoption_gate(
                candidate,
                active,
                baseline,
                leaks,
                decided_at,
                min_improvement=min_improvement,
                active_evaluation=active_evaluation,
            )
            conn.execute(
                "INSERT INTO model_gate_decisions (decision_id, registry, candidate_id,"
                " active_id, passed, reasons, leaks, decided_at, active_evaluation, comparison,"
                " task_comparison) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (
                    decision.decision_id,
                    decision.registry,
                    decision.candidate_id,
                    decision.active_id,
                    decision.passed,
                    list(decision.reasons),
                    decision.leaks,
                    decision.decided_at,
                    None
                    if active_evaluation is None
                    else Jsonb(active_evaluation.model_dump(mode="json")),
                    None
                    if decision.comparison is None
                    else Jsonb(decision.comparison.model_dump(mode="json")),
                    None
                    if decision.task_comparison is None
                    else Jsonb(decision.task_comparison.model_dump(mode="json")),
                ),
            )
            if decision.passed:
                conn.execute(
                    "INSERT INTO model_adoptions (decision_id, passed, registry, model_id,"
                    " adopted_at) VALUES (%s, true, %s, %s, %s)",
                    (decision.decision_id, decision.registry, model_id, decided_at),
                )
        return decision

    def decisions(self, registry: str) -> list[GateDecision]:
        """All gate decisions of ``registry``, oldest first."""
        with connect(self._conninfo) as conn:
            rows = conn.execute(
                "SELECT decision_id, registry, candidate_id, active_id, reasons, leaks,"
                " decided_at, active_evaluation, comparison, task_comparison"
                " FROM model_gate_decisions WHERE registry = %s ORDER BY decided_at, decision_id",
                (registry,),
            ).fetchall()
        return [
            GateDecision(
                decision_id=r[0],
                registry=r[1],
                candidate_id=r[2],
                active_id=r[3],
                reasons=tuple(r[4]),
                leaks=r[5],
                decided_at=r[6],
                active_evaluation=r[7],
                comparison=r[8],
                task_comparison=r[9],
            )
            for r in rows
        ]
