"""Discover-and-Prove separation of benchmark results (ARCH §2.2, §16.1; F-11.07).

Some benchmark statements already contain the answer they ask for (``answer(...)`` in miniF2F).
Proving such a statement is not the same as solving the problem, because the answer was never
discovered. A report that merged both would overstate what the system can do. This module keeps
two results apart:

* **Answer discovery** exists only for tasks whose answer is *sealed*, that is withheld from the
  statement (PutnamBench). A sample ``SOLVED`` here means the checker confirmed that the answer
  the system found equals the sealed one; this module never judges answers itself.
* **Formal proof** is reported per ``AnswerForm``, so a proof of a statement that gives its
  answer (``IN_STATEMENT``) is never added to the proofs of tasks without an answer part.

The two results are never combined into one number. A task whose answer form is not marked by
upstream (``UNMARKED``) stays unmarked: it may still state its answer, which this module cannot
tell, and the report says so.

Both results are ``BenchmarkReport`` objects of ``benchmark_metrics.report``, so the budget rule
of F-11.09 holds for each of them: one budget per result.
"""

from collections.abc import Iterable, Sequence
from datetime import datetime
from typing import Self

from pydantic import BaseModel, ConfigDict, model_validator

from mathlab.benchmarks.benchmark_metrics import BenchmarkReport, Sample, report
from mathlab.benchmarks.external_benchmarks import AnswerForm


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class DiscoverAndProveError(ValueError):
    """Task results contradict the separation of answer discovery and formal proof."""


class TaskRun(_Frozen):
    """One attempt on one benchmark task, with its answer and proof results kept apart.

    ``answer`` is the discovery attempt and exists exactly for ``SEALED`` tasks. A task that
    gives its answer or has no marked answer has no discovery result, so a given answer can
    never count as a discovered one.
    """

    task_id: str
    answer_form: AnswerForm
    proof: Sample
    answer: Sample | None = None

    @model_validator(mode="after")
    def _answer_only_when_sealed(self) -> Self:
        sealed = self.answer_form is AnswerForm.SEALED
        if sealed and self.answer is None:
            raise DiscoverAndProveError(f"{self.task_id}: a sealed task needs an answer result")
        if not sealed and self.answer is not None:
            raise DiscoverAndProveError(
                f"{self.task_id}: only a sealed task has an answer to discover"
            )
        return self


class DiscoverAndProveReport(_Frozen):
    """Answer discovery and formal proof as separate results."""

    answer_discovery: BenchmarkReport | None
    """Over the sealed tasks; ``None`` if the run has none."""
    formal_proof: dict[AnswerForm, BenchmarkReport]
    """Formal proof per answer form that occurs in the run."""
    answer_in_statement: tuple[str, ...]
    """Tasks whose statement contains the answer, marked as in the task list."""


def separate(runs: Sequence[TaskRun], ks: Iterable[int] = (1,)) -> DiscoverAndProveReport:
    """Report answer discovery and formal proof of ``runs`` separately.

    Raises:
        DiscoverAndProveError: If a task appears with two answer forms.
        ValueError: Without runs, or if a ``k`` exceeds a problem's sample count.
        mathlab.benchmarks.benchmark_metrics.BudgetMismatchError: If a result mixes budgets.
    """
    if not runs:
        raise ValueError("no task runs")
    ks = tuple(ks)
    forms: dict[str, AnswerForm] = {}
    for r in runs:
        if forms.setdefault(r.task_id, r.answer_form) is not r.answer_form:
            raise DiscoverAndProveError(f"{r.task_id}: appears with two answer forms")
    answers = [r.answer for r in runs if r.answer is not None]
    return DiscoverAndProveReport(
        answer_discovery=report(answers, ks) if answers else None,
        formal_proof={
            form: report([r.proof for r in runs if r.answer_form is form], ks)
            for form in AnswerForm
            if any(r.answer_form is form for r in runs)
        },
        answer_in_statement=tuple(
            sorted(t for t, f in forms.items() if f is AnswerForm.IN_STATEMENT)
        ),
    )


_FORM_LABEL = {
    AnswerForm.IN_STATEMENT: "Antwort steht in der Aussage",
    AnswerForm.SEALED: "Antwort verborgen",
    AnswerForm.UNMARKED: "Antwort nicht markiert",
}


def markdown(result: DiscoverAndProveReport, benchmark: str, created: datetime) -> str:
    """The separated results as a Markdown benchmark report (German prose)."""
    lines = [
        f"# Discover and Prove: {benchmark}",
        "",
        f"Erzeugt am {created:%Y-%m-%d} (F-11.07). Antwortentdeckung und formaler Beweis stehen "
        "getrennt, sie werden nicht zu einer Zahl zusammengefasst.",
        "",
        "## Antwortentdeckung",
        "",
    ]
    found = result.answer_discovery
    if found is None:
        lines.append(
            "Keine Aufgabe mit verborgener Antwort, daher gibt es keine Antwortentdeckung. Eine "
            "Antwort, die in der Aussage steht, zählt nicht als entdeckt."
        )
    else:
        lines += [
            "| Aufgaben | gelöst | Erfolgsquote |",
            "| --- | --- | --- |",
            f"| {found.problems} | {found.solved_problems} | {found.success_rate:.2f} |",
        ]
    lines += ["", "## Formaler Beweis", "", "| Antwortform | Aufgaben | gelöst | Erfolgsquote |"]
    lines.append("| --- | --- | --- | --- |")
    for form, proof in result.formal_proof.items():
        lines.append(
            f"| {_FORM_LABEL[form]} | {proof.problems} | {proof.solved_problems} | "
            f"{proof.success_rate:.2f} |"
        )
    lines += [
        "",
        f"Aufgaben, deren Aussage die Antwort enthält: {len(result.answer_in_statement)}. "
        "Ihr Beweis zeigt nicht, dass das System die Antwort gefunden hat.",
        "",
        "Bei „Antwort nicht markiert“ kennt die Quelle keine Markierung. Die Aussage kann "
        "trotzdem eine Antwort enthalten.",
        "",
    ]
    return "\n".join(lines)


__all__ = [
    "DiscoverAndProveError",
    "DiscoverAndProveReport",
    "TaskRun",
    "markdown",
    "separate",
]
