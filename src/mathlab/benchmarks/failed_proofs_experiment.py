"""Runner of the experiment on failed proofs, contribution A (ARCH §20 A; F-25.12).

The plan is ``docs/reference/experiment-failed-proofs.md``. Three phases, each started on its own,
each resumable and limited in model calls:

1. ``run_experience`` works 120 ``valid`` tasks under ``none`` and freezes the experience
   memory.
2. ``run_preselect`` samples the ``test`` tasks three times each, selects those the model does
   not solve for certain and derives the token budget and call cap of the main run from their
   samples (ADR-0023).
3. ``run_main`` runs the five conditions in randomly ordered blocks of one task and repetition.

Every accepted proof is checked a second time by the Verification Agent. A proof that passed
once and not again is a technical failure of the attempt, not a failed proof; on a busy machine
the run stops instead.

The main run checks without the verification cache. Portfolio, knowledge graph and the stop by
failure class are off in every phase. Which proposals a condition may build on is configuration
(``ExperimentConfig.conditions``). ``failed_proofs_analysis`` writes the report.

``python -m mathlab.benchmarks.failed_proofs_experiment <phase>`` runs against the Lean image, the
Claude CLI and Ollama. All three phases need a second approval of the user first (ADR-0021).
"""

import argparse
import asyncio
import json
import math
import random
import statistics
import threading
import time
from collections.abc import Awaitable, Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from hashlib import sha256
from pathlib import Path
from typing import Literal, Self
from uuid import uuid4

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from mathlab.agents.tactic_generator import (
    PROMPT_VERSION,
    SYSTEM_PROMPT,
    VERIFICATION_AGENT,
    TacticGenerator,
    TokenBudget,
)
from mathlab.benchmarks.ablations import BrokenRunError, used_calls
from mathlab.benchmarks.benchmark_metrics import SampleOutcome
from mathlab.benchmarks.failed_proofs_pilot import (
    LEAN_TIMEOUT_SECONDS,
    MAX_REPEATS,
    STOPPING,
    EnvironmentChangedError,
    Ledger,
    OverloadedError,
    RecordingChecker,
    only_run,
    require_idle,
    work_off,
    write_atomic,
)
from mathlab.benchmarks.strategy_comparison import execute
from mathlab.core.agent_messages import AgentResultMessage
from mathlab.core.attempt_protocol import AttemptBudget
from mathlab.core.contracts import (
    EngineInfo,
    RequestContext,
    VerificationEngine,
    VerifyRequest,
    VerifyResponse,
)
from mathlab.core.failures import classify
from mathlab.core.status import AgentStatus
from mathlab.core.target import ConfirmedStatement
from mathlab.knowledge.experience_memory import (
    Embedder,
    ExperienceEntry,
    ExperienceLimits,
    ExperienceRecall,
    FrozenMemory,
    comparison_keys,
    experience_from_events,
    freeze,
)
from mathlab.model_adapter import ModelAdapter, ModelCall, ModelRequest
from mathlab.orchestrator import Agent, AgentContext, AgentTask
from mathlab.permissions import AgentRole

CONDITION_NAMES = ("resample", "none", "successes", "failures", "both")
Phase = Literal["experience", "preselect", "main"]
COUNT_RULE = "utf8-bytes/4, rounded up, over system prompt and prompt"
MAX_MESSAGE = 2000


def count_tokens(text: str) -> int:
    """The counting rule of the token budget: the same for every condition and reproducible."""
    return math.ceil(len(text.encode("utf-8")) / 4)


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Condition(_Model):
    name: str
    feedback: bool
    """Whether a rejection goes into the next prompt."""
    successes: int = Field(ge=0)
    failures: int = Field(ge=0)
    """Entries of the experience memory the prompts show."""


DEFAULT_CONDITIONS = (
    Condition(name="resample", feedback=False, successes=0, failures=0),
    Condition(name="none", feedback=True, successes=0, failures=0),
    Condition(name="successes", feedback=True, successes=4, failures=0),
    Condition(name="failures", feedback=True, successes=0, failures=4),
    Condition(name="both", feedback=True, successes=2, failures=2),
)


class ExperimentConfig(_Model):
    """Everything the plan fixes; a run keeps the values it started with."""

    model: str = "claude-haiku-5-5"
    conditions: tuple[Condition, ...] = DEFAULT_CONDITIONS
    experience_tasks: int = Field(default=120, ge=1)
    experience_calls: int = Field(default=6, ge=1)
    budget_calls: int = Field(default=6, ge=1)
    """The token budget is this many times the median call on the selected tasks."""
    preselect_samples: int = Field(default=3, ge=2)
    test_tasks: int | None = Field(default=None, ge=1)
    """Random ``test`` tasks the preselection is limited to; ``None`` for all, as the plan says."""
    min_tasks: int = Field(default=60, ge=1)
    max_tasks: int = Field(default=150, ge=1)
    attempts_per_condition: int = Field(default=300, ge=1)
    call_cap: int = Field(default=10, ge=1)
    max_entry_chars: int = 800
    embedding_model: str = "qwen3-embedding:0.6b"
    seed: int = 20270102

    @model_validator(mode="after")
    def _five_conditions(self) -> Self:
        if sorted(c.name for c in self.conditions) != sorted(CONDITION_NAMES):
            raise ValueError(f"the conditions must be {', '.join(CONDITION_NAMES)}")
        return self

    def condition(self, name: str) -> Condition:
        return next(c for c in self.conditions if c.name == name)


@dataclass(frozen=True)
class Setup:
    """Model, checker, embedder and tasks; the caller decides what is behind them."""

    targets: Mapping[str, ConfirmedStatement]
    experience_pool: tuple[str, ...]
    """The ``valid`` tasks the experience run may draw from, without those of the pilot."""
    test_pool: tuple[str, ...]
    model: Callable[[], ModelAdapter]
    checker: VerificationEngine
    """Without a cache: runtime and Lean time must not depend on the order."""
    verification: Callable[[], Agent]
    embedder: Embedder
    fingerprint: Mapping[str, str] = field(default_factory=dict)
    guard: Callable[[], None] = lambda: None
    control: Callable[[], Awaitable[float]] | None = None
    clock: Callable[[], datetime] = lambda: datetime.now(UTC)
    monotonic: Callable[[], float] = time.monotonic


class CallRecord(_Model):
    counted_prompt: int
    input_tokens: int | None
    output_tokens: int
    seconds: float


class Proposal(_Model):
    proof: str
    accepted: bool
    failure_class: str | None = None
    message: str | None = None
    """What the checker answered, cut to ``MAX_MESSAGE``; ``None`` if accepted."""


class Shown(_Model):
    entry_id: str
    kind: str
    similarity: float
    text: str


class Cell(_Model):
    """One attempt: a task under a condition in one repetition."""

    key: str
    task: str
    condition: str
    rep: int
    solved: bool
    calls: tuple[CallRecord, ...]
    """Every model call, also one whose proposal did not fit into the budget."""
    proposals: tuple[Proposal, ...]
    runtime_seconds: float
    lean_seconds: float
    lean_limit_hits: int
    shown: tuple[Shown, ...] = ()
    entries: tuple[ExperienceEntry, ...] = ()
    """What the attempt adds to the memory; only in the experience run."""
    finished_at: AwareDatetime

    @property
    def tokens(self) -> int:
        """Consumption by the counting rule."""
        return sum(c.counted_prompt + c.output_tokens for c in self.calls)


class Budget(_Model):
    tokens: int
    cap: int
    """Model calls per attempt of the main run."""
    call_tokens: int
    """Median consumption of one preselection sample on the selected tasks."""


class Selection(_Model):
    excluded: dict[str, str]
    """Test tasks left out, with the reason."""
    compared_by_text: int
    """Test statements the fingerprint parser cannot read."""
    hits: dict[str, int]
    reps: dict[str, int]
    """Selected task to repetitions; empty if the main run does not take place."""
    reason: str | None


class PhaseRun(_Model):
    cells: tuple[Cell, ...]
    dropped: tuple[str, ...]
    technical_failures: int
    stopped: str | None


@dataclass(frozen=True)
class _Job:
    task: str
    condition: Condition
    rep: int
    max_calls: int
    token_limit: int | None = None

    @property
    def key(self) -> str:
        return f"{self.task}--{self.condition.name}--{self.rep}"

    @property
    def block(self) -> str:
        return f"{self.task}--{self.rep}"


class _ReplayModel:
    """Stores every reply before its check; a repeated attempt asks no model for a known prompt."""

    def __init__(self, model: ModelAdapter, ledger: Ledger, folder: Path) -> None:
        self._model = model
        self._ledger = ledger
        self._folder = folder
        self.calls: list[CallRecord] = []
        self.replayed_seconds = 0.0
        """Time of the replies taken from disk, which the clock of this attempt does not see."""
        self.error: Exception | None = None

    @property
    def info(self) -> EngineInfo:
        return self._model.info

    async def complete(self, request: ModelRequest, ctx: RequestContext) -> ModelCall:
        try:
            call = await self._call(request, ctx)
            assert call.output_tokens is not None, "only replies with output tokens are stored"
        except Exception as error:
            self.error = error
            raise
        prompt = f"{request.config.system_prompt}\n{request.prompt}"
        self.calls.append(
            CallRecord(
                counted_prompt=count_tokens(prompt),
                input_tokens=call.input_tokens,
                output_tokens=call.output_tokens,
                seconds=call.latency_seconds,
            )
        )
        return call

    async def _call(self, request: ModelRequest, ctx: RequestContext) -> ModelCall:
        path = self._folder / f"{len(self.calls)}.json"
        digest = sha256(request.prompt.encode("utf-8")).hexdigest()
        if path.exists():
            stored = json.loads(path.read_text(encoding="utf-8"))
            if stored["prompt"] == digest:
                replayed = ModelCall.model_validate(stored["call"])
                self.replayed_seconds += replayed.latency_seconds
                return replayed
        self._ledger.take()
        call = await self._model.complete(request, ctx)
        if call.model_version != request.config.model:
            raise EnvironmentChangedError(
                f"{call.model_version} answered instead of {request.config.model}"
            )
        if call.output_tokens is None:
            raise BrokenRunError("the model reported no output tokens")
        self._folder.mkdir(parents=True, exist_ok=True)
        write_atomic(path, json.dumps({"prompt": digest, "call": call.model_dump(mode="json")}))
        return call


class _Checks:
    """One ``RecordingChecker`` per proposal, so each gets its second try at a limit."""

    def __init__(self, setup: Setup) -> None:
        self._setup = setup
        self.seconds = 0.0
        self.limit_hits = 0
        self.overload: OverloadedError | None = None

    @property
    def info(self) -> EngineInfo:
        return self._setup.checker.info

    async def verify(self, request: VerifyRequest, ctx: RequestContext) -> VerifyResponse:
        one = RecordingChecker(_Checking(self._setup))
        try:
            return await one.verify(request, ctx)
        finally:
            self.seconds += one.seconds
            self.limit_hits += one.limit_hits
            self.overload = self.overload or one.overload


async def _idle() -> float:
    return 0.0


class _Checking:
    def __init__(self, setup: Setup) -> None:
        self.checker = setup.checker
        self.monotonic = setup.monotonic
        self.control = setup.control or _idle


class _Timed:
    """The Verification Agent with its time, which is Lean time of the attempt too."""

    role = AgentRole.VERIFICATION

    def __init__(self, agent: Agent, monotonic: Callable[[], float]) -> None:
        self._agent = agent
        self._monotonic = monotonic
        self.seconds = 0.0

    @property
    def version(self) -> str:
        return self._agent.version

    async def run(self, task: AgentTask, ctx: AgentContext) -> AgentResultMessage:
        began = self._monotonic()
        try:
            return await self._agent.run(task, ctx)
        finally:
            self.seconds += self._monotonic() - began


def _run_job(
    job: _Job,
    config: ExperimentConfig,
    setup: Setup,
    memory: FrozenMemory | None,
    ledger: Ledger,
    replies: Path,
    keep_entries: bool,
) -> Cell:
    setup.guard()
    target = setup.targets[job.task]
    model = _ReplayModel(setup.model(), ledger, replies / job.key)
    checks = _Checks(setup)
    condition = job.condition
    recall = None
    if condition.successes or condition.failures:
        assert memory is not None
        recall = ExperienceRecall(
            memory,
            setup.embedder,
            ExperienceLimits(condition.successes, condition.failures, config.max_entry_chars),
            problem_id=target.problem_id,
        )
    agent = TacticGenerator(
        model,
        checks,
        model_name=config.model,
        max_proposals=job.max_calls,
        experience=recall,
        feedback=condition.feedback,
        stop_by_class=False,
        budget=None if job.token_limit is None else TokenBudget(job.token_limit, count_tokens),
    )
    limits = AttemptBudget(
        model_calls=job.max_calls, tokens=None, runtime_seconds=3600 * job.max_calls
    )
    verification = _Timed(setup.verification(), setup.monotonic)
    began = setup.monotonic()
    result, events = execute(
        agent,
        target,
        verification,
        limits,
        job.key,
        uuid4(),
        setup.clock,
        setup.monotonic,
    )
    runtime = setup.monotonic() - began + model.replayed_seconds
    for error in (model.error, checks.overload):
        if isinstance(error, STOPPING):
            raise error
    for event in events:
        if (
            event.type == "agent.status.changed"
            and event.payload["status"] == AgentStatus.FAILED.value
        ):
            raise BrokenRunError(str(event.payload.get("reason")))
    if result.outcome is SampleOutcome.CENSORED:
        raise BrokenRunError("the run ended without a verdict")
    # The generator hands only accepted proofs on, so a rejection by the Verification Agent
    # contradicts the first check, e.g. because the second one ran into a limit.
    refused = next(
        (
            str(e.payload["message"])
            for e in events
            if e.type == "proof.step.rejected" and e.agent_id == VERIFICATION_AGENT
        ),
        None,
    )
    if refused is not None:
        asyncio.run(require_idle(setup.control or _idle))
        raise BrokenRunError(f"the second check refused an accepted proof: {refused[:300]}")
    rejected = {
        str(e.payload["step_id"]): str(e.payload["message"])
        for e in events
        if e.type == "proof.step.rejected"
    }
    proposals = []
    for event in events:
        if event.type != "proof.step.proposed":
            continue
        message = rejected.get(str(event.payload["step_id"]))
        proposals.append(
            Proposal(
                proof=str(event.payload["tactic"]),
                accepted=message is None,
                failure_class=None if message is None else classify(message).failure_class.value,
                message=None if message is None else message[:MAX_MESSAGE],
            )
        )
    shown = next(
        (e.payload["entries"] for e in events if e.type == "knowledge.experience.recalled"), []
    )
    assert isinstance(shown, list)
    return Cell(
        key=job.key,
        task=job.task,
        condition=condition.name,
        rep=job.rep,
        solved=result.outcome is SampleOutcome.SOLVED,
        calls=tuple(model.calls),
        proposals=tuple(proposals),
        runtime_seconds=runtime,
        lean_seconds=checks.seconds + verification.seconds,
        lean_limit_hits=checks.limit_hits,
        shown=tuple(
            Shown.model_validate({k: entry[k] for k in Shown.model_fields})  # type: ignore[index,call-overload]
            for entry in shown
        ),
        entries=experience_from_events(events, budget=limits) if keep_entries else (),
        finished_at=setup.clock(),
    )


def stored(work: Path, phase: Phase) -> tuple[Cell, ...]:
    paths = sorted((work / phase / "cells").glob("*.json"))
    return tuple(Cell.model_validate_json(p.read_bytes()) for p in paths)


def _failures(folder: Path) -> dict[str, list[str]]:
    path = folder / "failures.json"
    found: dict[str, list[str]] = (
        json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    )
    return found


def _dropped(failures: Mapping[str, Sequence[str]]) -> tuple[str, ...]:
    return tuple(sorted(k for k, found in failures.items() if len(found) > MAX_REPEATS))


SHARED_SETTINGS = ("config", "prompt", "count_rule", "lean_timeout_seconds", "fingerprint")
"""What budget and memory depend on, so no phase may differ from the experience run in it."""


def _check_settings(folder: Path, settings: Mapping[str, object]) -> None:
    first = folder.parent / "experience" / "settings.json"
    if folder.name != "experience":
        begun = json.loads(first.read_text(encoding="utf-8"))
        now = json.loads(json.dumps(settings))
        differing = [name for name in SHARED_SETTINGS if now[name] != begun[name]]
        if differing:
            raise ValueError(
                f"{folder.name} runs with other settings than the experience run: "
                f"{', '.join(differing)}"
            )
    current = json.dumps(settings, sort_keys=True, indent=1)
    path = folder / "settings.json"
    if not path.exists():
        write_atomic(path, current)
    elif path.read_text(encoding="utf-8") != current:
        used = used_calls(folder / "model_calls.txt")
        raise ValueError(
            f"{folder} holds attempts of other settings. A new work directory counts from zero, "
            f"so lower the limit there by the {used} model calls used here"
        )


def _run_phase(
    phase: Phase,
    jobs: Sequence[_Job],
    config: ExperimentConfig,
    setup: Setup,
    work: Path,
    *,
    memory: FrozenMemory | None = None,
    inputs: Mapping[str, object],
    max_model_calls: int,
    workers: int,
    progress: Callable[[Cell], None],
) -> PhaseRun:
    folder = work / phase
    cells, replies = folder / "cells", folder / "replies"
    for directory in (cells, replies):
        directory.mkdir(parents=True, exist_ok=True)
    _check_settings(
        folder,
        {
            "config": config.model_dump(mode="json"),
            "prompt": [PROMPT_VERSION, sha256(SYSTEM_PROMPT.encode()).hexdigest()],
            "count_rule": COUNT_RULE,
            "lean_timeout_seconds": LEAN_TIMEOUT_SECONDS,
            "fingerprint": dict(setup.fingerprint),
            "jobs": sha256("\n".join(j.key for j in jobs).encode()).hexdigest(),
            **inputs,
        },
    )
    ledger = Ledger(folder / "model_calls.txt", max_model_calls)
    failures = _failures(folder)
    done = {cell.key for cell in stored(work, phase)}
    # In the main run a block with a lost cell is not evaluated, so its other cells are not run.
    lost: set[str] = set()
    blocks = {j.key: j.block for j in jobs}
    lock = threading.Lock()

    def skip(job: _Job) -> bool:
        if phase != "main":
            return False
        with lock:
            lost.update(blocks[k] for k in _dropped(failures) if k in blocks)
            return job.block in lost

    stop = work_off(
        [j for j in jobs if j.key not in done and len(failures.get(j.key, ())) <= MAX_REPEATS],
        lambda job: job.key,
        lambda job: _run_job(
            job, config, setup, memory, ledger, replies, keep_entries=phase == "experience"
        ),
        cells,
        folder / "failures.json",
        failures,
        workers,
        progress,
        skip,
        # A block belongs together in time and counts only when complete.
        retry_now=phase == "main",
    )
    return PhaseRun(
        cells=stored(work, phase),
        dropped=_dropped(failures),
        technical_failures=sum(len(found) for found in failures.values()),
        stopped=stop,
    )


def experience_task_ids(config: ExperimentConfig, setup: Setup) -> tuple[str, ...]:
    pool = sorted(setup.experience_pool)
    return tuple(random.Random(config.seed).sample(pool, config.experience_tasks))


def run_experience(
    config: ExperimentConfig,
    setup: Setup,
    work: Path,
    *,
    max_model_calls: int,
    workers: int = 1,
    progress: Callable[[Cell], None] = lambda cell: None,
) -> PhaseRun:
    """Work the experience tasks under ``none``; once complete, freeze the memory.

    Raises:
        ValueError: ``work`` holds other settings, another run uses it or the memory changed.
    """
    jobs = [
        _Job(task, config.condition("none"), 1, config.experience_calls)
        for task in experience_task_ids(config, setup)
    ]
    work.mkdir(parents=True, exist_ok=True)
    with only_run(work):
        run = _run_phase(
            "experience",
            jobs,
            config,
            setup,
            work,
            inputs={},
            max_model_calls=max_model_calls,
            workers=workers,
            progress=progress,
        )
        if run.stopped is None:
            _freeze(config, setup, work, run.cells)
    return run


def _freeze(config: ExperimentConfig, setup: Setup, work: Path, cells: Sequence[Cell]) -> None:
    if (work / "frozen.json").exists():
        load_memory(work)
        return
    memory = freeze((entry for cell in cells for entry in cell.entries), setup.embedder)
    memory.save(work / "memory.json")
    write_atomic(work / "frozen.json", json.dumps({"memory_hash": memory.content_hash}))


def load_budget(work: Path) -> Budget:
    """Raises ``ValueError`` if the preselection selected no tasks or is not complete."""
    path = work / "budget.json"
    if not path.exists():
        raise ValueError(f"{work} has no budget: finish the preselection first")
    return Budget.model_validate_json(path.read_bytes())


def load_memory(work: Path) -> FrozenMemory:
    """Raises ``ValueError`` if the experience run is not complete or the memory changed."""
    path = work / "frozen.json"
    if not path.exists():
        raise ValueError(f"{work} has no memory: finish the experience run first")
    frozen = json.loads(path.read_text(encoding="utf-8"))["memory_hash"]
    return FrozenMemory.load(work / "memory.json", expected_hash=frozen)


def budget_from(config: ExperimentConfig, cells: Sequence[Cell]) -> Budget:
    """The budget of the main run from the preselection samples of the selected tasks.

    The samples count for no condition, and they are on the tasks the budget is for (ADR-0023).
    """
    per_call = round(statistics.median(c.tokens for c in cells))
    tokens = per_call * config.budget_calls
    # Never below the calls the budget is meant for.
    cap = max(config.call_cap, config.budget_calls)
    return Budget(tokens=tokens, cap=cap, call_tokens=per_call)


def comparable(
    config: ExperimentConfig, setup: Setup
) -> tuple[tuple[str, ...], dict[str, str], int]:
    """Test tasks without those structurally equal to an experience task.

    Returns the tasks, the excluded ones with their reason and how many statements the
    fingerprint parser cannot read.
    """
    known: dict[str, str] = {}
    for task in experience_task_ids(config, setup):
        # A statement without keys gives no entry, so nothing of it can be recalled.
        mine = comparison_keys(setup.targets[task].lean_code) or ()
        known.update({key: task for key in mine if key is not None})
    kept, excluded, by_text = [], {}, 0
    pool = sorted(setup.test_pool)
    if config.test_tasks is not None and config.test_tasks < len(pool):
        pool = sorted(random.Random(config.seed).sample(pool, config.test_tasks))
    for task in pool:
        keys = comparison_keys(setup.targets[task].lean_code)
        if keys is None:
            excluded[task] = "the memory cannot compare this statement"
            continue
        by_text += keys[0] is None
        match = next((known[key] for key in keys if key in known), None)
        if match is None:
            kept.append(task)
        else:
            excluded[task] = f"same statement as {match} of the experience run"
    return tuple(kept), excluded, by_text


def select(config: ExperimentConfig, hits: Mapping[str, int]) -> tuple[dict[str, int], str | None]:
    """Repetitions per selected task: first the partly solved ones, then random unsolved ones.

    Without ``min_tasks`` tasks nothing is selected and the reason says so.
    """
    rng = random.Random(config.seed)
    partly = sorted(t for t, n in hits.items() if 0 < n < config.preselect_samples)
    never = sorted(t for t, n in hits.items() if n == 0)
    chosen = rng.sample(partly, min(len(partly), config.max_tasks))
    chosen += rng.sample(never, min(len(never), config.max_tasks - len(chosen)))
    if len(chosen) < config.min_tasks:
        return {}, (
            f"only {len(chosen)} tasks with a failed sample, at least {config.min_tasks} needed"
        )
    base, extra = divmod(config.attempts_per_condition, len(chosen))
    more = set(rng.sample(chosen, extra))
    return {t: base + (t in more) for t in chosen if base or t in more}, None


def run_preselect(
    config: ExperimentConfig,
    setup: Setup,
    work: Path,
    *,
    max_model_calls: int,
    workers: int = 1,
    progress: Callable[[Cell], None] = lambda cell: None,
) -> PhaseRun:
    """Three independent proposals per test task; once complete, write ``selection.json`` and,
    if tasks were selected, ``budget.json``.

    The proposals count for no condition.

    Raises:
        ValueError: The experience run is not complete, or other settings or another run.
    """
    load_memory(work)
    tasks, excluded, by_text = comparable(config, setup)
    condition = config.condition("resample")
    jobs = [
        _Job(task, condition, sample, 1)
        for sample in range(1, config.preselect_samples + 1)
        for task in tasks
    ]
    with only_run(work):
        run = _run_phase(
            "preselect",
            jobs,
            config,
            setup,
            work,
            inputs={},
            max_model_calls=max_model_calls,
            workers=workers,
            progress=progress,
        )
        if run.stopped is None:
            hits = {task: 0 for task in tasks}
            samples = {task: 0 for task in tasks}
            for cell in run.cells:
                hits[cell.task] += cell.solved
                samples[cell.task] += 1
            for task, found in samples.items():
                if found < config.preselect_samples:
                    del hits[task]
                    excluded[task] = "a sample is missing after technical failures"
            reps, reason = select(config, hits)
            selection = Selection(
                excluded=excluded, compared_by_text=by_text, hits=hits, reps=reps, reason=reason
            )
            write_atomic(work / "selection.json", selection.model_dump_json(indent=1))
            if reps:
                budget = budget_from(config, [c for c in run.cells if c.task in reps])
                write_atomic(work / "budget.json", budget.model_dump_json(indent=1))
    return run


def load_selection(work: Path) -> Selection:
    """Raises ``ValueError`` if the preselection is not complete."""
    path = work / "selection.json"
    if not path.exists():
        raise ValueError(f"{work} has no selection: finish the preselection first")
    return Selection.model_validate_json(path.read_bytes())


def main_blocks(config: ExperimentConfig, selection: Selection) -> list[tuple[str, int, list[str]]]:
    """``(task, repetition, conditions)`` in their random order."""
    blocks = [(t, rep) for t, n in sorted(selection.reps.items()) for rep in range(1, n + 1)]
    random.Random(config.seed).shuffle(blocks)
    ordered = []
    for task, rep in blocks:
        names = list(CONDITION_NAMES)
        random.Random(f"{config.seed}--{task}--{rep}").shuffle(names)
        ordered.append((task, rep, names))
    return ordered


def run_main(
    config: ExperimentConfig,
    setup: Setup,
    work: Path,
    *,
    max_model_calls: int,
    workers: int = 1,
    progress: Callable[[Cell], None] = lambda cell: None,
) -> PhaseRun:
    """The five conditions under the same token budget, block by block.

    Raises:
        ValueError: An earlier phase is incomplete, too few tasks were selected, or other settings
            or another run.
    """
    selection = load_selection(work)
    if not selection.reps:
        raise ValueError(f"the main run does not take place: {selection.reason}")
    budget = load_budget(work)
    memory = load_memory(work)
    jobs = [
        _Job(task, config.condition(name), rep, budget.cap, budget.tokens)
        for task, rep, names in main_blocks(config, selection)
        for name in names
    ]
    with only_run(work):
        return _run_phase(
            "main",
            jobs,
            config,
            setup,
            work,
            memory=memory,
            inputs={"budget": budget.model_dump(mode="json"), "memory_hash": memory.content_hash},
            max_model_calls=max_model_calls,
            workers=workers,
            progress=progress,
        )


def log_run(work: Path, record: Mapping[str, str | None]) -> None:
    """One line of ``runs.jsonl``: a start, or the end of the start with the same fields."""
    work.mkdir(parents=True, exist_ok=True)
    with (work / "runs.jsonl").open("a", encoding="utf-8") as log:
        log.write(json.dumps(record) + "\n")


PHASES = {"experience": run_experience, "preselect": run_preselect, "main": run_main}


def _run(args: argparse.Namespace) -> int:  # pragma: no cover - needs Lean, the CLI and Ollama
    import subprocess

    from mathlab.agents.verification_agent import VerificationAgent
    from mathlab.benchmarks.external_benchmarks import load_external
    from mathlab.benchmarks.failed_proofs_pilot import (
        control_seconds,
        experience_candidates,
        load_tasks,
    )
    from mathlab.benchmarks.golden_suite import confirm_source
    from mathlab.core.contracts import EngineUnavailableError
    from mathlab.engines.lean_check import TOOLCHAIN, LeanChecker
    from mathlab.engines.verification_archive import docker_image_id
    from mathlab.model_adapter import ClaudeCliAdapter
    from mathlab.problems.golden import REPO_ROOT
    from mathlab.semantic import OllamaEmbedder
    from mathlab.storage.artifacts import FileSystemArtifactStore

    config = _config(args.config)
    benchmark = load_external("minif2f")
    pool = tuple(t.id for t in experience_candidates(benchmark, load_tasks()))
    test = tuple(t.id for t in benchmark.compatible() if t.subset == "test")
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
    targets = {t: confirm_source(sources[t], "minif2f-v1", now) for t in (*pool, *test)}
    confirmed = {target.id: target for target in targets.values()}
    store = FileSystemArtifactStore(args.work / "artifacts")
    checker = LeanChecker(args.image, targets=confirmed.get)
    embedder = OllamaEmbedder(config.embedding_model)

    async def control() -> float:
        return await control_seconds(args.image, now)

    setup = Setup(
        targets=targets,
        experience_pool=pool,
        test_pool=test,
        model=adapter,
        checker=checker,
        verification=lambda: VerificationAgent(
            checker, store, timeout_seconds=LEAN_TIMEOUT_SECONDS
        ),
        embedder=embedder,
        fingerprint={
            "Claude-CLI": args.cli_version,
            "Lean": TOOLCHAIN,
            "Lean-Image": image_id,
            "Embedding": embedder.model_id(),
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
    started = {"phase": args.command, "started_at": now.isoformat(), "commit": commit}
    log_run(args.work, started)
    run = PHASES[args.command](
        config, setup, args.work,
        max_model_calls=args.max_model_calls, workers=args.workers,
        # Only progress, consumption and errors: no condition is compared before the end.
        progress=lambda c: print(f"{c.key}: {c.tokens} tokens, {c.runtime_seconds:.0f} s",
                                 flush=True),
    )  # fmt: skip
    finished = datetime.now(UTC).isoformat()
    log_run(args.work, {**started, "finished_at": finished, "stopped": run.stopped})
    used = used_calls(args.work / args.command / "model_calls.txt")
    print(f"{len(run.cells)} attempts, {used} model calls")
    if run.stopped is not None:
        print(f"stopped: {run.stopped}")
    return 0 if run.stopped is None else 1


def _config(path: Path | None) -> ExperimentConfig:
    return (
        ExperimentConfig()
        if path is None
        else ExperimentConfig.model_validate_json(path.read_bytes())
    )


def main(argv: Sequence[str] | None = None) -> int:
    from mathlab.model_adapter import CLAUDE_CLI

    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    for phase in PHASES:
        command = commands.add_parser(phase, help=f"run the missing attempts of {phase}")
        command.add_argument("--image", required=True, help="Lean image")
        command.add_argument("--cli-version", required=True)
        command.add_argument("--cli-executable", default=CLAUDE_CLI)
        command.add_argument("--workers", type=int, default=1)
        command.add_argument("--max-model-calls", type=int, required=True)
        command.add_argument("--config", type=Path, help="JSON of ExperimentConfig")
        command.add_argument("--work", type=Path, required=True)
    report = commands.add_parser("report", help="write the report from the stored attempts")
    report.add_argument("--work", type=Path, required=True)
    report.add_argument("--output", type=Path, required=True)
    report.add_argument(
        "--ended-early",
        action="store_true",
        help="the main run ended for good before all blocks: evaluate the complete ones",
    )
    args = parser.parse_args(argv)
    if args.command == "report":
        from mathlab.benchmarks.failed_proofs_analysis import write_report

        write_report(args.work, args.output, datetime.now(UTC), ended_early=args.ended_early)
        return 0
    return _run(args)  # pragma: no cover - needs Lean, the CLI and Ollama


__all__ = [
    "CONDITION_NAMES",
    "COUNT_RULE",
    "DEFAULT_CONDITIONS",
    "Budget",
    "CallRecord",
    "Cell",
    "Condition",
    "ExperimentConfig",
    "PhaseRun",
    "Proposal",
    "Selection",
    "Setup",
    "Shown",
    "budget_from",
    "comparable",
    "count_tokens",
    "experience_task_ids",
    "load_budget",
    "load_memory",
    "load_selection",
    "log_run",
    "main",
    "main_blocks",
    "run_experience",
    "run_main",
    "run_preselect",
    "select",
    "stored",
]

if __name__ == "__main__":
    raise SystemExit(main())
