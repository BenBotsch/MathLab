"""Experience statistics per proof method, rebuilt from events (ARCH §5.2; F-06.05).

ARCH §5.2 gives every method an experience record: use cases, conditions of validity, success by
problem class, average search, common failures, helpful combinations and preferred model
configurations. ``MethodExperience`` derives all of them from the event log and nothing else, so
replaying the same events yields the same statistics. Each field can be asked for one problem
class or for all of them (``stats(method, problem_class)``).

Sources:

* An attempt's method is its strategy (``proof.attempt.started`` ``strategy_id``, replaced by
  ``strategy.selected`` for the attempt), as in ``ProofAttemptProjection`` (F-09.01).
* The problem class is the ``domain`` of the latest ``problem.classified`` event of the
  attempt's problem (F-03.06), ``unclassified`` without one. It is resolved at query time, so
  a later classification moves earlier attempts into the new class.
* Success means the attempt is ``VERIFIED``, which only ``proof.completed`` with a checker
  result can set. Agent claims never count.

Interpretations, since ARCH §5.2 names the fields without defining them:

* *Use cases* are the attempts and distinct problems the method was used on.
* *Conditions of validity* are the observed ones: the problem classes with at least one
  verified attempt. They are evidence of applicability, not a proof of it.
* *Average search* is the mean of ``model_calls`` and ``duration_ms`` over finished attempts.
* *Common failures* count the failure codes of rejected steps and failed proof checks
  (``UNCLASSIFIED`` for a rejection without a code), most frequent first.
* *Helpful combinations* count, for each verified attempt, the other methods in its parent chain.
* *Preferred model configurations* are ``name@version/prompt_version`` ranked by verified
  attempts, then by success rate.
"""

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass, field
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from mathlab.attempts import ProofAttemptProjection, ProofAttemptRecord
from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import ProofStepProposed, ProofStepRejected, validate_payload
from mathlab.core.revocation import effective_events
from mathlab.problems.problem_classifier import ProblemClassificationProjection

UNCLASSIFIED_PROBLEM = "unclassified"
UNCLASSIFIED_FAILURE = "UNCLASSIFIED"


class Count(BaseModel):
    """A key with its number of occurrences."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    key: str
    count: int


class ModelPreference(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    configuration: str
    attempts: int
    verified: int


class MethodStats(BaseModel):
    """The ARCH §5.2 experience fields of one method, for one problem class or all."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    method: str
    problem_class: str | None
    """``None`` means all classes."""
    attempts: int
    problems: int
    finished: int
    verified: int
    success_rate: float | None
    """Verified over finished attempts; ``None`` without a finished attempt."""
    success_by_class: dict[str, float | None]
    observed_valid_classes: tuple[str, ...]
    mean_model_calls: float | None
    mean_duration_ms: float | None
    common_failures: tuple[Count, ...]
    helpful_combinations: tuple[Count, ...]
    preferred_models: tuple[ModelPreference, ...]


@dataclass
class MethodExperience:
    """Projection over the log; feed every event with ``apply``, then query with ``stats``."""

    attempts: ProofAttemptProjection = field(default_factory=ProofAttemptProjection)
    classes: ProblemClassificationProjection = field(
        default_factory=ProblemClassificationProjection
    )
    _step_attempt: dict[UUID, UUID] = field(default_factory=dict)
    _step_failures: dict[UUID, list[str]] = field(default_factory=dict)

    def apply(self, event: EventEnvelope) -> None:
        self.attempts.apply(event)
        self.classes.apply(event)
        if event.type == "proof.step.proposed":
            proposed = validate_payload(event)
            assert isinstance(proposed, ProofStepProposed)
            self._step_attempt[proposed.step_id] = proposed.attempt_id
        elif event.type == "proof.step.rejected":
            rejected = validate_payload(event)
            assert isinstance(rejected, ProofStepRejected)
            attempt_id = self._step_attempt.get(rejected.step_id)
            if attempt_id is not None:
                code = rejected.failure_code
                self._step_failures.setdefault(attempt_id, []).append(
                    UNCLASSIFIED_FAILURE if code is None else code.value
                )

    def problem_class(self, problem_id: UUID) -> str:
        classified = self.classes.get(problem_id)
        return UNCLASSIFIED_PROBLEM if classified is None else classified.domain

    def methods(self) -> tuple[str, ...]:
        """Every method with at least one attempt, sorted."""
        return tuple(sorted({a.strategy.id for a in self._all() if a.strategy.id}))

    def problem_classes(self) -> tuple[str, ...]:
        """Every problem class with at least one attempt, sorted."""
        return tuple(sorted({self.problem_class(a.problem_id) for a in self._all()}))

    def stats(self, method: str, problem_class: str | None = None) -> MethodStats:
        """Experience of ``method``, restricted to ``problem_class`` unless it is ``None``."""
        own = [a for a in self._all() if a.strategy.id == method]
        by_class: dict[str, list[ProofAttemptRecord]] = {}
        for a in own:
            by_class.setdefault(self.problem_class(a.problem_id), []).append(a)
        chosen = own if problem_class is None else by_class.get(problem_class, [])
        finished = [a for a in chosen if a.finished]
        verified = [a for a in chosen if a.terminal_success]
        return MethodStats(
            method=method,
            problem_class=problem_class,
            attempts=len(chosen),
            problems=len({a.problem_id for a in chosen}),
            finished=len(finished),
            verified=len(verified),
            success_rate=_rate(chosen),
            success_by_class={
                cls: _rate(items)
                for cls, items in sorted(by_class.items())
                if problem_class is None or cls == problem_class
            },
            observed_valid_classes=tuple(
                sorted({self.problem_class(a.problem_id) for a in verified})
            ),
            mean_model_calls=_mean(a.resources.model_calls for a in finished),
            mean_duration_ms=_mean(a.resources.duration_ms for a in finished),
            common_failures=_counts(self._failures(a) for a in chosen),
            helpful_combinations=_counts(self._partners(a) for a in verified),
            preferred_models=self._models(chosen),
        )

    def success_rate(self, method: str, problem_class: str) -> float | None:
        """``SuccessRates`` of the method selection; ``None`` without a finished attempt."""
        return self.stats(method, problem_class).success_rate

    def _all(self) -> list[ProofAttemptRecord]:
        return list(self.attempts.state().values())

    def _failures(self, attempt: ProofAttemptRecord) -> list[str]:
        codes = list(self._step_failures.get(attempt.id, ()))
        if attempt.verification.failure_code is not None:
            codes.append(attempt.verification.failure_code)
        return codes

    def _partners(self, attempt: ProofAttemptRecord) -> list[str]:
        others = {
            a.strategy.id
            for a in self.attempts.lineage(attempt.id)
            if a.strategy.id and a.strategy.id != attempt.strategy.id
        }
        return sorted(others)

    @staticmethod
    def _models(attempts: list[ProofAttemptRecord]) -> tuple[ModelPreference, ...]:
        totals: Counter[str] = Counter()
        wins: Counter[str] = Counter()
        for a in attempts:
            model = a.setup.model
            key = f"{model.name}@{model.version}/{model.prompt_version}"
            totals[key] += 1
            wins[key] += a.terminal_success
        ranked = sorted(totals, key=lambda k: (-wins[k], -wins[k] / totals[k], k))
        return tuple(
            ModelPreference(configuration=k, attempts=totals[k], verified=wins[k]) for k in ranked
        )


def rebuild_experience(events: Iterable[EventEnvelope]) -> MethodExperience:
    """Experience statistics from a complete log, in log order."""
    experience = MethodExperience()
    for event in effective_events(events):
        experience.apply(event)
    return experience


def _rate(attempts: list[ProofAttemptRecord]) -> float | None:
    finished = [a for a in attempts if a.finished]
    if not finished:
        return None
    return sum(a.terminal_success for a in finished) / len(finished)


def _mean(values: Iterable[int | None]) -> float | None:
    known = [v for v in values if v is not None]
    return sum(known) / len(known) if known else None


def _counts(groups: Iterable[list[str]]) -> tuple[Count, ...]:
    counter: Counter[str] = Counter()
    for group in groups:
        counter.update(group)
    return tuple(
        Count(key=k, count=n) for k, n in sorted(counter.items(), key=lambda kv: (-kv[1], kv[0]))
    )


__all__ = [
    "Count",
    "MethodExperience",
    "MethodStats",
    "ModelPreference",
    "rebuild_experience",
]
