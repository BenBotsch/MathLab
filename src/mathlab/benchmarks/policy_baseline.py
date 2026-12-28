"""A learned policy and its simple baselines on the golden suite (ARCH §19 Phase 4; F-12.02).

A policy orders the closing tactics of :data:`ACTIONS` for a target statement. The budget is a
number of Lean checks: a policy solves a task if one of its first ``checks`` tactics proves it.

* ``learned``: the tactic head of the supervised ranker (F-12.09) through ``LearnedPolicy``,
* ``frequency``: the same order for every statement, by how often a tactic closed a training task,
* ``random``: the expected value over all orders, computed from the outcomes instead of drawn.

``collect`` makes the training data from the validation subset of miniF2F. A screening with a small
heartbeat limit finds which tactics may close a task; it is no proof. Every hit is then run through
the Tactic Generator and the Verification Agent, so a training label only comes from
``proof.step.verified``. Tasks with the statement structure of a golden task are left out.
``collect --held-out`` adds the test subset of miniF2F and keeps it out of training (F-12.18).

``measure`` trains the model and runs every policy on the golden suite. The outcome of every tactic
on every task is checked first, in parallel; the runs of the policies then read the cache.

The policies come from recorded solutions, so every run is ``ASSISTED_REDISCOVERY`` and the
results must not be compared with those of a ``BLIND_REDISCOVERY`` run.
"""

import argparse
import asyncio
import json
import math
import os
import tempfile
import time
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field

from mathlab.agents.tactic_generator import TacticGenerator, accepted
from mathlab.attempt_recording import AttemptSpec
from mathlab.benchmarks.benchmark_metrics import Sample, SampleOutcome, report
from mathlab.benchmarks.external_benchmarks import ExternalTask, load_external
from mathlab.benchmarks.golden_suite import EventList, confirm_source, confirm_task
from mathlab.benchmarks.strategy_comparison import execute
from mathlab.core.attempt_protocol import AttemptBudget
from mathlab.core.contracts import RequestContext, VerificationEngine, VerifyRequest
from mathlab.core.entities import EvaluationRun
from mathlab.core.event import EventEnvelope
from mathlab.core.event_versions import current_version
from mathlab.core.lean_context import join_source, with_proof
from mathlab.core.run import OperatingMode
from mathlab.core.status import AgentStatus
from mathlab.core.target import ConfirmedStatement
from mathlab.datasets import MEDIA_TYPE, export_version
from mathlab.engines.lean_check import DEFAULT_LIMITS, LEAN_CHECK, SOURCE_NAME, TOOLCHAIN
from mathlab.engines.sandbox import SandboxLimits, SandboxResult, run_sandboxed
from mathlab.engines.verification_archive import docker_image_id
from mathlab.knowledge.knowledge_ingest import structure_of
from mathlab.learned_search import LearnedPolicy
from mathlab.model_adapter import FakeModelAdapter
from mathlab.orchestrator import Agent
from mathlab.problems.golden import GOLDEN_M1, REPO_ROOT, GoldenTask, load_golden
from mathlab.replay_buffer import Recipe, build_dataset, parse_examples
from mathlab.replay_marks import MARKED, replay_marks
from mathlab.storage.artifacts import ArtifactStore
from mathlab.storage.events import EventDraft
from mathlab.training import TACTIC_HEAD, Model, Stage, load_export, supervised_cases, train

BENCHMARK_ID = "golden-m1-policy"
DATASET_NAME = "policy-minif2f"
HELD_OUT_NAME = "policy-minif2f-heldout"
"""Dataset whose test split is the upstream test subset (F-12.18)."""
REPORT_DIR = REPO_ROOT / "benchmarks" / "reports" / "policy-baseline-m4"
MODE = OperatingMode.ASSISTED_REDISCOVERY
ACTIONS = tuple(
    f"by {tactic}"
    for tactic in (
        "rfl", "decide", "norm_num", "ring", "omega", "simp", "linarith", "nlinarith",
        "positivity", "aesop", "simp_all", "grind",
    )
)  # fmt: skip
"""General closing tactics without arguments, fixed before the first measurement."""
CHECKS = 3
"""Lean checks per task, fixed before the first measurement."""
SCREEN_HEARTBEATS = 20_000
"""A tenth of the Lean default: the screening may miss a slow proof but stays fast."""
SCREEN_LIMITS = DEFAULT_LIMITS.model_copy(update={"timeout_seconds": 60.0, "cpus": 1.0})
RUN_BUDGET = AttemptBudget(model_calls=0, tokens=None, runtime_seconds=1800)

type Order = Callable[[str], Sequence[str]]
"""The actions for a statement, the most promising first."""


class BrokenRunError(RuntimeError):
    """An agent crashed, so the run says nothing about the policy."""


# --- policies ---------------------------------------------------------------------------------


def frequency_order(cases: Iterable[tuple[str, str]], actions: Sequence[str] = ACTIONS) -> Order:
    """The non-contextual baseline: by successes in training, ties in the order of ``actions``."""
    counts = Counter(label for _, label in cases)
    ordered = tuple(sorted(actions, key=lambda action: -counts[action]))
    return lambda _: ordered


def learned_order(model: Model, mode: OperatingMode, actions: Sequence[str] = ACTIONS) -> Order:
    """The order of the learned policy; ties in the order of ``actions``.

    Raises:
        ValueError: In ``BLIND_REDISCOVERY`` or without a tactic head.
    """
    policy = LearnedPolicy(model, mode=mode)

    def order(statement: str) -> Sequence[str]:
        priors = policy(statement, actions)
        return [actions[i] for i in sorted(range(len(actions)), key=lambda i: -priors[i])]

    return order


def random_success(solving: int, actions: int, checks: int) -> float:
    """Chance that ``checks`` actions drawn without repetition contain a solving one."""
    return 1 - math.comb(actions - solving, checks) / math.comb(actions, checks)


# --- training data ----------------------------------------------------------------------------


def screen_source(task: ExternalTask, actions: Sequence[str] = ACTIONS) -> tuple[str, list[int]]:
    """A Lean file that tries every action, and the first line (from 1) of each trial."""
    return trial_file(
        [join_source(task.context, with_proof(task.lean_statement, action)) for action in actions]
    )


def trial_file(
    sources: Sequence[str], heartbeats: int = SCREEN_HEARTBEATS
) -> tuple[str, list[int]]:
    """A Lean file with every source in a namespace of its own, and the first line of each."""
    lines = ["import Mathlib", f"set_option maxHeartbeats {heartbeats}"]
    starts = []
    for index, source in enumerate(sources):
        starts.append(len(lines) + 1)
        lines += [f"namespace Trial{index}", *source.split("\n"), f"end Trial{index}"]
    return "\n".join(lines) + "\n", starts


def screened(
    result: SandboxResult, starts: Sequence[int], actions: Sequence[str] = ACTIONS
) -> tuple[str, ...] | None:
    """The actions without an error; ``None`` if Lean did not get through the file."""
    if result.timed_out or result.exit_code not in (0, 1):
        return None
    failed: set[int] = set()
    for line in result.stdout.splitlines():
        if not line.startswith("{"):
            continue
        message = json.loads(line)
        if message["severity"] != "error":
            continue
        trial = sum(start <= message["pos"]["line"] for start in starts) - 1
        if trial < 0:  # the import failed
            return None
        failed.add(trial)
    if (result.exit_code == 1) != bool(failed):
        return None
    return tuple(action for index, action in enumerate(actions) if index not in failed)


def screen(
    task: ExternalTask,
    image: str,
    actions: Sequence[str] = ACTIONS,
    limits: SandboxLimits = SCREEN_LIMITS,
) -> tuple[str, ...] | None:
    """Actions that may close ``task``. An unchecked hint, never a verification result."""
    return run_trials(*screen_source(task, actions), actions, image, limits)


def run_trials(
    source: str, starts: Sequence[int], labels: Sequence[str], image: str, limits: SandboxLimits
) -> tuple[str, ...] | None:
    """The labels of the trials in ``source`` that Lean accepts, see ``screened``."""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        (Path(folder) / SOURCE_NAME).write_text(source, encoding="utf-8", newline="\n")
        command = [LEAN_CHECK, "-j1", "--json", SOURCE_NAME]
        return screened(run_sandboxed(image, command, Path(folder), limits), starts, labels)


def _write_json(path: Path, value: object) -> None:
    """Replace ``path`` in one step, so an aborted run leaves no half-written file."""
    partial = path.with_name(path.name + ".tmp")
    partial.write_text(json.dumps(value, indent=1) + "\n", encoding="utf-8")
    os.replace(partial, path)


def bind_work(
    work: Path,
    image_id: str | None,
    actions: Sequence[str] = ACTIONS,
    heartbeats: int = SCREEN_HEARTBEATS,
) -> None:
    """Tie the work folder to the image and the settings its cached results depend on.

    Raises:
        ValueError: If the image is unknown or the folder was made with another setup.
    """
    if image_id is None:
        raise ValueError("the Lean image does not exist")
    setup = {
        "image_id": image_id,
        "actions": list(actions),
        "screen_heartbeats": heartbeats,
    }
    path = work / "setup.json"
    if not path.exists():
        work.mkdir(parents=True, exist_ok=True)
        _write_json(path, setup)
    elif json.loads(path.read_text(encoding="utf-8")) != setup:
        raise ValueError(f"{work} belongs to another image or other settings, use a new folder")


def screen_all(
    tasks: Sequence[ExternalTask],
    log: Path,
    screen_one: Callable[[ExternalTask], tuple[str, ...] | None],
    workers: int,
) -> dict[str, list[str] | None]:
    """Hits per task, saved in ``log`` after each one. Tasks without a result are tried again."""
    hits: dict[str, list[str] | None] = {}
    if log.exists():
        hits = json.loads(log.read_text(encoding="utf-8"))
    missing = [task for task in tasks if hits.get(task.id) is None]
    with ThreadPoolExecutor(workers) as executor:
        for task, found in zip(missing, executor.map(screen_one, missing), strict=True):
            hits[task.id] = None if found is None else list(found)
            _write_json(log, hits)
    return hits


def _structure(lean_code: str) -> str | None:
    try:
        return structure_of(lean_code)
    except ValueError:
        return None


def disjoint_from(
    tasks: Iterable[ExternalTask], golden: Iterable[GoldenTask]
) -> tuple[list[ExternalTask], list[str]]:
    """Tasks that share no statement structure with ``golden``, and the ids left out.

    A statement the fingerprint parser cannot read is kept: it cannot be compared. That holds for
    about half of miniF2F, so an overlap there would go unnoticed.
    """
    known = {_structure(task.lean_statement) for task in golden} - {None}
    kept, dropped = [], []
    for task in tasks:
        if _structure(task.lean_statement) in known:
            dropped.append(task.id)
        else:
            kept.append(task)
    return kept, dropped


def held_out_recipe(
    tasks: Iterable[ExternalTask], targets: Mapping[str, ConfirmedStatement]
) -> Recipe:
    """Every target of the upstream test subset goes to test, and nothing else is drawn.

    A validation task with the structure of a test task is named as well. The dataset would not
    connect them, as it compares whole sources and cannot read one with ``open`` lines. A statement
    the fingerprint parser cannot read is only recognised by its text.

    Raises:
        ValueError: If no task of the test subset has a target.
    """
    solved = [task for task in tasks if task.id in targets]
    held_out = {likeness(task) for task in solved if task.subset == "test"}
    if not held_out:
        raise ValueError("no task of the test subset can be held out")
    named = sorted(targets[task.id].problem_id for task in solved if likeness(task) in held_out)
    return Recipe(test_share=0, test_problems=tuple(named))


def likeness(task: ExternalTask) -> str:
    """Equal for statements that differ only in names; see ``held_out_recipe`` for the limits."""
    text = " ".join(task.lean_statement.replace(task.id, "", 1).split())
    return _structure(task.lean_statement) or text


def check_alive(events: Sequence[EventEnvelope]) -> None:
    for event in events:
        if (
            event.type == "agent.status.changed"
            and event.payload["status"] == AgentStatus.FAILED.value
        ):
            raise BrokenRunError(str(event.payload.get("reason")))


def _generator(checker: VerificationEngine, attempts: AttemptSpec | None = None) -> TacticGenerator:
    """A generator that only tries its candidates and never asks a model."""
    return TacticGenerator(
        FakeModelAdapter([]), checker, model_name="none", max_proposals=0, attempts=attempts
    )


def training_stream(
    title: str,
    target: ConfirmedStatement,
    action: str,
    checker: VerificationEngine,
    verifier: Agent,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> list[EventEnvelope]:
    """The events of one attempt that tries ``action``, marked for the replay buffer.

    Raises:
        BrokenRunError: If an agent crashed.
    """
    spec = AttemptSpec(problem_id=target.problem_id, budget=RUN_BUDGET)
    _, events = execute(
        _generator(checker, spec), target, verifier, RUN_BUDGET, title, uuid4(), clock,
        time.monotonic, mode=MODE, inputs={"candidates": [action]},
    )  # fmt: skip
    check_alive(events)
    run_id = events[0].run_id
    sink = EventList()

    def add(type_: str, payload: dict[str, object]) -> None:
        sink.append(
            EventDraft.model_validate(
                {
                    "event_id": uuid4(),
                    "timestamp": clock(),
                    "type": type_,
                    "schema_version": current_version(type_),
                    "run_id": run_id,
                    "trace_id": events[0].trace_id,
                    "payload": payload,
                }
            )
        )

    add(
        "run.created",
        {
            "problem_id": str(target.problem_id),
            "title": title,
            "mode": MODE.value,
            "max_model_calls": RUN_BUDGET.model_calls,
            "max_runtime_seconds": int(RUN_BUDGET.runtime_seconds),
            "statement_id": str(target.id),
            "statement_hash": target.statement_hash,
            "lean_code": target.lean_code,
        },
    )
    for event in events:
        sink.append(EventDraft.model_validate(event.model_dump(exclude={"sequence"})))
    for item in replay_marks(sink.events):
        add(MARKED, item.model_dump(mode="json"))
    return sink.events


# --- measurement ------------------------------------------------------------------------------


def outcomes(
    targets: Mapping[str, ConfirmedStatement],
    checker: VerificationEngine,
    pairs: Iterable[tuple[str, str]],
    workers: int,
) -> dict[str, tuple[str, ...]]:
    """The actions the trusted checker accepts per task, for the given ``(task, action)`` pairs.

    Raises:
        EngineTimeoutError: If a check reached its limits. That depends on the load of the machine
            and is no verdict, so it must not count as unsolved; repeat with fewer ``workers``.
    """

    def check(pair: tuple[str, str]) -> bool:
        target = targets[pair[0]]
        request = VerifyRequest(
            statement_id=target.id,
            statement_hash=target.statement_hash,
            lean_code=target.lean_code,
            proof_code=pair[1],
        )
        context = RequestContext(uuid4(), f"{pair[0]}:{pair[1]}", 300.0)
        return accepted(asyncio.run(checker.verify(request, context)))

    wanted = list(pairs)
    with ThreadPoolExecutor(workers) as pool:
        verdicts = list(pool.map(check, wanted))
    solving: dict[str, list[str]] = {task: [] for task, _ in wanted}
    for (task, action), ok in zip(wanted, verdicts, strict=True):
        if ok:
            solving[task].append(action)
    return {task: tuple(found) for task, found in solving.items()}


class PolicyResult(BaseModel):
    """One policy on the suite."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    policy: str
    evaluation_run: EvaluationRun
    first_solving: dict[str, int | None]
    """Place (from 1) of the first solving action per task; ``None`` if no action solves it."""
    solved: tuple[str, ...]
    """Tasks the Verification Agent recorded as verified within ``checks``."""

    def solved_at(self, checks: int) -> int:
        return sum(place is not None and place <= checks for place in self.first_solving.values())


class Measurement(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    created_at: datetime
    toolchain: str
    checks: int = Field(ge=1)
    actions: tuple[str, ...]
    solving: dict[str, tuple[str, ...]]
    """Actions the trusted checker accepted per golden task."""
    results: tuple[PolicyResult, ...]

    def random_at(self, checks: int) -> float:
        """Expected number of solved tasks of a random order."""
        return sum(
            random_success(len(found), len(self.actions), checks) for found in self.solving.values()
        )


def measure(
    policies: Mapping[str, Order],
    targets: Mapping[str, ConfirmedStatement],
    checker: VerificationEngine,
    verification: Callable[[], Agent],
    *,
    checks: int = CHECKS,
    actions: Sequence[str] = ACTIONS,
    workers: int = 1,
    configuration: Mapping[str, str] | None = None,
    clock: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> Measurement:
    """Run every policy on every target with the same number of Lean checks.

    Raises:
        BrokenRunError: If an agent crashed, or a run contradicts the outcomes checked before.
        ValueError: If ``checks`` exceeds the number of actions or an order is no permutation.
    """
    if not 1 <= checks <= len(actions):
        raise ValueError(f"checks must be between 1 and {len(actions)}")
    solving = outcomes(targets, checker, [(t, a) for t in targets for a in actions], workers)
    results = []
    for name, order in policies.items():
        samples: list[Sample] = []
        attempts: list[UUID] = []
        first: dict[str, int | None] = {}
        solved: list[str] = []
        for task, target in targets.items():
            ranked = list(order(target.lean_code))
            if sorted(ranked) != sorted(actions):
                raise ValueError(f"policy {name} does not order the given actions")
            places = [i for i, action in enumerate(ranked, 1) if action in solving[task]]
            first[task] = places[0] if places else None
            attempts.append(uuid4())
            sample, events = execute(
                _generator(checker), target, verification(), RUN_BUDGET, f"{name}-{task}",
                attempts[-1], clock, time.monotonic, mode=MODE,
                inputs={"candidates": list(ranked[:checks])},
            )  # fmt: skip
            check_alive(events)
            samples.append(sample)
            if sample.outcome is SampleOutcome.SOLVED:
                solved.append(task)
            if (sample.outcome is SampleOutcome.SOLVED) != (places != [] and places[0] <= checks):
                raise BrokenRunError(f"{name} on {task}: run and checked outcomes disagree")
        results.append(
            PolicyResult(
                policy=name,
                evaluation_run=EvaluationRun(
                    id=uuid4(),
                    version=1,
                    created_at=clock(),
                    benchmark_id=BENCHMARK_ID,
                    benchmark_version="v1",
                    attempt_ids=tuple(attempts),
                    configuration={
                        "policy": name,
                        "mode": MODE.value,
                        "lean_checks": checks,
                        "actions": list(actions),
                        "tasks": list(targets),
                        "checker": checker.info.model_dump(mode="json"),
                        **(configuration or {}),
                    },
                    metrics=report(samples).model_dump(mode="json"),
                ),
                first_solving=first,
                solved=tuple(solved),
            )
        )
    return Measurement(
        created_at=clock(),
        toolchain=TOOLCHAIN,
        checks=checks,
        actions=tuple(actions),
        solving=solving,
        results=tuple(results),
    )


def markdown(measurement: Measurement) -> str:
    """The tables of the report (German prose, as all documentation)."""
    m = measurement
    total = len(m.solving)
    budgets = sorted({1, 2, m.checks, 5, len(m.actions)} & set(range(1, len(m.actions) + 1)))
    head = " | ".join(f"{k} Prüfung{'en' if k > 1 else ''}" for k in budgets)
    lines = [
        f"Erzeugt am {m.created_at:%Y-%m-%d} mit `python -m mathlab.benchmarks.policy_baseline "
        f"measure` (F-12.02), {m.toolchain}.",
        "",
        f"Gelöste Aufgaben von {total} nach Zahl der Lean-Prüfungen je Aufgabe. Das festgelegte "
        f"Budget ist {m.checks}.",
        "",
        f"| Policy | {head} |",
        "| --- |" + " --- |" * len(budgets),
    ]
    for r in m.results:
        lines.append(f"| `{r.policy}` | " + " | ".join(str(r.solved_at(k)) for k in budgets) + " |")
    lines.append("| `random` (Erwartungswert) | ")
    lines[-1] += " | ".join(f"{m.random_at(k):.1f}".replace(".", ",") for k in budgets) + " |"
    lines += [
        "",
        "Platz der ersten lösenden Taktik je Aufgabe. Aufgaben ohne Zeile löst keine der "
        f"{len(m.actions)} Taktiken.",
        "",
        "| Aufgabe | " + " | ".join(f"`{r.policy}`" for r in m.results) + " | lösende Taktiken |",
        "| --- |" + " --- |" * (len(m.results) + 1),
    ]
    for task, found in m.solving.items():
        if found:
            places = " | ".join(str(r.first_solving[task]) for r in m.results)
            names = ", ".join(f"`{action.removeprefix('by ')}`" for action in found)
            lines.append(f"| {task} | {places} | {names} |")
    return "\n".join([*lines, ""])


# --- command line -----------------------------------------------------------------------------


def _checker(  # pragma: no cover - needs the Lean image
    image: str, work: Path, targets: Mapping[UUID, ConfirmedStatement]
) -> tuple[VerificationEngine, Callable[[], Agent], ArtifactStore]:
    from mathlab.agents.verification_agent import VerificationAgent
    from mathlab.engines.lean_check import LeanChecker
    from mathlab.engines.verification_cache import CachedChecker, Dependencies, VerificationCache
    from mathlab.storage.artifacts import FileSystemArtifactStore

    store = FileSystemArtifactStore(work / "artifacts")
    checker = CachedChecker(
        LeanChecker(image, targets=targets.get),
        store,
        VerificationCache(work / "cache"),
        Dependencies(toolchain=TOOLCHAIN, packages={}),
    )
    return checker, lambda: VerificationAgent(checker, store), store


def _collect(args: argparse.Namespace) -> None:  # pragma: no cover - needs the Lean image
    benchmark = load_external("minif2f")
    subsets = {"valid", "test"} if args.held_out else {"valid"}
    pool = [task for task in benchmark.compatible() if task.subset in subsets]
    tasks, dropped = disjoint_from(pool, load_golden(GOLDEN_M1).tasks)
    bind_work(args.work, docker_image_id(args.image))
    hits = screen_all(
        tasks, args.work / "screening.json", lambda t: screen(t, args.image), args.screen_workers
    )
    now = datetime.now(UTC)
    targets = {t.id: confirm_source(t.source, "minif2f-v1", now) for t in tasks if hits[t.id]}
    checker, verification, store = _checker(
        args.image, args.work, {s.id: s for s in targets.values()}
    )
    pairs = [(task, action) for task in targets for action in hits[task] or ()]
    confirmed = outcomes(targets, checker, pairs, args.workers)
    if args.held_out:  # no policy can solve a task without a verified action
        targets = {name: target for name, target in targets.items() if confirmed[name]}
        pairs = [pair for pair in pairs if pair[0] in targets]
    streams = {}
    for name, action in pairs:
        events = training_stream(name, targets[name], action, checker, verification())
        assert events[0].run_id is not None
        streams[events[0].run_id] = events
    recipe = held_out_recipe(tasks, targets) if args.held_out else Recipe(test_share=0.2)
    title = HELD_OUT_NAME if args.held_out else DATASET_NAME
    dataset = build_dataset(title, streams, recipe, store, now)
    store.put(dataset.content, MEDIA_TYPE)
    export_version(dataset.manifest, store, args.output)
    print(
        f"{len(pool)} tasks, {len(dropped)} left out {dropped}, "
        f"{sum(found is None for found in hits.values())} not screened, "
        f"{len(targets)} with a hit, {len(pairs)} hits, "
        f"{sum(len(found) for found in confirmed.values())} verified"
    )


def _measure(args: argparse.Namespace) -> None:  # pragma: no cover - needs the Lean image
    bind_work(args.work, docker_image_id(args.image))
    manifest, content = load_export(args.dataset)
    trained = train(
        Stage.SUPERVISED, manifest, content, code_commit=args.code_commit, seed=args.seed
    )
    test = set(manifest.split.test)
    cases = supervised_cases(
        (e for e in parse_examples(content) if e.task_id not in test), TACTIC_HEAD
    )
    now = datetime.now(UTC)
    targets = {task.id: confirm_task(task, now) for task in load_golden(GOLDEN_M1).tasks}
    checker, verification, _ = _checker(args.image, args.work, {s.id: s for s in targets.values()})
    result = measure(
        {
            "learned": learned_order(Model.model_validate_json(trained.model), MODE),
            "frequency": frequency_order(cases),
        },
        targets,
        checker,
        verification,
        workers=args.workers,
        configuration={"dataset": manifest.content, "model": trained.report.model},
    )
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "model.json").write_bytes(trained.model)
    for name, document in (("training.json", trained.report), ("report.json", result)):
        text = document.model_dump_json(indent=2) + "\n"
        (args.output / name).write_text(text, encoding="utf-8", newline="\n")
    (args.output / "table.md").write_text(markdown(result), encoding="utf-8", newline="\n")
    print(trained.report.model_dump_json(indent=1, include={"train_score", "test_score"}))


def main(argv: Sequence[str] | None = None) -> int:  # pragma: no cover - needs the Lean image
    """Collect the training data or measure the policies with the Lean image."""
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    sub = parser.add_subparsers(dest="command", required=True)
    collect = sub.add_parser("collect", help="verified tactics of miniF2F as a dataset folder")
    collect.add_argument("output", type=Path, help="folder that does not exist yet")
    collect.add_argument("--screen-workers", type=int, default=6)
    collect.add_argument(
        "--held-out", action="store_true", help="test on the miniF2F test subset, train on valid"
    )
    run = sub.add_parser("measure", help="train, run the golden suite and write the report")
    run.add_argument("dataset", type=Path, help="folder written by collect")
    run.add_argument("--output", type=Path, default=REPORT_DIR)
    run.add_argument("--code-commit", required=True)
    run.add_argument("--seed", type=int, default=0)
    for command in (collect, run):
        command.add_argument("--image", required=True, help="e.g. mathlab-lean:latest")
        command.add_argument("--work", type=Path, required=True, help="archive and cache")
        command.add_argument("--workers", type=int, default=4, help="Lean checks at a time")
    args = parser.parse_args(argv)
    (_collect if args.command == "collect" else _measure)(args)
    return 0


__all__ = [
    "ACTIONS",
    "CHECKS",
    "BrokenRunError",
    "Measurement",
    "PolicyResult",
    "bind_work",
    "check_alive",
    "disjoint_from",
    "frequency_order",
    "held_out_recipe",
    "learned_order",
    "likeness",
    "main",
    "markdown",
    "measure",
    "outcomes",
    "random_success",
    "run_trials",
    "screen_all",
    "screen_source",
    "screened",
    "training_stream",
    "trial_file",
]

if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
