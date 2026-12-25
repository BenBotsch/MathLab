"""The learned policy and its baselines on the golden suite (F-12.02)."""

import hashlib
import json
import re
from pathlib import Path
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest

from mathlab.benchmarks import policy_baseline
from mathlab.benchmarks.external_benchmarks import ExternalTask, load_external
from mathlab.benchmarks.golden_suite import confirm_source, confirm_task
from mathlab.benchmarks.policy_baseline import (
    ACTIONS,
    CHECKS,
    REPORT_DIR,
    SCREEN_LIMITS,
    BrokenRunError,
    Measurement,
    bind_work,
    disjoint_from,
    frequency_order,
    held_out_recipe,
    learned_order,
    markdown,
    measure,
    outcomes,
    random_success,
    screen,
    screen_all,
    screen_source,
    screened,
    training_stream,
)
from mathlab.core.agent_messages import AgentResultMessage
from mathlab.core.contracts import RequestContext, VerifyRequest, VerifyResponse
from mathlab.core.payloads.proof import ProofCompleted
from mathlab.core.run import OperatingMode
from mathlab.engines.sandbox import SandboxResult
from mathlab.orchestrator import AgentContext, AgentTask
from mathlab.problems.golden import load_golden
from mathlab.replay_buffer import Recipe, build_dataset, parse_examples
from mathlab.storage.artifacts import FileSystemArtifactStore
from mathlab.training import (
    TACTIC_HEAD,
    Hyperparameters,
    Model,
    Stage,
    TrainingReport,
    load_export,
    supervised_cases,
    train,
)
from test_ablations import Archiving, Broken
from test_tactic_generator import NOW, ScriptedVerifier

OPEN = OperatingMode.ASSISTED_REDISCOVERY
GOLDEN = {task.id: task for task in load_golden().tasks}
TARGETS = {name: confirm_task(GOLDEN[name], NOW) for name in ("g01", "g05")}
MINIF2F = load_external("minif2f")
RESULT = uuid4()
SMALL = ("by a", "by b", "by c")


class PerStatement(ScriptedVerifier):
    """Accepts exactly the listed ``(theorem name, proof)`` pairs."""

    def __init__(self, *pairs: tuple[str, str]) -> None:
        super().__init__("valid")
        self.pairs = set(pairs)

    async def verify(self, request: VerifyRequest, ctx: RequestContext) -> VerifyResponse:
        name = request.lean_code.split()[1]
        proof = "valid" if (name, request.proof_code) in self.pairs else "by wrong"
        return await super().verify(request.model_copy(update={"proof_code": proof}), ctx)


class Completing(Archiving):
    """Archives like ``Archiving`` and completes the attempt, as the Verification Agent does."""

    async def run(self, task: AgentTask, ctx: AgentContext) -> AgentResultMessage:
        message = await super().run(task, ctx)
        attempt = UUID(str(task.input["attempt_id"]))
        ctx.emit(
            "proof.completed", ProofCompleted(attempt_id=attempt, verification_result_id=RESULT)
        )
        return message


def sandbox(code: int | None, *lines: int, timed_out: bool = False) -> SandboxResult:
    messages = [{"severity": "error", "pos": {"line": line, "column": 0}} for line in lines]
    messages.append({"severity": "warning", "pos": {"line": 5, "column": 0}})
    text = "\n".join(["no message", *map(json.dumps, messages)])
    return SandboxResult(
        exit_code=code, stdout=text, stderr="", timed_out=timed_out, failure_class=None
    )


def test_the_frequency_baseline_ignores_the_statement_and_keeps_every_action() -> None:
    order = frequency_order([("x", "by c"), ("y", "by c"), ("y", "by b"), ("y", "other")], SMALL)

    assert order("x") == order("y") == ("by c", "by b", "by a")


def test_the_learned_policy_orders_by_statement_and_is_closed_in_blind_runs(
    tmp_path: Path,
) -> None:
    streams = {}
    store = FileSystemArtifactStore(tmp_path / "artifacts")
    for statement, action in (("theorem p : A + A", "by b"), ("theorem q : Z * Z", "by c")):
        target = confirm_source(statement, "test", NOW)
        events = training_stream(
            "t", target, action, ScriptedVerifier(action), Completing(store, {"t": target})
        )
        assert events[0].run_id is not None
        streams[events[0].run_id] = events
    data = build_dataset("policy", streams, Recipe(test_share=0.0), store, NOW)

    assert sorted(supervised_cases(parse_examples(data.content), TACTIC_HEAD)) == [
        ("theorem p : A + A", "by b"),
        ("theorem q : Z * Z", "by c"),
    ]
    model = Model.model_validate_json(
        train(
            Stage.SUPERVISED,
            data.manifest,
            data.content,
            code_commit="0" * 40,
            seed=0,
            hyperparameters=Hyperparameters(epochs=500),
        ).model
    )
    order = learned_order(model, OPEN, SMALL)
    assert order("theorem r : A + A")[0] == "by b"
    assert order("theorem r : Z * Z")[0] == "by c"
    assert sorted(order("theorem r : A")) == sorted(SMALL)
    with pytest.raises(ValueError, match="BLIND_REDISCOVERY"):
        learned_order(model, OperatingMode.BLIND_REDISCOVERY, SMALL)


def test_a_rejected_tactic_gives_no_training_label(tmp_path: Path) -> None:
    target = confirm_source("theorem p : A", "test", NOW)
    store = FileSystemArtifactStore(tmp_path)
    events = training_stream(
        "t", target, "by b", ScriptedVerifier("by a"), Completing(store, {"t": target})
    )
    assert events[0].run_id is not None
    data = build_dataset("policy", {events[0].run_id: events}, Recipe(test_share=0.0), store, NOW)

    assert supervised_cases(parse_examples(data.content), TACTIC_HEAD) == []


def test_random_success_is_the_share_of_orders() -> None:
    assert random_success(0, 12, 3) == 0
    assert random_success(1, 12, 3) == pytest.approx(3 / 12)
    assert random_success(2, 3, 2) == 1
    assert random_success(1, 12, 12) == 1


def test_screening_maps_errors_to_the_action_of_their_line() -> None:
    task = next(t for t in MINIF2F.compatible() if t.context)
    source, starts = screen_source(task, SMALL)
    lines = source.split("\n")

    assert [lines[start - 1] for start in starts] == [f"namespace Trial{i}" for i in range(3)]
    assert source.count(task.lean_statement) == source.count(task.context) == 3
    assert screened(sandbox(1, starts[0] + 1, starts[2] - 1), starts, SMALL) == ("by c",)
    assert screened(sandbox(0), starts, SMALL) == SMALL


@pytest.mark.parametrize(
    "result",
    [
        sandbox(None, timed_out=True),
        sandbox(134),  # Lean crashed
        sandbox(1),  # failed without an error message
        sandbox(0, 4),
        sandbox(1, 1),  # the import failed
    ],
)
def test_an_unfinished_screening_is_no_outcome(result: SandboxResult) -> None:
    assert screened(result, [3, 9, 15], SMALL) is None


def test_an_interrupted_screening_resumes_and_retries_tasks_without_a_result(
    tmp_path: Path,
) -> None:
    tasks = MINIF2F.compatible()[:3]
    log = tmp_path / "screening.json"
    log.write_text(json.dumps({tasks[0].id: ["by a"], tasks[1].id: None}), encoding="utf-8")
    seen = []

    def screen_one(task: ExternalTask) -> tuple[str, ...] | None:
        seen.append(task.id)
        return ("by b",) if task.id == tasks[1].id else None

    hits = screen_all(tasks, log, screen_one, 1)

    assert seen == [tasks[1].id, tasks[2].id]
    assert hits == {tasks[0].id: ["by a"], tasks[1].id: ["by b"], tasks[2].id: None}
    assert json.loads(log.read_text(encoding="utf-8")) == hits
    assert list(tmp_path.iterdir()) == [log]


def test_a_work_folder_serves_one_image_and_one_setup(tmp_path: Path) -> None:
    work = tmp_path / "work"
    bind_work(work, "sha256:1")
    bind_work(work, "sha256:1")
    with pytest.raises(ValueError, match="another image"):
        bind_work(work, "sha256:2")
    with pytest.raises(ValueError, match="does not exist"):
        bind_work(work, None)
    with pytest.raises(ValueError, match="other settings"):
        bind_work(work, "sha256:1", SMALL)


def test_screening_runs_the_file_in_the_sandbox(monkeypatch: pytest.MonkeyPatch) -> None:
    task = MINIF2F.compatible()[0]
    seen = SimpleNamespace(source="")

    def run(image: str, command: list[str], folder: Path, limits: object) -> SandboxResult:
        seen.source = (folder / command[-1]).read_text(encoding="utf-8")
        seen.limits = limits
        return sandbox(0)

    monkeypatch.setattr(policy_baseline, "run_sandboxed", run)

    assert screen(task, "image") == ACTIONS
    assert (seen.source, seen.limits) == (screen_source(task)[0], SCREEN_LIMITS)
    longer = SCREEN_LIMITS.model_copy(update={"timeout_seconds": 999.0})
    assert screen(task, "image", SMALL, longer) == SMALL
    assert (seen.source, seen.limits) == (screen_source(task, SMALL)[0], longer)


def test_tasks_with_the_structure_of_a_golden_task_are_left_out() -> None:
    task = MINIF2F.compatible()[0]
    renamed = re.sub(r"\bb\b", "y", re.sub(r"\ba\b", "x", GOLDEN["g02"].lean_statement))
    twin = SimpleNamespace(id="twin", lean_statement=renamed)
    unreadable = SimpleNamespace(id="unreadable", lean_statement="no theorem")

    kept, dropped = disjoint_from([task, twin, unreadable], load_golden().tasks)  # type: ignore[list-item]

    assert [t.id for t in kept] == [task.id, "unreadable"]
    assert dropped == ["twin"]


def test_the_upstream_test_subset_is_held_out_with_its_relatives(tmp_path: Path) -> None:
    def task(name: str, subset: str, statement: str) -> ExternalTask:
        code = f"theorem {name} {statement}"
        return MINIF2F.tasks[0].model_copy(
            update={"id": name, "subset": subset, "lean_statement": code, "context": "open Nat"}
        )

    tasks = [
        task("t1", "test", "(a b : Nat) : a + b = b + a"),
        task("v1", "valid", "(x y : Nat) : x + y = y + x"),  # the same up to names
        task("v2", "valid", "(a : Nat) : a * 1 = a"),
        task("t2", "test", "(a : Nat) : a = a"),  # no target, as nothing solved it
    ]
    targets = {t.id: confirm_source(t.source, "test", NOW) for t in tasks if t.id != "t2"}
    store = FileSystemArtifactStore(tmp_path)
    streams = {}
    for name, target in targets.items():
        events = training_stream(
            name, target, "by a", ScriptedVerifier("by a"), Completing(store, targets)
        )
        assert events[0].run_id is not None
        streams[events[0].run_id] = events

    recipe = held_out_recipe(tasks, targets)
    split = build_dataset("held-out", streams, recipe, store, NOW).manifest.split

    ids = {name: f"{t.problem_id}/{t.statement_hash}" for name, t in targets.items()}
    related = tuple(sorted(targets[name].problem_id for name in ("t1", "v1")))
    assert recipe == Recipe(test_share=0, test_problems=related)
    assert (set(split.test), set(split.train)) == ({ids["t1"], ids["v1"]}, {ids["v2"]})
    with pytest.raises(ValueError, match="held out"):
        held_out_recipe(tasks[1:], targets)


def run_measure(tmp_path: Path, checker: ScriptedVerifier, checks: int = 2) -> Measurement:
    store = FileSystemArtifactStore(tmp_path)
    return measure(
        {
            "learned": lambda code: SMALL if "g01" in code else SMALL[::-1],
            "frequency": lambda _: SMALL,
        },
        TARGETS,
        checker,
        lambda: Archiving(store, TARGETS),
        checks=checks,
        actions=SMALL,
        workers=2,
        clock=lambda: NOW,
    )


def test_policies_share_the_budget_and_count_only_verified_tasks(tmp_path: Path) -> None:
    result = run_measure(tmp_path, PerStatement(("g01", "by b"), ("g05", "by c")))
    learned, frequency = result.results

    assert result.solving == {"g01": ("by b",), "g05": ("by c",)}
    assert learned.first_solving == {"g01": 2, "g05": 1}
    assert frequency.first_solving == {"g01": 2, "g05": 3}
    assert (learned.solved, frequency.solved) == (("g01", "g05"), ("g01",))
    assert [frequency.solved_at(k) for k in (1, 2, 3)] == [0, 1, 2]
    assert result.random_at(2) == pytest.approx(4 / 3)
    for r in result.results:
        assert r.evaluation_run.configuration["lean_checks"] == 2
        assert r.evaluation_run.configuration["mode"] == "ASSISTED_REDISCOVERY"
        assert r.evaluation_run.metrics["solved_problems"] == len(r.solved)
    text = markdown(result)
    assert "| `frequency` | 0 | 1 | 2 |" in text
    assert "| `random` (Erwartungswert) | 0,7 | 1,3 | 2,0 |" in text
    assert "| g05 | 1 | 3 | `c` |" in text


def test_a_broken_checker_is_no_measurement(tmp_path: Path) -> None:
    with pytest.raises(RuntimeError, match="no Lean"):
        run_measure(tmp_path, Broken())
    with pytest.raises(BrokenRunError):
        training_stream(
            "t",
            TARGETS["g01"],
            "by a",
            Broken(),
            Archiving(FileSystemArtifactStore(tmp_path), TARGETS),
        )


def test_a_run_that_contradicts_the_checked_outcomes_is_refused(tmp_path: Path) -> None:
    checker = PerStatement(("g01", "by a"))
    solving = outcomes(TARGETS, checker, [("g01", "by a")], 1)
    assert solving == {"g01": ("by a",)}

    class Forgetful(PerStatement):
        calls = 0

        async def verify(self, request: VerifyRequest, ctx: RequestContext) -> VerifyResponse:
            self.calls += 1
            if self.calls > len(TARGETS) * len(SMALL):
                self.pairs = set()
            return await super().verify(request, ctx)

    with pytest.raises(BrokenRunError, match="disagree"):
        run_measure(tmp_path, Forgetful(("g01", "by a")))


def test_budget_and_orders_are_checked(tmp_path: Path) -> None:
    for checks in (0, 4):
        with pytest.raises(ValueError, match="between 1 and 3"):
            run_measure(tmp_path, ScriptedVerifier(), checks)
    with pytest.raises(ValueError, match="does not order"):
        measure(
            {"short": lambda _: SMALL[:2]},
            TARGETS,
            ScriptedVerifier(),
            lambda: Archiving(FileSystemArtifactStore(tmp_path), TARGETS),
            checks=1,
            actions=SMALL,
        )


def test_the_committed_report_follows_from_its_dataset_and_model() -> None:
    result = Measurement.model_validate_json((REPORT_DIR / "report.json").read_bytes())
    manifest, content = load_export(REPORT_DIR / "dataset")
    trained = (REPORT_DIR / "model.json").read_bytes()
    digest = f"sha256:{hashlib.sha256(trained).hexdigest()}"
    training = TrainingReport.model_validate_json((REPORT_DIR / "training.json").read_bytes())
    assert (training.model, training.run.content) == (digest, manifest.content)
    for r in result.results:
        assert r.evaluation_run.configuration["model"] == digest
        assert r.evaluation_run.configuration["dataset"] == manifest.content
    model = Model.model_validate_json(trained)
    held_out = set(manifest.split.test)
    cases = supervised_cases(
        (e for e in parse_examples(content) if e.task_id not in held_out), TACTIC_HEAD
    )
    orders = {"learned": learned_order(model, OPEN), "frequency": frequency_order(cases)}

    assert (result.checks, result.actions) == (CHECKS, ACTIONS)
    assert set(result.solving) == set(GOLDEN)
    assert {r.policy for r in result.results} == set(orders)
    for r in result.results:
        for task, found in result.solving.items():
            ranked = orders[r.policy](GOLDEN[task].lean_statement)
            places = [i for i, action in enumerate(ranked, 1) if action in found]
            assert r.first_solving[task] == (places[0] if places else None)
        assert r.solved_at(CHECKS) == len(r.solved)
    assert (REPORT_DIR / "table.md").read_text(encoding="utf-8") == markdown(result)
