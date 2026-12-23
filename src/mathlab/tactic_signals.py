"""Lean feedback per tactic of recorded proof steps (ARCH §10.4 stage 3; F-12.06).

A proof run checks a whole tactic script at once, so ``proof.step.verified`` and
``proof.step.rejected`` say nothing about the single tactics. ``mathlab-tactics replay`` takes
every such checked step whose statement the events still name, splits its script into the tactics
of the outermost level, runs them one by one in the Lean REPL and appends one
``proof.tactic.checked`` per tactic that ran. A nested block counts as part of the tactic that
opens it; the replay stops at the first failure.

The signals are learning data, not verification: the REPL is not the trusted checker, nothing
here sets a status, and a tactic using ``sorry`` or ``admit`` counts as failed. Proof runs do not
change and no agent writes these events. A second replay appends nothing for a finished step.
"""

import argparse
import asyncio
import re
import sys
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID, uuid4, uuid5

import psycopg

from mathlab.core.contracts import (
    EngineError,
    EngineFailureError,
    EngineTimeoutError,
    EngineUnavailableError,
    FailureCode,
    RequestContext,
)
from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import (
    LemmaDiscovered,
    ProofStepProposed,
    ProofStepRejected,
    ProofStepVerified,
    ProofTacticChecked,
    RunCreated,
    validate_payload,
)
from mathlab.core.event_versions import current_version
from mathlab.core.settings import database_url, process_environment
from mathlab.engines.lean_repl import IMAGE, REPL_VERSION, LeanReplEngine
from mathlab.storage.artifacts import (
    REF_PATTERN,
    ArtifactError,
    ArtifactStore,
    FileSystemArtifactStore,
)
from mathlab.storage.events import EventDraft, EventIdConflictError, PostgresEventStore
from mathlab.storage.migrations import SchemaVersionError

EVENT = "proof.tactic.checked"
MAX_TEXT = 4000
MAX_GOALS = 20
_OPEN = "([{⟨"
_CLOSE = ")]}⟩"
_CONTINUES = ("|", "<;>", "else", "then")
_UNFINISHED = re.compile(r"\b(sorry|admit)\b")
_QUOTED = re.compile(r'"(?:\\.|[^"\\])*"|/-.*?-/|--[^\n]*', re.DOTALL)
_BLOCK_COMMENT = re.compile(r'("(?:\\.|[^"\\])*"|--[^\n]*)|/-.*?-/', re.DOTALL)
_DECLARATION = re.compile(r"(@\[[^\]]*\]\s*)?(theorem|lemma|example)\b")


def split_tactics(proof: str) -> tuple[str, ...]:
    """The outermost tactics of a ``by`` proof; empty for any other proof.

    A line starts a new tactic if it stands at the indentation of the block, outside brackets,
    and does not continue the line before (``|``, ``<;>``, ``then``, ``else``).
    """
    # Blanked rather than removed, so the code keeps its lines and columns.
    text = _BLOCK_COMMENT.sub(
        lambda m: m.group(1) or re.sub(r"[^\n]", " ", m.group(0)), proof
    ).strip()
    if not re.match(r"by(\s|$)", text):
        return ()
    head, _, tail = text[2:].partition("\n")
    lines = tail.split("\n") if tail else []
    indent = min((len(line) - len(line.lstrip()) for line in lines if line.strip()), default=0)
    tactics: list[list[str]] = [[head.strip()]] if head.strip() else []
    depth = _depth(head)
    for line in lines:
        body = line[indent:].rstrip()
        stripped = body.strip()
        if not stripped or stripped.startswith("--"):
            continue
        starts = depth <= 0 and body == body.lstrip() and not stripped.startswith(_CONTINUES)
        if starts or not tactics:
            tactics.append([body])
        else:
            tactics[-1].append(body)
        depth += _depth(body)
    return tuple("\n".join(tactic) for tactic in tactics)


def _depth(line: str) -> int:
    code = _QUOTED.sub("", line)
    return sum(c in _OPEN for c in code) - sum(c in _CLOSE for c in code)


@dataclass(frozen=True)
class CheckedStep:
    """A step the checker judged, with what its tactics are run against."""

    verdict: EventEnvelope
    step_id: UUID
    attempt_id: UUID
    statement: str | None
    tactics: tuple[str, ...]
    done: frozenset[int]


@dataclass(frozen=True)
class ReplayResult:
    drafts: tuple[EventDraft, ...]
    skipped: tuple[tuple[UUID, str], ...]
    """``(step_id, reason)`` of checked steps without signals."""


def checked_steps(events: Iterable[EventEnvelope], artifacts: ArtifactStore) -> list[CheckedStep]:
    """The steps of one run with a verdict that still lack signals."""

    def text(value: str) -> str:
        return artifacts.get(value).decode("utf-8") if REF_PATTERN.match(value) else value

    statement: str | None = None
    proposals: dict[UUID, tuple[ProofStepProposed, UUID | None]] = {}
    lemma_nodes: set[UUID | None] = set()
    verdicts: dict[UUID, EventEnvelope] = {}
    signals: dict[UUID, dict[int, ProofTacticChecked]] = {}
    for event in events:
        payload = validate_payload(event)
        if isinstance(payload, RunCreated):
            statement = statement or payload.lean_code
        elif isinstance(payload, ProofStepProposed):
            proposals[payload.step_id] = (payload, event.proof_node_id)
        elif isinstance(payload, LemmaDiscovered):
            lemma_nodes.add(event.proof_node_id)
        elif isinstance(payload, ProofStepVerified | ProofStepRejected):
            verdicts[payload.step_id] = event
        elif isinstance(payload, ProofTacticChecked):
            signals.setdefault(payload.step_id, {})[payload.index] = payload
    if statement is None:
        return []
    root = text(statement)
    steps = []
    for step_id, verdict in verdicts.items():
        if step_id not in proposals:
            continue
        proposal, node = proposals[step_id]
        tactics = split_tactics(text(proposal.tactic))
        done = signals.get(step_id, {})
        finished = done and (max(done) == len(tactics) - 1 or done[max(done)].goals_after is None)
        if not finished:
            steps.append(
                CheckedStep(
                    verdict=verdict,
                    step_id=step_id,
                    attempt_id=proposal.attempt_id,
                    statement=_statement(proposal, root, node in lemma_nodes),
                    tactics=tactics,
                    done=frozenset(done),
                )
            )
    return steps


def _statement(proposal: ProofStepProposed, root: str, on_lemma: bool) -> str | None:
    """The statement the checker judged the step against; ``None`` if it cannot be told.

    A step records the goal it was made for. For a lemma obligation that is the lemma's own
    declaration. A bare proof state is no statement the REPL could open.
    """
    if proposal.state_before is None:
        return None if on_lemma else root
    goals = [goal.goal for goal in proposal.state_before.goals]
    if len(goals) == 1 and (goals[0] == root or _DECLARATION.match(goals[0])):
        return goals[0]
    return None


class TacticReplayer:
    """Runs checked steps in one REPL; a timed out REPL is replaced by a new one."""

    def __init__(
        self,
        engine_factory: Callable[[], LeanReplEngine],
        now: Callable[[], datetime] = lambda: datetime.now(UTC),
        *,
        timeout_seconds: float = 60,
        start_timeout_seconds: float = 600,
    ) -> None:
        self._factory = engine_factory
        self._now = now
        self._timeout = timeout_seconds
        self._start_timeout = start_timeout_seconds
        self._engine: LeanReplEngine | None = None

    def close(self) -> None:
        if self._engine is not None:
            self._engine.close()
            self._engine = None

    async def replay(self, steps: Iterable[CheckedStep]) -> ReplayResult:
        """The signal events of ``steps``; nothing is stored.

        Raises:
            EngineUnavailableError: The REPL cannot run.
        """
        drafts: list[EventDraft] = []
        skipped: list[tuple[UUID, str]] = []
        for step in steps:
            if not step.tactics:
                skipped.append((step.step_id, "not a tactic proof"))
                continue
            if step.statement is None:
                skipped.append((step.step_id, "the checked statement is not recorded"))
                continue
            try:
                payloads = await self._run(step, step.statement)
            except EngineFailureError as error:
                skipped.append((step.step_id, f"statement not elaborated: {error}"))
                continue
            except EngineTimeoutError:
                self.close()
                skipped.append((step.step_id, "statement timed out"))
                continue
            except EngineUnavailableError as error:
                if self._engine is None:  # it never started; no other step would fare better
                    raise
                self.close()
                skipped.append((step.step_id, f"the REPL stopped: {error}"))
                continue
            drafts += [self._draft(step, p) for p in payloads if p.index not in step.done]
        return ReplayResult(drafts=tuple(drafts), skipped=tuple(skipped))

    async def _run(self, step: CheckedStep, statement: str) -> list[ProofTacticChecked]:
        engine = self._engine
        if engine is None:
            engine = self._factory()
            self._engine = engine
            try:
                await engine.start(self._ctx(self._start_timeout))
            except BaseException:
                self.close()
                raise
        state = await engine.open_goal(statement, self._ctx(self._timeout))
        payloads: list[ProofTacticChecked] = []
        for index, tactic in enumerate(step.tactics):
            before = _cut(state.goals)
            after: tuple[str, ...] | None = None
            code: FailureCode | None = None
            message: str | None = None
            if _UNFINISHED.search(_QUOTED.sub("", tactic)):
                message = "uses sorry or admit"
            else:
                try:
                    result = await engine.apply_tactic(
                        state.state_id, tactic, self._ctx(self._timeout)
                    )
                except EngineTimeoutError as error:
                    self.close()
                    code, message = FailureCode.RESOURCE_EXHAUSTION, str(error)
                else:
                    if result.state is None:
                        code, message = result.failure_code, result.message or "tactic failed"
                    else:
                        state = result.state
                        after = _cut(state.goals)
            payloads.append(
                ProofTacticChecked(
                    step_id=step.step_id,
                    attempt_id=step.attempt_id,
                    index=index,
                    tactic=tactic[:MAX_TEXT],
                    goals_before=before,
                    goals_after=after,
                    failure_code=code,
                    message=None if message is None else message[:MAX_TEXT],
                    checker=engine.info.name,
                    checker_version=engine.info.version,
                )
            )
            if after is None:
                break
        return payloads

    def _ctx(self, timeout: float) -> RequestContext:
        return RequestContext(uuid4(), uuid4().hex, timeout)

    def _draft(self, step: CheckedStep, payload: ProofTacticChecked) -> EventDraft:
        verdict = step.verdict
        return EventDraft(
            # A fork repeats a step id in its own run.
            event_id=uuid5(step.step_id, f"{EVENT}:{verdict.run_id}:{payload.index}"),
            timestamp=self._now(),
            type=EVENT,
            schema_version=current_version(EVENT),
            run_id=verdict.run_id,
            trace_id=verdict.trace_id,
            payload=payload.model_dump(mode="json"),
            problem_id=verdict.problem_id,
            proof_node_id=verdict.proof_node_id,
            parent_event_id=verdict.event_id,
            privacy_classification=verdict.privacy_classification,
        )


def _cut(goals: Sequence[str]) -> tuple[str, ...]:
    return tuple(goal[:MAX_TEXT] for goal in goals[:MAX_GOALS])


async def replay_runs(
    run_ids: Sequence[UUID],
    events: PostgresEventStore,
    artifacts: ArtifactStore,
    replayer: TacticReplayer,
) -> tuple[int, list[tuple[UUID, str]]]:
    """Replay and store the runs one by one; returns the number of signals and the skips.

    A skip names the step, or the run if none of its steps could be read.
    """
    written = 0
    skipped: list[tuple[UUID, str]] = []
    try:
        for run_id in run_ids:
            try:
                steps = checked_steps(events.read(run_id), artifacts)
            except ArtifactError as error:
                skipped.append((run_id, f"artifact of the run not readable: {error}"))
                continue
            result = await replayer.replay(steps)
            for draft in result.drafts:
                events.append(draft)
            written += len(result.drafts)
            skipped += result.skipped
    finally:
        replayer.close()
    return written, skipped


def main(argv: Sequence[str] | None = None, env: Mapping[str, str] | None = None) -> int:
    """Entry point of ``mathlab-tactics``; returns the exit code (1 on an error)."""
    env = process_environment() if env is None else env
    parser = argparse.ArgumentParser(prog="mathlab-tactics")
    sub = parser.add_subparsers(dest="command", required=True)
    replay = sub.add_parser("replay", help="append Lean feedback per tactic of checked steps")
    replay.add_argument("--run", type=UUID, action="append", metavar="ID", help="default: all")
    replay.add_argument("--image", default=IMAGE)
    replay.add_argument("--timeout", type=float, default=60, help="seconds per tactic")
    args = parser.parse_args(argv)
    try:
        events = PostgresEventStore(database_url(env))
        events.migrate()
        artifacts = FileSystemArtifactStore.from_env(env)
        replayer = TacticReplayer(
            lambda: LeanReplEngine(image=args.image), timeout_seconds=args.timeout
        )
        written, skipped = asyncio.run(
            replay_runs(args.run or events.run_ids(), events, artifacts, replayer)
        )
    except (
        OSError,
        ValueError,
        RuntimeError,
        ArtifactError,
        EngineError,
        EventIdConflictError,
        SchemaVersionError,
        psycopg.Error,
    ) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1
    for step_id, reason in skipped:
        print(f"skipped {step_id}: {reason}")
    print(f"{written} tactic signals from {REPL_VERSION}")
    return 0


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
