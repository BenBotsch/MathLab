"""Pilot that chooses the model of the experiment on failed proofs (ARCH §20 A; F-25.13).

The plan (``docs/reference/experiment-failed-proofs.md``) needs a model that solves enough tasks
only some of the time: where a model always or never succeeds, a memory cannot show an effect.
Every model gets three independent proposals for each of 40 random tasks of the miniF2F subset
``valid``, without portfolio, feedback, knowledge graph or memory.

``run_pilot`` stores every finished sample, so a stopped run continues where it ended. The number
of model calls is limited over all runs of a work directory, failed calls included.

A proposal Lean rejects, or cannot check within its limits twice in a row, is a failed proposal.
A model or checker that does not answer is a technical failure: the sample is repeated at most
twice and then left out. The model's reply is stored before the check, so a repeated check costs no
second call. A rate limit, an overloaded machine or another model, CLI or Lean image ends the run.

``TASKS_FILE`` holds the drawn tasks. They are locked for the later phases:
``experience_candidates`` returns the ``valid`` tasks without them.

``python -m mathlab.benchmarks.failed_proofs_pilot run`` runs the pilot against the Lean image and
the Claude CLI, ``report`` writes the report from the stored samples.
"""

import argparse
import json
import random
import sqlite3
import statistics
import threading
import time
import traceback
from collections import Counter
from collections.abc import Awaitable, Callable, Iterator, Mapping, Sequence
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from contextlib import contextmanager
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from typing import Protocol as TypingProtocol
from uuid import uuid4

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field

from mathlab.agents.tactic_generator import PROMPT_VERSION, SYSTEM_PROMPT, TacticGenerator
from mathlab.benchmarks.ablations import BrokenRunError, CallLimitError, used_calls
from mathlab.benchmarks.benchmark_metrics import SampleOutcome
from mathlab.benchmarks.external_benchmarks import ExternalBenchmark, ExternalTask, load_external
from mathlab.benchmarks.golden_suite import confirm_source
from mathlab.benchmarks.strategy_comparison import execute
from mathlab.core.attempt_protocol import AttemptBudget
from mathlab.core.contracts import (
    EngineInfo,
    EngineTimeoutError,
    EngineUnavailableError,
    RequestContext,
    VerificationEngine,
    VerifyRequest,
    VerifyResponse,
)
from mathlab.core.status import AgentStatus
from mathlab.core.target import ConfirmedStatement
from mathlab.model_adapter import ModelAdapter, ModelCall, ModelRateLimitedError, ModelRequest
from mathlab.orchestrator import Agent
from mathlab.problems.golden import REPO_ROOT

BENCHMARK = "minif2f"
SUBSET = "valid"
TASK_COUNT = 40
SAMPLES = 3
DRAW_SEED = 20261229
MODELS = ("claude-sonnet-5-6", "claude-haiku-5-5")
"""The candidates of ADR-0021."""
MAX_MODEL_CALLS = len(MODELS) * TASK_COUNT * SAMPLES
"""What ADR-0021 allows."""
MAX_REPEATS = 2
"""Repeats of a sample after a technical failure."""
MAX_FAILURES_IN_A_ROW = 3
"""Technical failures in a row that end the run instead of spending further calls."""
SOLVE_RATE_RANGE = (0.1, 0.9)
"""Outside of it the plan is revised."""
REPORT_DIR = REPO_ROOT / "benchmarks" / "reports" / "failed-proofs-pilot-m6"
TASKS_FILE = REPORT_DIR / "tasks.json"
LEAN_TIMEOUT_SECONDS = 900.0
"""Time for one check. An accepted proof starts four containers, about 100 s on an idle machine. The
usual 300 s would reject good proofs more often than bad ones on a busy one."""
BUDGET = AttemptBudget(model_calls=1, tokens=None, runtime_seconds=3600)
"""Enough for one model call and two Lean checks at their limit with a control check each."""
CONTROL_LIMIT_SECONDS = 90.0
"""Longest time a trivial check may take. Idle it takes about 25 s; on a busy machine a good proof
can run into the time limit."""
LIMIT_MESSAGE = "error: lean exceeded its sandbox limits twice"
MAX_ERROR_TEXT = 300


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class PilotTasks(_Model):
    """The drawn tasks, versioned with the report."""

    benchmark: str
    version: int
    subset: str
    seed: int
    tasks: tuple[str, ...] = Field(min_length=1)

    @property
    def digest(self) -> str:
        return "sha256:" + sha256("\n".join(self.tasks).encode()).hexdigest()


def draw_tasks(
    benchmark: ExternalBenchmark, count: int = TASK_COUNT, seed: int = DRAW_SEED
) -> PilotTasks:
    """``count`` random compiling tasks of ``SUBSET``; the same for the same seed."""
    pool = sorted(t.id for t in benchmark.compatible() if t.subset == SUBSET)
    return PilotTasks(
        benchmark=benchmark.name,
        version=benchmark.version,
        subset=SUBSET,
        seed=seed,
        tasks=tuple(random.Random(seed).sample(pool, count)),
    )


def load_tasks(path: Path = TASKS_FILE) -> PilotTasks:
    return PilotTasks.model_validate_json(path.read_bytes())


def experience_candidates(
    benchmark: ExternalBenchmark, pilot: PilotTasks
) -> tuple[ExternalTask, ...]:
    """The compiling ``valid`` tasks the experience run may use: all but those of the pilot."""
    locked = set(pilot.tasks)
    return tuple(t for t in benchmark.compatible() if t.subset == SUBSET and t.id not in locked)


class Cell(_Model):
    """One finished sample: one proposal of ``model`` for ``task`` and Lean's verdict."""

    model: str
    task: str
    sample: int = Field(ge=1)
    solved: bool
    failure_class: str | None
    """Class of the rejection; ``None`` if solved."""
    error: str | None
    """First Lean error, shortened; ``None`` if solved."""
    proof: str
    input_tokens: int | None
    output_tokens: int | None
    model_seconds: float
    lean_seconds: float
    lean_cpu_seconds: float | None
    """``None`` if the verdict came from the cache or both checks ran into a limit."""
    lean_limit_hits: int
    """Checks that ran into the time or memory limit."""
    finished_at: AwareDatetime

    @property
    def key(self) -> str:
        return cell_key(self.model, self.task, self.sample)


def cell_key(model: str, task: str, sample: int) -> str:
    return f"{model}--{task}--{sample}"


class EnvironmentChangedError(RuntimeError):
    """Another model, CLI version or Lean image than the run started with."""


class OverloadedError(RuntimeError):
    """The machine is too busy for Lean's time limit to say anything about a proof."""


STOPPING = (CallLimitError, ModelRateLimitedError, EnvironmentChangedError, OverloadedError)
"""End the run without counting a failure of the sample."""


class Ledger:
    """Counts model calls of all threads and runs in a file, before each call is made."""

    def __init__(self, path: Path, limit: int) -> None:
        self._path = path
        self._limit = limit
        self._lock = threading.Lock()

    def take(self) -> None:
        with self._lock:
            used = used_calls(self._path)
            if used >= self._limit:
                raise CallLimitError(f"{used} model calls used, limit {self._limit}")
            self._path.write_text(str(used + 1), encoding="utf-8")


class _RecordingModel:
    """Counts the call and stores its reply in ``path``; a stored reply is used without a call.

    The error is kept because the orchestrator only reports a crash.
    """

    def __init__(self, model: ModelAdapter, ledger: Ledger, path: Path) -> None:
        self._model = model
        self._ledger = ledger
        self._path = path
        self.call: ModelCall | None = None
        self.error: Exception | None = None

    @property
    def info(self) -> EngineInfo:
        return self._model.info

    async def complete(self, request: ModelRequest, ctx: RequestContext) -> ModelCall:
        if self._path.exists():
            self.call = ModelCall.model_validate_json(self._path.read_bytes())
            return self.call
        try:
            self._ledger.take()
            call = await self._model.complete(request, ctx)
            if call.model_version != request.config.model:
                raise EnvironmentChangedError(
                    f"{call.model_version} answered instead of {request.config.model}"
                )
        except Exception as error:
            self.error = error
            raise
        write_atomic(self._path, call.model_dump_json())
        self.call = call
        return call


class Checking(TypingProtocol):
    """What ``RecordingChecker`` takes from the setup of a run."""

    @property
    def checker(self) -> VerificationEngine: ...

    @property
    def monotonic(self) -> Callable[[], float]: ...

    @property
    def control(self) -> Callable[[], Awaitable[float]]: ...


class RecordingChecker:
    """Measures the checks and turns a proof Lean cannot check into a rejected one.

    A busy machine can push a good proof over the time limit. So a trivial check must pass in
    time first, then the proof gets a second try.
    """

    def __init__(self, setup: Checking) -> None:
        self._checker = setup.checker
        self._monotonic = setup.monotonic
        self._control = setup.control
        self.overload: OverloadedError | None = None
        self.seconds = 0.0
        """Time of the checks of the proof, without the control checks."""
        self.cpu_seconds: float | None = None
        self.limit_hits = 0

    @property
    def info(self) -> EngineInfo:
        return self._checker.info

    async def verify(self, request: VerifyRequest, ctx: RequestContext) -> VerifyResponse:
        ctx = replace(ctx, timeout_seconds=LEAN_TIMEOUT_SECONDS)
        while self.limit_hits < 2:
            began = self._monotonic()
            try:
                response = await self._checker.verify(request, ctx)
            except EngineTimeoutError:
                self.limit_hits += 1
            else:
                self.cpu_seconds = response.cpu_seconds
                return response
            finally:
                self.seconds += self._monotonic() - began
            try:
                await require_idle(self._control)
            except OverloadedError as error:
                self.overload = error
                raise
        return self._rejection(LIMIT_MESSAGE)

    def _rejection(self, message: str) -> VerifyResponse:
        return VerifyResponse(
            checker=self.info.name,
            checker_version=self.info.version,
            valid_steps=0,
            invalid_steps=1,
            unresolved_goals=0,
            messages=(message,),
        )


async def _no_control() -> float:
    return 0.0


async def require_idle(control: Callable[[], Awaitable[float]]) -> None:
    """Raises ``OverloadedError`` if a trivial check fails to pass in time."""
    try:
        seconds = await control()
    except EngineTimeoutError as error:
        raise OverloadedError(f"a trivial check failed: {error}") from error
    if seconds > CONTROL_LIMIT_SECONDS:
        raise OverloadedError(
            f"a trivial check took {seconds:.0f} s, at most {CONTROL_LIMIT_SECONDS:.0f} s allowed"
        )


CONTROL_SOURCE = "theorem mathlab_pilot_control : 1 + 1 = 2"
"""Trivial theorem of the control check. Its name must be free in Mathlib."""


async def control_seconds(image: str, now: datetime) -> float:
    """Seconds the check of ``CONTROL_SOURCE`` takes, without the cache: a fresh container.

    Raises:
        OverloadedError: Lean rejects the trivial proof.
    """
    from mathlab.engines.lean_check import LeanChecker

    trivial = confirm_source(CONTROL_SOURCE, "pilot", now)
    began = time.monotonic()
    response = await LeanChecker(image, targets={trivial.id: trivial}.get).verify(
        VerifyRequest(
            statement_id=trivial.id,
            statement_hash=trivial.statement_hash,
            lean_code=trivial.lean_code,
            proof_code="by rfl",
        ),
        RequestContext(trace_id=uuid4(), idempotency_key=str(uuid4()), timeout_seconds=300),
    )
    if response.valid_steps != 1:
        raise OverloadedError(f"the control proof failed: {response.messages}")
    return time.monotonic() - began


@dataclass(frozen=True)
class Setup:
    """Everything a sample needs; the caller decides model, checker and archive."""

    targets: Mapping[str, ConfirmedStatement]
    model: Callable[[], ModelAdapter]
    checker: VerificationEngine
    verification: Callable[[], Agent]
    fingerprint: Mapping[str, str] = field(default_factory=dict)
    """Settings the samples depend on, e.g. CLI version and ID of the Lean image."""
    guard: Callable[[], None] = lambda: None
    """Raises ``EnvironmentChangedError`` if the environment no longer fits ``fingerprint``."""
    control: Callable[[], Awaitable[float]] = _no_control
    """Seconds a trivial Lean check takes right now."""
    clock: Callable[[], datetime] = lambda: datetime.now(UTC)
    monotonic: Callable[[], float] = time.monotonic


def run_cell(
    model_name: str, task: str, sample: int, setup: Setup, ledger: Ledger, replies: Path
) -> Cell:
    """One independent proposal for ``task`` and its check.

    Raises:
        CallLimitError: No model call is left.
        ModelRateLimitedError: The subscription is at its limit.
        EnvironmentChangedError: Another model answered or the environment changed.
        OverloadedError: Lean hit its limits while even a trivial check was slow.
        BrokenRunError: Any other failure of model or checker.
    """
    setup.guard()
    target = setup.targets[task]
    key = cell_key(model_name, task, sample)
    model = _RecordingModel(setup.model(), ledger, replies / f"{key}.json")
    checker = RecordingChecker(setup)
    agent = TacticGenerator(model, checker, model_name=model_name, max_proposals=1)
    result, events = execute(
        agent, target, setup.verification(), BUDGET, key, uuid4(), setup.clock, setup.monotonic
    )
    for error in (model.error, checker.overload):
        if isinstance(error, STOPPING):
            raise error
    for event in events:
        if (
            event.type == "agent.status.changed"
            and event.payload["status"] == AgentStatus.FAILED.value
        ):
            raise BrokenRunError(str(event.payload.get("reason")))
    if model.call is None or result.outcome is SampleOutcome.CENSORED:
        raise BrokenRunError("the run ended without a verdict")
    proof = next(str(e.payload["tactic"]) for e in events if e.type == "proof.step.proposed")
    rejected = [str(e.payload["message"]) for e in events if e.type == "proof.step.rejected"]
    solved = result.outcome is SampleOutcome.SOLVED
    return Cell(
        model=model_name,
        task=task,
        sample=sample,
        solved=solved,
        failure_class=None if solved or not result.failure_class else result.failure_class.value,
        error=None if solved or not rejected else _first_error(rejected[-1]),
        proof=proof,
        input_tokens=model.call.input_tokens,
        output_tokens=model.call.output_tokens,
        model_seconds=model.call.latency_seconds,
        lean_seconds=checker.seconds,
        lean_cpu_seconds=checker.cpu_seconds,
        lean_limit_hits=checker.limit_hits,
        finished_at=setup.clock(),
    )


def _first_error(message: str) -> str:
    start = max(message.find("error:"), 0)
    return message[start : start + MAX_ERROR_TEXT]


class PilotRun(_Model):
    """What the work directory holds after a run."""

    cells: tuple[Cell, ...]
    dropped: tuple[str, ...]
    """Samples left out after ``MAX_REPEATS`` repeats."""
    technical_failures: int
    stopped: str | None
    """Why samples are still missing, ``None`` if the pilot is complete."""


def write_atomic(path: Path, text: str) -> None:
    partial = path.with_name(path.name + ".partial")
    partial.write_text(text, encoding="utf-8", newline="\n")
    partial.replace(path)


def _check_settings(
    work: Path, models: Sequence[str], pilot: PilotTasks, samples: int, setup: Setup
) -> None:
    """Stored samples are only continued under the settings that made them."""
    current = json.dumps(
        {
            "models": list(models),
            "tasks": pilot.digest,
            "samples": samples,
            "budget": BUDGET.model_dump(mode="json"),
            "lean_timeout_seconds": LEAN_TIMEOUT_SECONDS,
            "prompt": [PROMPT_VERSION, sha256(SYSTEM_PROMPT.encode()).hexdigest()],
            "fingerprint": dict(setup.fingerprint),
        },
        sort_keys=True,
    )
    path = work / "settings.json"
    if not path.exists():
        write_atomic(path, current)
    elif path.read_text(encoding="utf-8") != current:
        used = used_calls(work / "model_calls.txt")
        raise ValueError(
            f"{work} holds samples of other settings. A new work directory counts from zero, so "
            f"lower the limit there by the {used} model calls used here"
        )


@contextmanager
def only_run(work: Path) -> Iterator[None]:
    """Keeps a second process out of ``work``; the system frees the lock if the process dies."""
    lock = sqlite3.connect(work / "lock.sqlite", timeout=0, isolation_level=None)
    try:
        try:
            lock.execute("BEGIN EXCLUSIVE")
        except sqlite3.OperationalError as error:
            raise ValueError(f"another run uses {work}") from error
        yield
    finally:
        lock.close()


def _failures(work: Path) -> dict[str, list[str]]:
    path = work / "failures.json"
    found: dict[str, list[str]] = (
        json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    )
    return found


def stored(work: Path) -> tuple[Cell, ...]:
    paths = sorted((work / "cells").glob("*.json"))
    return tuple(Cell.model_validate_json(p.read_bytes()) for p in paths)


def run_pilot(
    models: Sequence[str],
    pilot: PilotTasks,
    setup: Setup,
    work: Path,
    *,
    samples: int = SAMPLES,
    max_model_calls: int = MAX_MODEL_CALLS,
    workers: int = 1,
    progress: Callable[[Cell], None] = lambda cell: None,
) -> PilotRun:
    """Run the missing samples; a stop keeps the finished ones and says why it stopped.

    The models take turns, so a change in the load of the machine meets them alike.

    Raises:
        ValueError: ``work`` holds samples of other settings or another run uses it.
    """
    work.mkdir(parents=True, exist_ok=True)
    with only_run(work):
        return _run_missing(models, pilot, setup, work, samples, max_model_calls, workers, progress)


def work_off[J, C: BaseModel](
    todo: list[J],
    key_of: Callable[[J], str],
    run_one: Callable[[J], C],
    cells: Path,
    failures_file: Path,
    failures: dict[str, list[str]],
    workers: int,
    progress: Callable[[C], None],
    skip: Callable[[J], bool] = lambda item: False,
    retry_now: bool = False,
) -> str | None:
    """Run ``todo`` in order and store every result; returns why the run stopped, if it did.

    A broken item is repeated at most ``MAX_REPEATS`` times and recorded in ``failures``.
    ``skip`` is asked right before an item would start.
    """
    todo = todo[::-1]  # taken from the end
    in_a_row = 0
    stop: str | None = None
    running: dict[Future[C], J] = {}
    with ThreadPoolExecutor(workers) as executor:
        while running or (todo and stop is None):
            while todo and stop is None and len(running) < workers:
                item = todo.pop()
                if not skip(item):
                    running[executor.submit(run_one, item)] = item
            if not running:
                continue
            for future in wait(running, return_when=FIRST_COMPLETED).done:
                item = running.pop(future)
                key = key_of(item)
                try:
                    cell = future.result()
                except STOPPING as error:
                    stop = f"{type(error).__name__}: {error}"
                except BrokenRunError as error:
                    failures.setdefault(key, []).append(str(error))
                    write_atomic(failures_file, json.dumps(failures, indent=1))
                    in_a_row += 1
                    if len(failures[key]) <= MAX_REPEATS:
                        # At the end of the list means next, at its start means last.
                        todo.insert(len(todo) if retry_now else 0, item)
                    if in_a_row >= MAX_FAILURES_IN_A_ROW:
                        stop = f"{in_a_row} technical failures in a row, last: {error}"
                except Exception as error:  # the other workers still finish and are stored
                    traceback.print_exception(error)
                    stop = f"unexpected {type(error).__name__}: {error}"
                else:
                    in_a_row = 0
                    write_atomic(cells / f"{key}.json", cell.model_dump_json())
                    progress(cell)
    return stop


def _run_missing(
    models: Sequence[str],
    pilot: PilotTasks,
    setup: Setup,
    work: Path,
    samples: int,
    max_model_calls: int,
    workers: int,
    progress: Callable[[Cell], None],
) -> PilotRun:
    directory = work / "cells"
    replies = work / "replies"
    for folder in (directory, replies):
        folder.mkdir(parents=True, exist_ok=True)
    _check_settings(work, models, pilot, samples, setup)
    ledger = Ledger(work / "model_calls.txt", max_model_calls)
    failures = _failures(work)
    done = {cell.key for cell in stored(work)}
    todo = [
        (model, task, sample)
        for sample in range(1, samples + 1)
        for task in pilot.tasks
        for model in models
        if cell_key(model, task, sample) not in done
        and len(failures.get(cell_key(model, task, sample), ())) <= MAX_REPEATS
    ]
    stop = work_off(
        todo,
        lambda item: cell_key(*item),
        lambda item: run_cell(*item, setup, ledger, replies),
        directory,
        work / "failures.json",
        failures,
        workers,
        progress,
    )
    return PilotRun(
        cells=stored(work),
        dropped=tuple(sorted(k for k, found in failures.items() if len(found) > MAX_REPEATS)),
        technical_failures=sum(len(found) for found in failures.values()),
        stopped=stop,
    )


class ModelResult(_Model):
    """One model on the tasks every model finished."""

    model: str
    hits: dict[str, int]
    """Solved proposals per task."""
    samples: int
    input_tokens: int
    output_tokens: int
    calls_without_tokens: int
    model_seconds: tuple[float, ...]
    lean_seconds: tuple[float, ...]
    """Without verdicts from the cache."""
    lean_cpu_seconds: tuple[float, ...]
    """Also without proofs rejected at the limit, whose CPU time is unknown."""
    repeated_proofs: int
    """Proposals that equal an earlier one of this model for the same task."""
    lean_limit_rejections: int
    failure_classes: dict[str, int]

    @property
    def solved(self) -> int:
        return sum(self.hits.values())

    @property
    def proposals(self) -> int:
        return self.samples * len(self.hits)

    @property
    def solve_rate(self) -> float:
        return self.solved / self.proposals if self.proposals else 0.0

    @property
    def partly_solved(self) -> int:
        """Tasks solved in some but not all proposals, what the plan chooses by."""
        return sum(0 < n < self.samples for n in self.hits.values())

    @property
    def tokens(self) -> int:
        return self.input_tokens + self.output_tokens


def evaluate(cells: Sequence[Cell], models: Sequence[str], samples: int) -> list[ModelResult]:
    """The results per model on the tasks with all samples of all models."""
    counts = Counter((c.model, c.task) for c in cells)
    tasks = sorted({c.task for c in cells})
    complete = [t for t in tasks if all(counts[m, t] == samples for m in models)]
    results = []
    for model in models:
        group = [c for c in cells if c.model == model and c.task in complete]
        results.append(
            ModelResult(
                model=model,
                hits={t: sum(c.solved for c in group if c.task == t) for t in complete},
                samples=samples,
                input_tokens=sum(c.input_tokens or 0 for c in group),
                output_tokens=sum(c.output_tokens or 0 for c in group),
                calls_without_tokens=sum(
                    c.input_tokens is None or c.output_tokens is None for c in group
                ),
                model_seconds=tuple(c.model_seconds for c in group),
                lean_seconds=tuple(
                    c.lean_seconds
                    for c in group
                    if c.lean_cpu_seconds is not None or c.lean_limit_hits
                ),
                lean_cpu_seconds=tuple(
                    c.lean_cpu_seconds for c in group if c.lean_cpu_seconds is not None
                ),
                repeated_proofs=len(group) - len({(c.task, c.proof) for c in group}),
                lean_limit_rejections=sum(
                    not c.solved and c.error is not None and c.error.startswith(LIMIT_MESSAGE)
                    for c in group
                ),
                failure_classes=dict(
                    sorted(
                        Counter(c.failure_class or "NONE" for c in group if not c.solved).items()
                    )
                ),
            )
        )
    return results


class Choice(_Model):
    """The rule of the plan applied to the results."""

    model: str
    tied: bool
    """Whether the tokens decided."""
    plan_holds: bool
    """Whether the solve rate of the chosen model is within ``SOLVE_RATE_RANGE``."""


def choose(results: Sequence[ModelResult]) -> Choice:
    """Most partly solved tasks wins, on a tie fewer tokens.

    Raises:
        ValueError: No task has all samples of all models.
    """
    if not results or not results[0].hits:
        raise ValueError("no task is complete")
    most = max(r.partly_solved for r in results)
    best = [r for r in results if r.partly_solved == most]
    winner = min(best, key=lambda r: r.tokens)
    low, high = SOLVE_RATE_RANGE
    return Choice(
        model=winner.model, tied=len(best) > 1, plan_holds=low <= winner.solve_rate <= high
    )


class RunRecord(_Model):
    """One start of the pilot, for the protocol."""

    started_at: AwareDatetime
    finished_at: AwareDatetime
    commit: str
    workers: int
    stopped: str | None


class Protocol(_Model):
    """What the report states besides the results."""

    models: tuple[str, ...]
    samples: int
    pilot: PilotTasks
    fingerprint: dict[str, str]
    model_calls: int
    technical_failures: int
    dropped: tuple[str, ...]
    incomplete: dict[str, int]
    """Tasks with missing samples and how many they have; no result counts them."""
    runs: tuple[RunRecord, ...]


def _share(part: int, whole: int) -> str:
    return f"{part} von {whole} ({100 * part / whole:.0f} %)" if whole else "0 von 0"


def _number(value: float) -> str:
    return f"{value:,.0f}".replace(",", ".")


def _seconds(values: Sequence[float]) -> str:
    if not values:
        return "—"
    text = f"{statistics.median(values):.1f} / {statistics.fmean(values):.1f}"
    return text.replace(".", ",")


def markdown(results: Sequence[ModelResult], protocol: Protocol, created: datetime) -> str:
    """The pilot as a Markdown report (German prose, as all documentation)."""
    choice = choose(results)
    chosen = next(r for r in results if r.model == choice.model)
    pilot = protocol.pilot
    complete = len(results[0].hits)
    planned = len(protocol.models) * len(pilot.tasks) * protocol.samples
    wanted = len(protocol.models) * protocol.samples
    low, high = (f"{100 * limit:.0f} %" for limit in SOLVE_RATE_RANGE)
    if choice.plan_holds:
        rate = f"liegt zwischen {low} und {high}. Der Plan bleibt in diesem Punkt bestehen."
    else:
        rate = f"liegt außerhalb von {low} bis {high}. Der Plan wird überarbeitet."
    why = (
        "Die Zahl der teilweise gelösten Aufgaben ist gleich, entschieden haben die Tokens."
        if choice.tied
        else "Es hat die meisten Aufgaben, die nur ein Teil der Vorschläge löst."
    )
    lines = [
        "# Pilot zur Modellwahl für Beitrag A",
        "",
        f"Erzeugt am {created:%Y-%m-%d} mit "
        "`python -m mathlab.benchmarks.failed_proofs_pilot report` (F-25.13). "
        "Frage und Auswahlregel stehen im "
        "[Versuchsplan](../../../docs/reference/experiment-failed-proofs.md#aufgaben).",
        "",
        "## Ergebnis",
        "",
        f"Nach der Regel des Plans trägt `{choice.model}` den Versuch. {why} "
        f"Es löst {_share(chosen.solved, chosen.proposals)} der Vorschläge. Das {rate}",
        "",
        f"Grundlage sind {_share(complete, len(pilot.tasks))} der gezogenen Aufgaben, für die "
        f"jedes Modell alle {protocol.samples} Vorschläge abgegeben hat. Alle Zahlen der Tabellen "
        "beziehen sich nur auf sie.",
        *(
            [
                "",
                "Wegen fehlender Vorschläge entfallen für beide Modelle: "
                + ", ".join(f"`{t}` ({n} von {wanted})" for t, n in protocol.incomplete.items())
                + ". In Klammern steht, wie viele Vorschläge beider Modelle zusammen vorliegen.",
            ]
            if protocol.incomplete
            else []
        ),
        "",
        "| | " + " | ".join(f"`{r.model}`" for r in results) + " |",
        "| --- |" + " --- |" * len(results),
    ]
    rows: list[tuple[str, Callable[[ModelResult], str]]] = [
        ("Gelöste Vorschläge", lambda r: _share(r.solved, r.proposals)),
        ("Aufgaben, teilweise gelöst", lambda r: str(r.partly_solved)),
        ("Aufgaben, immer gelöst", lambda r: str(sum(n == r.samples for n in r.hits.values()))),
        ("Aufgaben, nie gelöst", lambda r: str(sum(n == 0 for n in r.hits.values()))),
        ("Eingabetokens", lambda r: _number(r.input_tokens)),
        ("Ausgabetokens", lambda r: _number(r.output_tokens)),
        ("Aufrufe ohne Tokenangabe", lambda r: str(r.calls_without_tokens)),
        ("Modellaufruf, Median / Mittel (s)", lambda r: _seconds(r.model_seconds)),
        ("Lean-Prüfung, Median / Mittel (s)", lambda r: _seconds(r.lean_seconds)),
        ("Lean-CPU-Zeit, Median / Mittel (s)", lambda r: _seconds(r.lean_cpu_seconds)),
        ("Wiederholte Beweise", lambda r: str(r.repeated_proofs)),
        ("Zweimal am Limit von Lean", lambda r: str(r.lean_limit_rejections)),
    ]
    lines += [f"| {name} | " + " | ".join(value(r) for r in results) + " |" for name, value in rows]
    lines += [
        "",
        "Die Eingabetokens enthalten den Vorspann der Claude-CLI, dessen Länge schwankt. "
        "Die Laufzeiten hängen von der Last des Rechners ab. Die CPU-Zeit ist davon weniger "
        "betroffen. Prüfungen aus dem Cache fehlen in beiden Zeilen zu Lean, in der zur CPU-Zeit "
        "auch Vorschläge, die zweimal am Limit scheiterten. Ein wiederholter "
        "Beweis gleicht Zeichen für Zeichen einem früheren desselben Modells zur selben Aufgabe.",
        "",
        "## Ablehnungen nach Fehlerklasse",
        "",
        "| Fehlerklasse | " + " | ".join(f"`{r.model}`" for r in results) + " |",
        "| --- |" + " --- |" * len(results),
    ]
    for name in sorted({n for r in results for n in r.failure_classes}):
        lines.append(
            f"| `{name}` | "
            + " | ".join(str(r.failure_classes.get(name, 0)) for r in results)
            + " |"
        )
    lines += [
        "",
        "## Treffer je Aufgabe",
        "",
        f"Gelöste Vorschläge von {protocol.samples}.",
        "",
        "| Aufgabe | " + " | ".join(f"`{r.model}`" for r in results) + " |",
        "| --- |" + " --- |" * len(results),
    ]
    lines += [
        f"| `{task}` | " + " | ".join(str(r.hits[task]) for r in results) + " |"
        for task in results[0].hits
    ]
    lines += [
        "",
        "## Protokoll",
        "",
        f"- Aufgaben: {len(pilot.tasks)} zufällig aus `{pilot.benchmark}` v{pilot.version}, Teil "
        f"`{pilot.subset}`, Startwert {pilot.seed}, Hash `{pilot.digest}`. Die Liste steht in "
        "[tasks.json](tasks.json) und ist für den Erfahrungslauf gesperrt.",
        f"- Je Aufgabe und Modell {protocol.samples} unabhängige Vorschläge, ohne feste Taktiken, "
        "Rückmeldung, Wissensgraph und Gedächtnis, Modus `BLIND_REDISCOVERY`.",
        f"- Modellaufrufe: {protocol.model_calls} für {planned} geplante Vorschläge, "
        f"{protocol.technical_failures} technische Fehler, {len(protocol.dropped)} entfallene "
        "Vorschläge" + (f" ({', '.join(protocol.dropped)})" if protocol.dropped else "") + ".",
        f"- Budget je Vorschlag: ein Modellaufruf, {LEAN_TIMEOUT_SECONDS:.0f} s je Lean-Prüfung.",
        f"- Prompt: `{PROMPT_VERSION}`, Hash des Systemprompts "
        f"`sha256:{sha256(SYSTEM_PROMPT.encode()).hexdigest()}`.",
        *(f"- {name}: `{value}`" for name, value in protocol.fingerprint.items()),
        "- Läufe:",
        *(
            f"  - {r.started_at:%Y-%m-%d %H:%M} bis {r.finished_at:%Y-%m-%d %H:%M} UTC, "
            f"Commit `{r.commit}`, {r.workers} gleichzeitig, "
            + ("vollständig" if r.stopped is None else f"beendet: {r.stopped}")
            for r in protocol.runs
        ),
        "- Jeder Vorschlag mit Beweistext, Urteil, erster Fehlermeldung, Tokens und Zeiten steht "
        "in [cells.json](cells.json).",
        "",
        "Als gelöst zählt nur ein Beweis, den Lean bestätigt hat. Überschreitet eine Prüfung die "
        "Grenzen von Lean, folgt eine Kontrollprüfung mit einem trivialen Beweis. Dauert auch die "
        f"länger als {CONTROL_LIMIT_SECONDS:.0f} s, stoppt der Lauf wegen Überlast. Sonst läuft "
        "die Prüfung ein zweites Mal, danach gilt der Vorschlag als abgelehnt. "
        "Die Aufgaben sind seit Jahren öffentlich und können den Modellen aus dem Training "
        "bekannt sein.",
        "",
        "## Prompt",
        "",
        "Das Modell erhält diesen Systemprompt und dazu die formale Aussage:",
        "",
        "```text",
        SYSTEM_PROMPT.strip(),
        "```",
        "",
    ]
    return "\n".join(lines)


def write_report(work: Path, output: Path, protocol: Protocol, created: datetime) -> None:
    """``README.md`` and ``cells.json`` from the samples stored in ``work``."""
    cells = stored(work)
    text = markdown(evaluate(cells, protocol.models, protocol.samples), protocol, created)
    output.mkdir(parents=True, exist_ok=True)
    rows = [c.model_dump(mode="json") for c in cells]
    write_atomic(output / "cells.json", json.dumps(rows, indent=1, ensure_ascii=False) + "\n")
    write_atomic(output / "README.md", text)


def _runs(work: Path) -> tuple[RunRecord, ...]:
    path = work / "runs.jsonl"
    if not path.exists():
        return ()
    return tuple(
        RunRecord.model_validate_json(line)
        for line in path.read_text(encoding="utf-8").splitlines()
    )


def protocol_of(work: Path, pilot: PilotTasks) -> Protocol:
    """The protocol of the runs in ``work``.

    Raises:
        ValueError: ``work`` ran other tasks than ``pilot``.
    """
    settings = json.loads((work / "settings.json").read_text(encoding="utf-8"))
    if settings["tasks"] != pilot.digest:
        raise ValueError(f"{work} ran other tasks")
    failures = _failures(work)
    counts = Counter(c.task for c in stored(work))
    wanted = len(settings["models"]) * settings["samples"]
    return Protocol(
        models=tuple(settings["models"]),
        samples=settings["samples"],
        pilot=pilot,
        fingerprint=settings["fingerprint"],
        model_calls=used_calls(work / "model_calls.txt"),
        technical_failures=sum(len(found) for found in failures.values()),
        dropped=tuple(sorted(k for k, found in failures.items() if len(found) > MAX_REPEATS)),
        incomplete={t: counts[t] for t in pilot.tasks if counts[t] < wanted},
        runs=_runs(work),
    )


def _run(args: argparse.Namespace) -> int:  # pragma: no cover - needs the Lean image and the CLI
    import asyncio
    import subprocess

    from mathlab.agents.verification_agent import VerificationAgent
    from mathlab.engines.lean_check import TOOLCHAIN, LeanChecker
    from mathlab.engines.verification_archive import docker_image_id
    from mathlab.engines.verification_cache import CachedChecker, Dependencies, VerificationCache
    from mathlab.model_adapter import ClaudeCliAdapter
    from mathlab.storage.artifacts import FileSystemArtifactStore

    pilot = load_tasks()
    benchmark = load_external(BENCHMARK)
    if draw_tasks(benchmark, len(pilot.tasks), pilot.seed) != pilot:
        raise ValueError(f"{TASKS_FILE} is not the draw of its seed")
    image_id = docker_image_id(args.image)
    if image_id is None:
        raise ValueError(f"no Lean image {args.image}")

    def adapter() -> ModelAdapter:
        # A retry inside the adapter would be a model call the ledger does not see.
        return ClaudeCliAdapter(args.cli_version, executable=args.cli_executable, max_retries=0)

    def guard() -> None:
        found = docker_image_id(args.image)
        if found is not None and found != image_id:
            raise EnvironmentChangedError(f"the Lean image changed to {found}")
        try:
            asyncio.run(
                ClaudeCliAdapter(args.cli_version, executable=args.cli_executable).check_version()
            )
        except EngineUnavailableError as error:
            raise EnvironmentChangedError(str(error)) from error

    now = datetime.now(UTC)
    sources = {t.id: t.source for t in benchmark.tasks}
    targets = {t: confirm_source(sources[t], "minif2f-v1", now) for t in pilot.tasks}
    confirmed = {target.id: target for target in targets.values()}
    store = FileSystemArtifactStore(args.work / "artifacts")

    async def control() -> float:
        return await control_seconds(args.image, now)

    checker = CachedChecker(
        LeanChecker(args.image, targets=confirmed.get),
        store,
        VerificationCache(args.work / "cache"),
        Dependencies(toolchain=TOOLCHAIN, packages={}),
    )
    setup = Setup(
        targets=targets,
        model=adapter,
        checker=checker,
        verification=lambda: VerificationAgent(
            checker, store, timeout_seconds=LEAN_TIMEOUT_SECONDS
        ),
        fingerprint={
            "Claude-CLI": args.cli_version,
            "Lean": TOOLCHAIN,
            "Lean-Image": image_id,
        },
        guard=guard,
        control=control,
    )
    asyncio.run(require_idle(control))
    # "-dirty" marks a run of code the commit does not contain.
    commit = subprocess.run(
        ["git", "describe", "--always", "--exclude=*", "--dirty"],
        cwd=REPO_ROOT, capture_output=True, text=True, check=True,
    ).stdout.strip()  # fmt: skip
    run = run_pilot(
        MODELS, pilot, setup, args.work,
        max_model_calls=args.max_model_calls, workers=args.workers,
        progress=lambda c: print(
            f"{c.key}: {'solved' if c.solved else c.failure_class}, "
            f"model {c.model_seconds:.0f} s, lean {c.lean_seconds:.0f} s",
            flush=True,
        ),
    )  # fmt: skip
    record = RunRecord(
        started_at=now,
        finished_at=datetime.now(UTC),
        commit=commit,
        workers=args.workers,
        stopped=run.stopped,
    )
    with (args.work / "runs.jsonl").open("a", encoding="utf-8") as log:
        log.write(record.model_dump_json() + "\n")
    print(f"{len(run.cells)} samples, {used_calls(args.work / 'model_calls.txt')} model calls")
    if run.stopped is not None:
        print(f"stopped: {run.stopped}")
    return 0 if run.stopped is None else 1


def main(argv: Sequence[str] | None = None) -> int:
    from mathlab.model_adapter import CLAUDE_CLI

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("draw", help="draw the tasks once, before the first run")
    run = commands.add_parser("run", help="run the missing samples")
    run.add_argument("--image", required=True, help="Lean image, e.g. mathlab-lean:latest")
    run.add_argument("--cli-version", required=True)
    run.add_argument("--cli-executable", default=CLAUDE_CLI)
    run.add_argument("--workers", type=int, default=2)
    run.add_argument("--max-model-calls", type=int, default=MAX_MODEL_CALLS)
    report = commands.add_parser("report", help="write the report from the stored samples")
    report.add_argument("--output", type=Path, default=REPORT_DIR)
    for command in (run, report):
        command.add_argument("--work", type=Path, required=True, help="samples, archive, cache")
    args = parser.parse_args(argv)
    if args.command == "draw":
        if TASKS_FILE.exists():
            raise SystemExit(f"{TASKS_FILE} exists, the tasks are drawn once")
        REPORT_DIR.mkdir(parents=True, exist_ok=True)
        drawn = draw_tasks(load_external(BENCHMARK))
        write_atomic(TASKS_FILE, drawn.model_dump_json(indent=1) + "\n")
        return 0
    if args.command == "run":  # pragma: no cover - needs the Lean image and the CLI
        return _run(args)
    write_report(args.work, args.output, protocol_of(args.work, load_tasks()), datetime.now(UTC))
    return 0


__all__ = [
    "MAX_MODEL_CALLS",
    "MODELS",
    "STOPPING",
    "TASKS_FILE",
    "Cell",
    "Checking",
    "Choice",
    "EnvironmentChangedError",
    "Ledger",
    "ModelResult",
    "OverloadedError",
    "PilotRun",
    "PilotTasks",
    "Protocol",
    "RecordingChecker",
    "RunRecord",
    "Setup",
    "choose",
    "draw_tasks",
    "evaluate",
    "experience_candidates",
    "load_tasks",
    "main",
    "markdown",
    "only_run",
    "protocol_of",
    "require_idle",
    "run_cell",
    "run_pilot",
    "stored",
    "work_off",
    "write_atomic",
    "write_report",
]

if __name__ == "__main__":
    raise SystemExit(main())
