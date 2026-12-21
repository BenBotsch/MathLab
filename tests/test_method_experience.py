"""F-06.05: experience statistics per method, rebuilt from events (ARCH §5.2)."""

from uuid import UUID, uuid4

from mathlab.knowledge.method_experience import Count, MethodExperience, rebuild_experience
from mathlab.problems.problem_classifier import Classification, RuleClassifier, classified_payload
from mathlab.testing.events import (
    Log,
    attempt_finished,
    attempt_started,
    sample_setup,
    step_proposed,
    step_rejected,
)

INDUCTION = "proof.induction.natural_numbers"
DIRECT = "proof.direct"
A, B, C = uuid4(), uuid4(), uuid4()


def classify(log: Log, problem: UUID, domain: str) -> None:
    result = Classification(domain=domain, methods=("x",), complexity=1)
    log.add("problem.classified", classified_payload(problem, result, RuleClassifier()))


def start(log: Log, problem: UUID, method: str, parent: UUID | None = None, **setup: str) -> UUID:
    attempt = uuid4()
    s = sample_setup()
    s["model"].update(setup)
    log.add(
        "proof.attempt.started",
        attempt_started(attempt, parent, problem_id=str(problem), strategy_id=method, setup=s),
    )
    return attempt


def reject(log: Log, attempt: UUID, code: str | None) -> None:
    step = uuid4()
    log.add("proof.step.proposed", step_proposed(step, attempt))
    log.add("proof.step.rejected", step_rejected(step, failure_code=code))


def history() -> Log:
    log = Log()
    classify(log, A, "number_theory")
    a1 = start(log, A, DIRECT)
    reject(log, a1, "TYPE_ERROR")
    log.add("proof.attempt.finished", attempt_finished(a1, model_calls=4, duration_ms=100))
    a2 = start(log, A, INDUCTION, a1)
    log.add("proof.attempt.finished", attempt_finished(a2, model_calls=2, duration_ms=50))
    log.add("proof.completed", {"attempt_id": str(a2), "verification_result_id": str(uuid4())})
    a3 = start(log, B, INDUCTION, prompt_version="plain-v1")
    reject(log, a3, None)
    log.add("proof.verification.failed", {"attempt_id": str(a3), "failure_code": "MISSING_LEMMA"})
    log.add("proof.attempt.finished", attempt_finished(a3, model_calls=6, duration_ms=150))
    start(log, C, INDUCTION)  # never finished, never classified
    classify(log, B, "algebra")  # after the attempt: resolved at query time
    return log


def test_statistics_are_rebuilt_from_events() -> None:
    events = history().events
    first, second = rebuild_experience(events), rebuild_experience(events)
    assert first.methods() == (DIRECT, INDUCTION)
    for method in first.methods():
        assert first.stats(method) == second.stats(method)

    s = first.stats(INDUCTION)
    assert (s.attempts, s.problems, s.finished, s.verified) == (3, 3, 2, 1)
    assert s.success_rate == 0.5
    assert s.success_by_class == {"algebra": 0.0, "number_theory": 1.0, "unclassified": None}
    assert s.observed_valid_classes == ("number_theory",)
    assert (s.mean_model_calls, s.mean_duration_ms) == (4.0, 100.0)
    assert s.common_failures == (
        Count(key="MISSING_LEMMA", count=1),
        Count(key="UNCLASSIFIED", count=1),
    )
    assert s.helpful_combinations == (Count(key=DIRECT, count=1),)
    assert [(m.configuration, m.attempts, m.verified) for m in s.preferred_models] == [
        ("local_prover@0.4.2/induction-v3", 2, 1),
        ("local_prover@0.4.2/plain-v1", 1, 0),
    ]


def test_every_field_is_queryable_by_problem_class() -> None:
    experience = rebuild_experience(history().events)

    nt = experience.stats(INDUCTION, "number_theory")
    assert (nt.attempts, nt.verified, nt.success_rate) == (1, 1, 1.0)
    assert nt.success_by_class == {"number_theory": 1.0}
    assert nt.observed_valid_classes == ("number_theory",)
    assert (nt.mean_model_calls, nt.mean_duration_ms) == (2.0, 50.0)
    assert nt.common_failures == ()
    assert nt.helpful_combinations == (Count(key=DIRECT, count=1),)
    assert [m.configuration for m in nt.preferred_models] == ["local_prover@0.4.2/induction-v3"]

    algebra = experience.stats(INDUCTION, "algebra")
    assert (algebra.attempts, algebra.verified, algebra.success_rate) == (1, 0, 0.0)
    assert algebra.observed_valid_classes == ()
    assert algebra.mean_model_calls == 6.0
    assert [c.key for c in algebra.common_failures] == ["MISSING_LEMMA", "UNCLASSIFIED"]
    assert algebra.helpful_combinations == ()

    direct = experience.stats(DIRECT, "number_theory")
    assert direct.common_failures == (Count(key="TYPE_ERROR", count=1),)
    assert direct.success_rate == 0.0

    empty = experience.stats(INDUCTION, "geometry")
    assert (empty.attempts, empty.success_rate, empty.mean_model_calls) == (0, None, None)


def test_agent_claims_do_not_count_as_success() -> None:
    log = Log()
    attempt = start(log, A, INDUCTION)
    log.add("proof.attempt.finished", attempt_finished(attempt, verified_progress=1.0))
    experience = MethodExperience()
    for event in log.events:
        experience.apply(event)

    stats = experience.stats(INDUCTION)
    assert (stats.verified, stats.success_rate) == (0, 0.0)
    assert stats.observed_valid_classes == ()
