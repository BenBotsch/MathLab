"""Discover-and-Prove separation of benchmark results (ARCH §16.1; F-11.07)."""

from datetime import UTC, datetime
from uuid import uuid4

import pytest
from pydantic import ValidationError

from mathlab.benchmarks.benchmark_metrics import BudgetMismatchError, Cost, Sample, SampleOutcome
from mathlab.benchmarks.discover_and_prove import (
    DiscoverAndProveError,
    TaskRun,
    markdown,
    separate,
)
from mathlab.benchmarks.external_benchmarks import AnswerForm
from mathlab.core.attempt_protocol import AttemptBudget

BUDGET = AttemptBudget(model_calls=10, tokens=None, runtime_seconds=60.0)
S, F = SampleOutcome.SOLVED, SampleOutcome.FAILED
GIVEN, SEALED, UNMARKED = AnswerForm.IN_STATEMENT, AnswerForm.SEALED, AnswerForm.UNMARKED


def sample(outcome: SampleOutcome, budget: AttemptBudget = BUDGET) -> Sample:
    return Sample(
        problem_id=uuid4(),
        budget=budget,
        outcome=outcome,
        runtime_seconds=1.0,
        cost=Cost(model_calls=1, tokens=None, runtime_seconds=1.0),
    )


def run(
    task: str, form: AnswerForm, proof: SampleOutcome, answer: SampleOutcome | None = None
) -> TaskRun:
    return TaskRun(
        task_id=task,
        answer_form=form,
        proof=sample(proof),
        answer=None if answer is None else sample(answer),
    )


RUNS = [
    run("given_1", GIVEN, S),
    run("given_2", GIVEN, S),
    run("sealed_1", SEALED, S, answer=S),
    run("sealed_2", SEALED, F, answer=F),
    run("plain_1", UNMARKED, F),
]


def test_answer_discovery_and_formal_proof_are_separate_results() -> None:
    result = separate(RUNS)
    found = result.answer_discovery
    assert found is not None
    assert (found.problems, found.solved_problems) == (2, 1)
    proofs = result.formal_proof
    assert {f: (r.problems, r.solved_problems) for f, r in proofs.items()} == {
        GIVEN: (2, 2),
        SEALED: (2, 1),
        UNMARKED: (1, 0),
    }


def test_a_given_answer_never_counts_as_a_discovered_one() -> None:
    result = separate([run("given_1", GIVEN, S), run("given_2", GIVEN, S)])
    assert result.answer_discovery is None
    assert result.formal_proof[GIVEN].success_rate == 1.0


def test_tasks_with_the_answer_in_the_statement_are_marked() -> None:
    assert separate(RUNS).answer_in_statement == ("given_1", "given_2")


def test_a_sealed_task_needs_an_answer_result() -> None:
    with pytest.raises(ValidationError, match="sealed task needs"):
        run("t", SEALED, S)


@pytest.mark.parametrize("form", [GIVEN, UNMARKED])
def test_only_a_sealed_task_has_an_answer_to_discover(form: AnswerForm) -> None:
    with pytest.raises(ValidationError, match="only a sealed task"):
        run("t", form, S, answer=S)


def test_one_task_cannot_appear_with_two_answer_forms() -> None:
    with pytest.raises(DiscoverAndProveError, match="two answer forms"):
        separate([run("t", GIVEN, S), run("t", UNMARKED, S)])


def test_each_result_keeps_the_budget_rule() -> None:
    other = AttemptBudget(model_calls=20, tokens=None, runtime_seconds=60.0)
    mixed = TaskRun(task_id="t", answer_form=UNMARKED, proof=sample(S, other))
    with pytest.raises(BudgetMismatchError):
        separate([run("u", UNMARKED, S), mixed])


def test_no_runs_is_an_error() -> None:
    with pytest.raises(ValueError, match="no task runs"):
        separate([])


def test_markdown_shows_both_values_in_separate_sections() -> None:
    text = markdown(separate(RUNS), "PutnamBench", datetime(2026, 12, 18, tzinfo=UTC))
    discovery, proof = text.split("## Formaler Beweis")
    assert "## Antwortentdeckung" in discovery and "| 2 | 1 | 0.50 |" in discovery
    assert "| Antwort steht in der Aussage | 2 | 2 | 1.00 |" in proof
    assert "| Antwort verborgen | 2 | 1 | 0.50 |" in proof
    assert "Aufgaben, deren Aussage die Antwort enthält: 2" in proof


def test_markdown_without_sealed_tasks_says_there_is_no_discovery() -> None:
    text = markdown(separate([run("g", GIVEN, S)]), "miniF2F", datetime(2026, 12, 18, tzinfo=UTC))
    assert "keine Antwortentdeckung" in text
    assert "zählt nicht als entdeckt" in text
