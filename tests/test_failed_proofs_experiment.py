"""Runner and evaluation of the experiment on failed proofs (F-25.12), without Lean and model."""

import json
import math
import re
import shutil
import statistics
from collections import Counter
from collections.abc import Callable
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID

import pytest

from mathlab.benchmarks.ablations import used_calls
from mathlab.benchmarks.failed_proofs_analysis import (
    MEASURES,
    PRIMARY,
    complete_blocks,
    evaluate,
    holm,
    permutation_p,
    write_report,
)
from mathlab.benchmarks.failed_proofs_experiment import (
    CONDITION_NAMES,
    DEFAULT_CONDITIONS,
    Budget,
    CallRecord,
    Cell,
    ExperimentConfig,
    Proposal,
    Setup,
    budget_from,
    comparable,
    count_tokens,
    load_budget,
    load_memory,
    load_selection,
    log_run,
    main,
    main_blocks,
    run_experience,
    run_main,
    run_preselect,
    select,
    stored,
)
from mathlab.benchmarks.golden_suite import confirm_source
from mathlab.core.agent_messages import AgentResultMessage, AgentResultStatus, PartVerification
from mathlab.core.contracts import EngineUnavailableError, FailureCode
from mathlab.core.event_types import ProofStepRejected
from mathlab.core.state_snapshot import StateSnapshot
from mathlab.model_adapter import FakeModelAdapter, ModelRateLimitedError
from mathlab.orchestrator import AgentContext, AgentTask
from mathlab.storage.artifacts import FileSystemArtifactStore
from test_ablations import Archiving
from test_experience_memory import WordEmbedder
from test_tactic_generator import ScriptedVerifier

NOW = datetime(2027, 1, 2, tzinfo=UTC)
GOOD = "by good"
WRONG = "by simp"

STATEMENTS = {
    # experience pool
    "easy_add": "theorem easy_add (n : Nat) : n + 0 = n",
    "never_mul": "theorem never_mul (n : Nat) : n * 1 = n",
    "never_le": "theorem never_le (n : Nat) : n ≤ n + 1",
    # test pool
    "easy_test": "theorem easy_test (a b : Nat) : a + b = b + a",
    "some_test": "theorem some_test (a : Nat) : a * 2 = a + a",
    "never_test": "theorem never_test (a : Nat) : a < a + 1",
    "never_other": "theorem never_other (a b : Nat) : a * b = b * a",
    "copy_of_add": "theorem copy_of_add (k : Nat) : k + 0 = k",
}
EXPERIENCE = ("easy_add", "never_mul", "never_le")
TEST = ("easy_test", "some_test", "never_test", "never_other", "copy_of_add")

CONFIG = ExperimentConfig(
    model="model-a",
    experience_tasks=3,
    experience_calls=3,
    min_tasks=2,
    max_tasks=3,
    attempts_per_condition=7,
    call_cap=4,
)


class Model:
    """``easy`` tasks succeed at once, ``some`` on every third call, ``never`` never."""

    def __init__(self) -> None:
        self.calls: Counter[str] = Counter()
        self.prompts: list[str] = []

    def __call__(self, prompt: str) -> str:
        self.prompts.append(prompt)
        name = re.search(r"theorem (\w+)", prompt)
        assert name is not None
        task = name[1]
        self.calls[task] += 1
        if task.startswith("easy") or (task.startswith("some") and self.calls[task] % 3 == 0):
            return GOOD
        return WRONG


def make_setup(
    work: Path,
    reply: Callable[[str], str] | None = None,
    fail_with: Exception | None = None,
    fingerprint: dict[str, str] | None = None,
) -> Setup:
    targets = {t: confirm_source(source, "test", NOW) for t, source in STATEMENTS.items()}
    store = FileSystemArtifactStore(work / "artifacts")
    answer = reply or Model()
    return Setup(
        targets=targets,
        experience_pool=EXPERIENCE,
        test_pool=TEST,
        model=lambda: FakeModelAdapter(answer, fail_with=fail_with),
        checker=ScriptedVerifier(GOOD),
        verification=lambda: Archiving(store, targets),
        embedder=WordEmbedder(),
        fingerprint=fingerprint or {"Claude-CLI": "1"},
        clock=lambda: NOW,
    )


@pytest.fixture(scope="module")
def finished(tmp_path_factory: pytest.TempPathFactory) -> tuple[Path, Model]:
    """All three phases with one model double."""
    work = tmp_path_factory.mktemp("experiment")
    model = Model()
    for phase in (run_experience, run_preselect, run_main):
        run = phase(CONFIG, make_setup(work, model), work, max_model_calls=500)
        assert run.stopped is None, run.stopped
    return work, model


def test_the_experience_run_freezes_the_memory(finished: tuple[Path, Model]) -> None:
    work, _ = finished
    cells = stored(work, "experience")
    memory = load_memory(work)

    assert {c.condition for c in cells} == {"none"}
    assert {len(c.calls) for c in cells if not c.solved} == {3}
    assert {e.kind.value for e in memory.entries} == {"SUCCESS", "FAILURE"}


def test_the_budget_comes_from_the_samples_of_the_selected_tasks(
    finished: tuple[Path, Model],
) -> None:
    work, _ = finished
    selection, budget = load_selection(work), load_budget(work)
    samples = [c for c in stored(work, "preselect") if c.task in selection.reps]

    assert budget.call_tokens == round(statistics.median(c.tokens for c in samples))
    assert budget.tokens == 6 * budget.call_tokens
    # Six calls fit into the budget before the cap of ten would bind.
    assert budget.cap == 6
    long = [cell("t", "resample", 1, solved=False, tokens=n) for n in (100, 900, 1000)]
    assert budget_from(ExperimentConfig(), long) == Budget(tokens=5400, cap=10, call_tokens=900)


def test_preselection_excludes_equal_statements_and_certain_tasks(
    finished: tuple[Path, Model],
) -> None:
    work, _ = finished
    selection = load_selection(work)

    assert "copy_of_add" in selection.excluded
    assert selection.hits == {"easy_test": 3, "some_test": 1, "never_test": 0, "never_other": 0}
    assert "easy_test" not in selection.reps
    assert "some_test" in selection.reps and len(selection.reps) == 3
    assert sorted(selection.reps.values()) == [2, 2, 3]
    assert all(len(c.calls) == 1 for c in stored(work, "preselect"))


def test_the_main_run_has_every_condition_in_every_block_under_one_budget(
    finished: tuple[Path, Model],
) -> None:
    work, _ = finished
    cells, budget = stored(work, "main"), load_budget(work)

    assert len(cells) == 7 * 5
    assert complete_blocks(cells) == cells
    by_condition = {n: [c for c in cells if c.condition == n] for n in CONDITION_NAMES}
    for condition in by_condition.values():
        for cell in condition:
            # Only proposals whose call fitted into the budget count.
            within = [
                sum(c.counted_prompt + c.output_tokens for c in cell.calls[: i + 1])
                for i in range(len(cell.calls))
            ]
            assert len(cell.proposals) == sum(total <= budget.tokens for total in within)
            assert len(cell.calls) <= budget.cap
    shown = {n: {e.kind for c in g for e in c.shown} for n, g in by_condition.items()}
    assert shown == {
        "resample": set(),
        "none": set(),
        "successes": {"SUCCESS"},
        "failures": {"FAILURE"},
        "both": {"SUCCESS", "FAILURE"},
    }


def test_only_resampling_hides_the_rejection(finished: tuple[Path, Model]) -> None:
    work, _ = finished
    budget = load_budget(work)
    cells = {c.key: c for c in stored(work, "main")}
    resample = cells["never_test--resample--1"]
    none = cells["never_test--none--1"]

    assert len({c.counted_prompt for c in resample.calls}) == 1
    assert none.calls[1].counted_prompt > none.calls[0].counted_prompt
    # A missing lemma or an exhausted approach does not end an attempt early.
    for cell in (resample, none):
        spent = cell.tokens
        assert (
            len(cell.calls) == budget.cap or spent + cell.calls[-1].counted_prompt > budget.tokens
        )


def test_the_report_names_measures_intervals_and_protocol(
    finished: tuple[Path, Model], tmp_path: Path
) -> None:
    work, _ = finished

    write_report(work, tmp_path, NOW, replicates=200)

    text = (tmp_path / "README.md").read_text(encoding="utf-8")
    for measure in MEASURES:
        assert f"| {measure.name} | " in text
    for stated in ("`both` gegen `successes`", load_memory(work).content_hash, "Zählregel",
                   "copy_of_add", "Claude-CLI: `1`", "Blöcke: 7 von 7"):  # fmt: skip
        assert stated in text
    rows = json.loads((tmp_path / "cells.json").read_text(encoding="utf-8"))
    assert {phase: len(cells) for phase, cells in rows.items()} == {
        "experience": 3,
        "preselect": 12,
        "main": 35,
    }


def test_finished_phases_ask_no_model_again(finished: tuple[Path, Model]) -> None:
    work, model = finished
    before = len(model.prompts)

    for phase in (run_experience, run_preselect, run_main):
        assert phase(CONFIG, make_setup(work, model), work, max_model_calls=500).stopped is None

    assert len(model.prompts) == before


def test_each_phase_stops_at_its_call_limit_and_continues(tmp_path: Path) -> None:
    model = Model()
    first = run_experience(CONFIG, make_setup(tmp_path, model), tmp_path, max_model_calls=2)

    assert first.stopped is not None and "limit 2" in first.stopped
    assert used_calls(tmp_path / "experience" / "model_calls.txt") == 2
    assert not (tmp_path / "frozen.json").exists()
    with pytest.raises(ValueError, match="finish the experience run"):
        run_preselect(CONFIG, make_setup(tmp_path, model), tmp_path, max_model_calls=50)

    second = run_experience(CONFIG, make_setup(tmp_path, model), tmp_path, max_model_calls=50)

    assert second.stopped is None
    # Replies stored before the stop are replayed, not asked again.
    assert used_calls(tmp_path / "experience" / "model_calls.txt") == len(model.prompts)


def test_the_subscription_limit_stops_without_a_failure(tmp_path: Path) -> None:
    setup = make_setup(tmp_path, fail_with=ModelRateLimitedError("limit"))

    run = run_experience(CONFIG, setup, tmp_path, max_model_calls=50)

    assert run.stopped is not None and "ModelRateLimitedError" in run.stopped
    assert run.technical_failures == 0 and run.cells == ()


def test_a_cell_lost_in_the_main_run_drops_its_block(
    finished: tuple[Path, Model], tmp_path: Path
) -> None:
    work, _ = finished
    selection, budget = load_selection(work), load_budget(work)
    task, rep, names = main_blocks(CONFIG, selection)[0]
    copy_of_the_earlier_phases(work, tmp_path)
    lost = f"{task}--{names[1]}--{rep}"
    (tmp_path / "main").mkdir()
    (tmp_path / "main" / "failures.json").write_text(json.dumps({lost: ["a", "b", "c"]}))

    run = run_main(CONFIG, make_setup(tmp_path), tmp_path, max_model_calls=500)

    assert run.stopped is None and run.dropped == (lost,)
    assert budget.tokens > 0
    assert not [c for c in run.cells if (c.task, c.rep) == (task, rep)]
    assert len(run.cells) == 6 * 5


def test_other_settings_need_a_new_work_directory(finished: tuple[Path, Model]) -> None:
    work, _ = finished

    with pytest.raises(ValueError, match="other settings"):
        run_main(CONFIG, make_setup(work, fingerprint={"Claude-CLI": "2"}), work, max_model_calls=1)


class Recheck:
    """A Verification Agent whose second check refuses the proof."""

    role = Archiving.role
    version = "0"

    async def run(self, task: AgentTask, ctx: AgentContext) -> AgentResultMessage:
        before = StateSnapshot(goals=())
        ctx.emit(
            "proof.step.rejected",
            ProofStepRejected(
                step_id=UUID(str(task.input["step_id"])),
                failure_code=FailureCode.RESOURCE_EXHAUSTION,
                message="lean timed out",
                state_after_fingerprint=before.fingerprint,
                state_after=before,
            ),
        )
        return AgentResultMessage(
            task_id=task.task_id,
            agent=task.agent_id,
            status=AgentResultStatus.FAILURE,
            method="proof-obligation",
            verification={"proof": PartVerification.REJECTED},
            evidence_ids=(),
            generated_lemmas=(),
            remaining_goals=1,
            recommended_next_action="repair",
        )


def copy_of_the_earlier_phases(work: Path, target: Path) -> None:
    for name in (
        "memory.json",
        "frozen.json",
        "budget.json",
        "selection.json",
        "experience/settings.json",
    ):
        (target / name).parent.mkdir(exist_ok=True)
        (target / name).write_bytes((work / name).read_bytes())


def test_a_proof_refused_by_the_second_check_is_no_failed_attempt(tmp_path: Path) -> None:
    setup = replace(make_setup(tmp_path), verification=lambda: Recheck())

    run = run_experience(CONFIG, setup, tmp_path, max_model_calls=50)

    assert run.technical_failures >= 1
    assert not [c for c in run.cells if c.task == "easy_add"]
    assert "the second check refused" in (tmp_path / "experience" / "failures.json").read_text()


def test_no_phase_runs_in_another_environment_than_the_experience_run(tmp_path: Path) -> None:
    run_experience(CONFIG, make_setup(tmp_path), tmp_path, max_model_calls=50)
    other = make_setup(tmp_path, fingerprint={"Claude-CLI": "2"})

    with pytest.raises(ValueError, match="than the experience run: fingerprint"):
        run_preselect(CONFIG, other, tmp_path, max_model_calls=50)


def test_a_broken_cell_of_the_main_run_is_repeated_at_once(
    finished: tuple[Path, Model], tmp_path: Path
) -> None:
    work, _ = finished
    copy_of_the_earlier_phases(work, tmp_path)
    order: list[str] = []
    model = Model()

    def reply(prompt: str) -> str:
        order.append(prompt)
        if len(order) == 1:
            raise EngineUnavailableError("down once")
        return model(prompt)

    run = run_main(CONFIG, make_setup(tmp_path, reply), tmp_path, max_model_calls=500)

    assert run.stopped is None and run.technical_failures == 1
    assert order[1] == order[0]
    assert complete_blocks(run.cells) == run.cells and len(run.cells) == 35


def test_replayed_replies_keep_their_time(tmp_path: Path) -> None:
    run_experience(CONFIG, make_setup(tmp_path), tmp_path, max_model_calls=50)
    reply = tmp_path / "experience" / "replies" / "easy_add--none--1" / "0.json"
    kept = json.loads(reply.read_text(encoding="utf-8"))
    kept["call"]["latency_seconds"] = 500.0
    reply.write_text(json.dumps(kept), encoding="utf-8")
    (tmp_path / "experience" / "cells" / "easy_add--none--1.json").unlink()

    run = run_experience(CONFIG, make_setup(tmp_path), tmp_path, max_model_calls=50)

    assert next(c for c in run.cells if c.task == "easy_add").runtime_seconds >= 500


def test_no_report_before_the_end_of_the_main_run(
    finished: tuple[Path, Model], tmp_path: Path
) -> None:
    work, _ = finished
    copy = tmp_path / "work"
    shutil.copytree(work, copy)
    task, rep, names = main_blocks(CONFIG, load_selection(work))[-1]
    (copy / "main" / "cells" / f"{task}--{names[0]}--{rep}.json").unlink()

    with pytest.raises(ValueError, match="1 blocks of the main run are open"):
        write_report(copy, tmp_path / "out", NOW, replicates=50)
    log_run(copy, {"phase": "main", "started_at": NOW.isoformat(), "commit": "abc"})
    write_report(copy, tmp_path / "out", NOW, replicates=50, ended_early=True)

    text = (tmp_path / "out" / "README.md").read_text(encoding="utf-8")
    assert f"`{task}`, Wiederholung {rep}: nicht gelaufen" in text
    assert "ohne aufgezeichnetes Ende" in text


def test_the_main_run_does_not_continue_on_another_memory(
    finished: tuple[Path, Model], tmp_path: Path
) -> None:
    work, _ = finished
    shutil.copytree(work, tmp_path / "work")
    copy = tmp_path / "work"
    memory = load_memory(copy).model_copy(update={"entries": (), "vectors": ()})
    memory.save(copy / "memory.json")
    (copy / "frozen.json").write_text(json.dumps({"memory_hash": memory.content_hash}))

    with pytest.raises(ValueError, match="other settings"):
        run_main(CONFIG, make_setup(copy), copy, max_model_calls=1)


def test_blocks_are_in_random_order_with_all_five_conditions() -> None:
    selection_reps = {f"t{i}": 2 for i in range(20)}
    selection = load_selection_of(selection_reps)

    blocks = main_blocks(CONFIG, selection)

    assert sorted((t, r) for t, r, _ in blocks) == sorted(
        (t, r) for t in selection_reps for r in (1, 2)
    )
    assert [(t, r) for t, r, _ in blocks] != sorted((t, r) for t, r, _ in blocks)
    assert all(sorted(names) == sorted(CONDITION_NAMES) for _, _, names in blocks)
    assert len({tuple(names) for _, _, names in blocks}) > 10
    assert blocks == main_blocks(CONFIG, selection)


def load_selection_of(reps: dict[str, int]):  # type: ignore[no-untyped-def]
    from mathlab.benchmarks.failed_proofs_experiment import Selection

    return Selection(excluded={}, compared_by_text=0, hits={}, reps=reps, reason=None)


def test_selection_takes_partly_solved_tasks_first_and_needs_enough() -> None:
    config = CONFIG.model_copy(update={"max_tasks": 3, "attempts_per_condition": 9})
    hits = {"a": 1, "b": 2, "c": 0, "d": 0, "e": 3}

    reps, reason = select(config, hits)

    assert reason is None and {"a", "b"} < set(reps) and "e" not in reps
    assert list(reps.values()) == [3, 3, 3]
    assert select(config, {"a": 3, "b": 0}) == (
        {},
        "only 1 tasks with a failed sample, at least 2 needed",
    )


UNREADABLE = """theorem odd_test {P S : \u2115 \u2192 \u2115}
    (hP : P = fun n => (Nat.digits 10 n).prod)
    (hS : S = fun n => (Nat.digits 10 n).sum)
    (N : \u2115)
    (hN : N = P N + S N)
    : (Nat.digits 10 N).headI = (9)"""


def test_a_statement_the_memory_cannot_compare_leaves_the_test_pool(tmp_path: Path) -> None:
    setup = make_setup(tmp_path)
    targets = {**setup.targets, "odd_test": confirm_source(UNREADABLE, "test", NOW)}
    setup = replace(setup, targets=targets, test_pool=(*TEST, "odd_test"))

    kept, excluded, _ = comparable(CONFIG, setup)

    assert "odd_test" not in kept
    assert excluded["odd_test"] == "the memory cannot compare this statement"


def test_a_trial_limits_the_test_tasks_by_the_seed(tmp_path: Path) -> None:
    setup = make_setup(tmp_path)
    limited = CONFIG.model_copy(update={"test_tasks": 2})

    kept, excluded, _ = comparable(limited, setup)

    assert len(kept) + len(excluded) == 2
    assert (kept, excluded) == comparable(limited, setup)[:2]
    assert ExperimentConfig().test_tasks is None


def test_the_conditions_are_the_five_of_the_plan() -> None:
    assert [c.name for c in DEFAULT_CONDITIONS] == list(CONDITION_NAMES)
    assert ExperimentConfig().model == "claude-haiku-5-5"
    with pytest.raises(ValueError, match="conditions must be"):
        ExperimentConfig(conditions=DEFAULT_CONDITIONS[:4])


def test_the_counting_rule_is_local_and_the_same_for_all() -> None:
    assert (count_tokens(""), count_tokens("abcd"), count_tokens("abcde")) == (0, 1, 2)
    assert count_tokens("\u2115\u2115") == 2


def cell(task: str, condition: str, rep: int, solved: bool, tokens: int = 10) -> Cell:
    first = (
        Proposal(proof=GOOD, accepted=True)
        if solved
        else Proposal(proof=WRONG, accepted=False, failure_class="UNKNOWN", message="error: no")
    )
    return Cell(
        key=f"{task}--{condition}--{rep}",
        task=task,
        condition=condition,
        rep=rep,
        solved=solved,
        calls=(CallRecord(counted_prompt=tokens, input_tokens=1, output_tokens=0, seconds=1),),
        proposals=(first,),
        runtime_seconds=2,
        lean_seconds=1,
        lean_limit_hits=0,
        finished_at=NOW,
    )


def test_differences_are_paired_by_task_and_blocks_must_be_complete() -> None:
    cells = [
        cell(f"t{i}", name, 1, solved=name == "both" or i % 2 == 0)
        for i in range(12)
        for name in CONDITION_NAMES
    ]
    extra = cell("t0", "both", 2, solved=False)

    result = evaluate([*cells, extra], frozenset(), seed=1, replicates=500)

    assert result.blocks == 12
    rate = result.estimates["Lösungsquote"]
    assert (rate["both"].value, rate["successes"].value) == (1.0, 0.5)
    primary = result.differences["Lösungsquote"][PRIMARY]
    assert primary.value == 0.5 and 0 < primary.low < 0.5 < primary.high
    assert result.supported and result.p_values[PRIMARY] < 0.05
    # Equal tasks in two conditions differ by exactly nothing in every draw.
    same = result.differences["Lösungsquote"]["successes", "none"]
    assert (same.value, same.low, same.high) == (0, 0, 0)


def test_without_any_proof_compute_per_proof_is_unbounded() -> None:
    cells = [cell("t", name, 1, solved=name != "none") for name in CONDITION_NAMES]

    result = evaluate(cells, frozenset(), seed=1, replicates=50)

    assert result.estimates["Tokens je Beweis"]["none"].value == math.inf
    assert result.differences["Tokens je Beweis"]["none", "resample"].high == math.inf
    assert math.isnan(result.estimates["Correct Recovery Rate"]["both"].value)


def test_a_dead_end_repeats_across_memory_despite_names_and_numbers() -> None:
    from mathlab.knowledge.experience_memory import dead_end_signature

    known = dead_end_signature("by simp [foo]", "error: unknown identifier 'Nat.foo' at 12")
    again = dead_end_signature("by simp", "error: unknown identifier 'Nat.bar' at 7")
    cells = [cell("t", name, 1, solved=False) for name in CONDITION_NAMES]

    assert known == again
    repeated = evaluate(
        cells, frozenset({dead_end_signature(WRONG, "error: no")}), seed=1, replicates=20
    )
    assert repeated.estimates["Wiederholte Sackgassen"]["none"].value == 1


def test_holm_and_the_permutation_test() -> None:
    adjusted = holm({("a", "b"): 0.01, ("c", "d"): 0.04, ("e", "f"): 0.03})

    assert adjusted == {("a", "b"): 0.03, ("e", "f"): 0.06, ("c", "d"): 0.06}
    assert permutation_p([0.0] * 10, seed=1, replicates=100) == 1
    assert permutation_p([1.0] * 12, seed=1, replicates=2000) < 0.01


def test_the_command_line_needs_a_limit_and_writes_the_report(
    finished: tuple[Path, Model], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    work, _ = finished

    with pytest.raises(SystemExit):
        main(["main", "--image", "x", "--cli-version", "1", "--work", str(work)])
    assert "--max-model-calls" in capsys.readouterr().err
    assert main(["report", "--work", str(work), "--output", str(tmp_path)]) == 0
    assert (tmp_path / "README.md").exists()
