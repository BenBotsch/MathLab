"""Pilot that chooses the model of the experiment on failed proofs (F-25.13)."""

import asyncio
import json
import os
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path

import pytest

from mathlab.benchmarks.ablations import used_calls
from mathlab.benchmarks.external_benchmarks import load_external
from mathlab.benchmarks.failed_proofs_pilot import (
    LEAN_TIMEOUT_SECONDS,
    LIMIT_MESSAGE,
    MAX_MODEL_CALLS,
    MODELS,
    TASKS_FILE,
    Cell,
    EnvironmentChangedError,
    PilotRun,
    PilotTasks,
    RunRecord,
    Setup,
    choose,
    control_seconds,
    draw_tasks,
    evaluate,
    experience_candidates,
    load_tasks,
    main,
    markdown,
    protocol_of,
    run_pilot,
    stored,
    write_report,
)
from mathlab.benchmarks.golden_suite import confirm_source
from mathlab.core.contracts import (
    EngineTimeoutError,
    EngineUnavailableError,
    RequestContext,
    VerifyRequest,
    VerifyResponse,
)
from mathlab.model_adapter import FakeModelAdapter, ModelRateLimitedError
from mathlab.storage.artifacts import FileSystemArtifactStore
from test_ablations import Archiving
from test_tactic_generator import ScriptedVerifier

NOW = datetime(2026, 12, 29, tzinfo=UTC)
LEAN_IMAGE = os.environ.get("MATHLAB_TEST_LEAN_IMAGE")
PILOT = PilotTasks(benchmark="minif2f", version=1, subset="valid", seed=1, tasks=("t1", "t2"))
TWO = ("model-a", "model-b")
GOOD = "by good"


def make_setup(
    work: Path,
    reply: Callable[[str], str] | str = GOOD,
    checker: ScriptedVerifier | None = None,
    guard: Callable[[], None] = lambda: None,
    fingerprint: dict[str, str] | None = None,
) -> Setup:
    targets = {t: confirm_source(f"theorem {t} : 1 + 1 = 2", "test", NOW) for t in PILOT.tasks}
    store = FileSystemArtifactStore(work / "artifacts")
    return Setup(
        targets=targets,
        model=lambda: FakeModelAdapter(reply if callable(reply) else lambda _: reply),
        checker=checker or ScriptedVerifier(GOOD),
        verification=lambda: Archiving(store, targets),
        fingerprint=fingerprint or {"Claude-CLI": "1"},
        guard=guard,
        clock=lambda: NOW,
    )


def run(setup: Setup, work: Path, *, limit: int = 100, workers: int = 1) -> PilotRun:
    return run_pilot(TWO, PILOT, setup, work, samples=3, max_model_calls=limit, workers=workers)


def cells_of(model: str, tokens: int = 10, **hits: int) -> list[Cell]:
    return [
        Cell(
            model=model,
            task=task,
            sample=sample,
            solved=sample <= solved,
            failure_class=None if sample <= solved else "TACTIC_FAILURE",
            error=None if sample <= solved else "error: linarith failed",
            proof=f"by {sample}",
            input_tokens=tokens,
            output_tokens=1,
            model_seconds=2.0,
            lean_seconds=3.0,
            lean_cpu_seconds=1.0,
            lean_limit_hits=0,
            finished_at=NOW,
        )
        for task, solved in hits.items()
        for sample in (1, 2, 3)
    ]


def test_the_recorded_tasks_are_the_draw_of_their_seed() -> None:
    pilot = load_tasks()

    assert draw_tasks(load_external("minif2f")) == pilot
    assert len(set(pilot.tasks)) == 40
    assert len(MODELS) * len(pilot.tasks) * 3 == MAX_MODEL_CALLS == 240


def test_the_pilot_tasks_are_locked_for_the_experience_run() -> None:
    benchmark, pilot = load_external("minif2f"), load_tasks()

    candidates = experience_candidates(benchmark, pilot)

    assert not {t.id for t in candidates} & set(pilot.tasks)
    assert {t.subset for t in candidates} == {"valid"}
    assert len(candidates) == 255 - 40


def test_every_proposal_starts_anew_without_feedback(tmp_path: Path) -> None:
    prompts: list[str] = []

    def reply(prompt: str) -> str:
        prompts.append(prompt)
        return "by wrong"

    result = run(make_setup(tmp_path, reply), tmp_path)

    assert result.stopped is None
    assert len(result.cells) == len(prompts) == 2 * 2 * 3
    assert len(set(prompts)) == len(PILOT.tasks)
    assert not any("failed" in p for p in prompts)
    assert {(c.solved, c.proof) for c in result.cells} == {(False, "by wrong")}
    assert {c.error for c in result.cells} == {"error: linarith failed"}


def test_parallel_workers_finish_every_sample_once(tmp_path: Path) -> None:
    result = run(make_setup(tmp_path), tmp_path, workers=4)

    assert len({c.key for c in result.cells}) == 12
    assert all(c.solved for c in result.cells)
    assert used_calls(tmp_path / "model_calls.txt") == 12


def test_a_run_stops_at_the_call_limit_and_continues(tmp_path: Path) -> None:
    first = run(make_setup(tmp_path), tmp_path, limit=5, workers=3)

    assert first.stopped is not None and "limit 5" in first.stopped
    assert len(first.cells) == used_calls(tmp_path / "model_calls.txt") == 5

    second = run(make_setup(tmp_path), tmp_path, limit=12)

    assert second.stopped is None
    assert len(second.cells) == used_calls(tmp_path / "model_calls.txt") == 12


def test_a_finished_pilot_asks_no_model_again(tmp_path: Path) -> None:
    run(make_setup(tmp_path), tmp_path)

    def fail(prompt: str) -> str:
        raise AssertionError("asked again")

    assert len(run(make_setup(tmp_path, fail), tmp_path).cells) == 12


def test_other_settings_need_a_new_work_directory(tmp_path: Path) -> None:
    run(make_setup(tmp_path), tmp_path)

    with pytest.raises(ValueError, match="other settings"):
        run(make_setup(tmp_path, fingerprint={"Claude-CLI": "2"}), tmp_path)


class Flaky(ScriptedVerifier):
    """Raises ``error`` for the first ``times`` checks."""

    def __init__(self, error: Exception, times: int) -> None:
        super().__init__(GOOD)
        self.error = error
        self.left = times

    async def verify(self, request: VerifyRequest, ctx: RequestContext) -> VerifyResponse:
        if self.left:
            self.left -= 1
            raise self.error
        return await super().verify(request, ctx)


def test_a_technical_failure_is_repeated_and_not_a_failed_proposal(tmp_path: Path) -> None:
    checker = Flaky(EngineUnavailableError("no docker"), 2)

    result = run(make_setup(tmp_path, checker=checker), tmp_path)

    assert result.stopped is None and result.dropped == ()
    assert result.technical_failures == 2
    assert len(result.cells) == 12 and all(c.solved for c in result.cells)
    # The replies were stored before the checks, so the repeats asked no model.
    assert used_calls(tmp_path / "model_calls.txt") == 12


def test_an_outage_ends_the_run_after_three_failures(tmp_path: Path) -> None:
    checker = Flaky(EngineUnavailableError("no docker"), 100)

    result = run(make_setup(tmp_path, checker=checker), tmp_path)

    assert result.cells == ()
    assert result.stopped is not None and "3 technical failures in a row" in result.stopped
    assert used_calls(tmp_path / "model_calls.txt") == 3


def test_a_sample_is_dropped_after_two_repeats(tmp_path: Path) -> None:
    def reply(prompt: str) -> str:
        if "theorem t1" in prompt:
            raise EngineUnavailableError("no answer")
        return GOOD

    for _ in range(10):  # an outage in a row ends a run, the next start goes on
        result = run(make_setup(tmp_path, reply), tmp_path)
        if result.stopped is None:
            break

    assert result.stopped is None
    assert len(result.dropped) == 6 and all("--t1--" in key for key in result.dropped)
    assert result.technical_failures == 6 * 3
    assert {c.task for c in result.cells} == {"t2"}
    assert list(evaluate(result.cells, TWO, 3)[0].hits) == ["t2"]


def test_a_rate_limit_ends_the_run_without_a_failure(tmp_path: Path) -> None:
    def reply(prompt: str) -> str:
        raise ModelRateLimitedError("usage limit")

    result = run(make_setup(tmp_path, reply), tmp_path)

    assert result.stopped == "ModelRateLimitedError: usage limit"
    assert result.technical_failures == 0
    assert used_calls(tmp_path / "model_calls.txt") == 1


def test_a_changed_environment_ends_the_run_before_the_call(tmp_path: Path) -> None:
    def guard() -> None:
        raise EnvironmentChangedError("claude CLI version 2 != pinned 1")

    result = run(make_setup(tmp_path, guard=guard), tmp_path)

    assert result.stopped is not None and "pinned 1" in result.stopped
    assert used_calls(tmp_path / "model_calls.txt") == 0


def test_another_answering_model_ends_the_run(tmp_path: Path) -> None:
    class Substitute(FakeModelAdapter):
        async def complete(self, request, ctx):  # type: ignore[no-untyped-def]
            call = await super().complete(request, ctx)
            return call.model_copy(update={"model_version": "model-c"})

    setup = make_setup(tmp_path)
    changed = Setup(**{**vars(setup), "model": lambda: Substitute(lambda _: GOOD)})

    result = run(changed, tmp_path)

    assert result.cells == ()
    assert result.stopped is not None and "model-c answered" in result.stopped


def test_a_check_at_the_limit_runs_once_more(tmp_path: Path) -> None:
    result = run(make_setup(tmp_path, checker=Flaky(EngineTimeoutError("slow"), 1)), tmp_path)

    assert all(c.solved for c in result.cells)
    assert sum(c.lean_limit_hits for c in result.cells) == 1


def test_a_proof_twice_at_the_limit_is_a_failed_proposal(tmp_path: Path) -> None:
    result = run(make_setup(tmp_path, checker=Flaky(EngineTimeoutError("slow"), 2)), tmp_path)

    [failed] = [c for c in result.cells if not c.solved]
    assert failed.error == LIMIT_MESSAGE
    assert result.technical_failures == 0
    assert sum(r.lean_limit_rejections for r in evaluate(result.cells, TWO, 3)) == 1


@pytest.mark.parametrize("control", [200.0, EngineTimeoutError("slow")])
def test_a_limit_on_a_busy_machine_ends_the_run(tmp_path: Path, control: float | Exception) -> None:
    async def busy() -> float:
        if isinstance(control, Exception):
            raise control
        return control

    checker = Flaky(EngineTimeoutError("slow"), 1)
    setup = make_setup(tmp_path, checker=checker)
    result = run(Setup(**{**vars(setup), "control": busy}), tmp_path)

    assert result.cells == () and result.technical_failures == 0
    assert result.stopped is not None and "OverloadedError" in result.stopped

    # Later, on an idle machine, the stored reply is checked without a new call.
    result = run(setup, tmp_path)
    assert result.stopped is None and all(c.solved for c in result.cells)
    assert used_calls(tmp_path / "model_calls.txt") == 12


def test_a_check_gets_the_time_of_the_pilot(tmp_path: Path) -> None:
    seen: set[float] = set()

    class Watching(ScriptedVerifier):
        async def verify(self, request: VerifyRequest, ctx: RequestContext) -> VerifyResponse:
            seen.add(ctx.timeout_seconds)
            return await super().verify(request, ctx)

    run(make_setup(tmp_path, checker=Watching(GOOD)), tmp_path)

    assert seen == {LEAN_TIMEOUT_SECONDS}


def test_proofs_at_the_limit_count_in_the_lean_times() -> None:
    cells = cells_of("model-a", t1=1)
    slow = {"lean_cpu_seconds": None, "lean_seconds": 1800.0, "lean_limit_hits": 2}
    cached = {"lean_cpu_seconds": None, "lean_seconds": 0.1}
    cells = [cells[0], cells[1].model_copy(update=slow), cells[2].model_copy(update=cached)]

    [result] = evaluate(cells, ("model-a",), 3)

    assert result.lean_seconds == (3.0, 1800.0)
    assert result.lean_cpu_seconds == (1.0,)


def test_a_second_run_in_the_same_directory_is_refused(tmp_path: Path) -> None:
    def reply(prompt: str) -> str:
        with pytest.raises(ValueError, match="another run uses"):
            run(make_setup(tmp_path), tmp_path)
        return GOOD

    result = run(make_setup(tmp_path, reply), tmp_path)

    assert result.stopped is None and all(c.solved for c in result.cells)


def test_an_unexpected_error_ends_the_run_and_keeps_the_samples(tmp_path: Path) -> None:
    guards = iter([None, None, OSError("disk full")])

    def guard() -> None:
        if error := next(guards):
            raise error

    result = run(make_setup(tmp_path, guard=guard), tmp_path)

    assert len(result.cells) == 2
    assert result.stopped == "unexpected OSError: disk full"


def test_the_report_names_tasks_with_missing_samples(tmp_path: Path) -> None:
    run(make_setup(tmp_path), tmp_path, limit=11)
    results = evaluate(stored(tmp_path), TWO, 3)

    text = markdown(results, protocol_of(tmp_path, PILOT), NOW)

    assert list(results[0].hits) == ["t1"]
    assert "entfallen für beide Modelle: `t2` (5 von 6)" in text


def test_the_most_partly_solved_tasks_win() -> None:
    cells = cells_of("model-a", t1=3, t2=3, t3=1) + cells_of("model-b", t1=1, t2=2, t3=0)

    results = evaluate(cells, TWO, 3)
    choice = choose(results)

    assert [r.partly_solved for r in results] == [1, 2]
    assert (choice.model, choice.tied, choice.plan_holds) == ("model-b", False, True)


def test_a_tie_goes_to_fewer_tokens() -> None:
    cells = cells_of("model-a", tokens=20, t1=1) + cells_of("model-b", tokens=10, t1=2)

    choice = choose(evaluate(cells, TWO, 3))

    assert (choice.model, choice.tied) == ("model-b", True)


@pytest.mark.parametrize(("hits", "holds"), [(0, False), (1, True), (3, False)])
def test_a_solve_rate_at_the_edge_calls_for_a_new_plan(hits: int, holds: bool) -> None:
    results = evaluate(cells_of("model-a", t1=hits), ("model-a",), 3)

    assert choose(results).plan_holds is holds


def test_no_choice_without_a_complete_task() -> None:
    results = evaluate(cells_of("model-a", t1=1), TWO, 3)

    with pytest.raises(ValueError, match="no task is complete"):
        choose(results)


def test_the_report_names_hits_tokens_times_and_the_choice(tmp_path: Path) -> None:
    work, output = tmp_path / "work", tmp_path / "report"
    replies = iter([GOOD, "by wrong"] * 6)
    run(make_setup(work, lambda _: next(replies)), work)
    record = RunRecord(started_at=NOW, finished_at=NOW, commit="abc", workers=1, stopped=None)
    (work / "runs.jsonl").write_text(record.model_dump_json() + "\n", encoding="utf-8")

    protocol = protocol_of(work, PILOT)
    write_report(work, output, protocol, NOW)

    text = (output / "README.md").read_text(encoding="utf-8")
    assert "| Gelöste Vorschläge | 6 von 6 (100 %) | 0 von 6 (0 %) |" in text
    assert "| `t1` | 3 | 0 |" in text
    assert "Eingabetokens" in text and "Modellaufruf, Median / Mittel (s)" in text
    assert "Der Plan wird überarbeitet." in text
    assert PILOT.digest in text and "Commit `abc`" in text
    assert len(json.loads((output / "cells.json").read_text(encoding="utf-8"))) == 12


def test_the_report_refuses_samples_of_other_tasks(tmp_path: Path) -> None:
    run(make_setup(tmp_path), tmp_path)

    with pytest.raises(ValueError, match="other tasks"):
        protocol_of(tmp_path, PILOT.model_copy(update={"tasks": ("t1",)}))


def test_the_report_explains_a_tie(tmp_path: Path) -> None:
    run(make_setup(tmp_path), tmp_path)
    results = evaluate(cells_of("model-a", t1=1) + cells_of("model-b", t1=1), TWO, 3)

    text = markdown(results, protocol_of(tmp_path, PILOT), NOW)

    assert "entschieden haben die Tokens" in text


def test_the_tasks_are_drawn_only_once() -> None:
    assert TASKS_FILE.exists()
    with pytest.raises(SystemExit, match="drawn once"):
        main(["draw"])


@pytest.mark.skipif(LEAN_IMAGE is None, reason="MATHLAB_TEST_LEAN_IMAGE not set")
def test_lean_accepts_the_control_check() -> None:
    assert LEAN_IMAGE is not None
    assert asyncio.run(control_seconds(LEAN_IMAGE, NOW)) > 0
