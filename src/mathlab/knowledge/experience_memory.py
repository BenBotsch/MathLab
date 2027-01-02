"""Experience across tasks: what earlier proof attempts did that worked or failed (F-25.11).

``negative_memory`` warns about failed attempts at the same statement. This module keeps the
experience of *other* statements for the prompt of the Tactic Generator (contribution A, see
``docs/reference/experiment-failed-proofs.md``):

1. ``experience_from_events`` turns the events of runs into entries, by fixed rules and without a
   model call. A failure names approach, failure class, cause and the condition it happened under
   (statement, model, budget). It never holds the proof: the approach is the sequence of known
   tactic names and the cause the first line of the checker's error.
2. ``freeze`` embeds the statements and yields a ``FrozenMemory``: immutable, with a hash over
   entries, vectors and embedding model. ``ExperienceRecall`` only reads it.

Recall never returns an entry of the same or a structurally equal statement, nor one of the
target's problem or its recorded variants (ADR-0013). Statements are compared by the structure
fingerprint of their proposition, without the Lean context, and by their text with the leading
variables named by position, which also covers those the fingerprint parser cannot read. An entry
is a hint taken from model output and checker messages: it is no evidence and changes no status.
"""

import hashlib
import json
import math
import os
import re
import tempfile
import textwrap
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from enum import StrEnum
from itertools import zip_longest
from pathlib import Path
from typing import Final, Literal, Protocol, Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from mathlab.core.attempt_protocol import AttemptBudget, AttemptSetup
from mathlab.core.canonical import signature_prop
from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import (
    LemmaVerified,
    ProofAttemptStarted,
    ProofGoalCreated,
    ProofStepProposed,
    ProofStepRejected,
    ProofStepVerified,
    UsageRecorded,
    validate_payload,
)
from mathlab.core.failures import FailureClass, classify
from mathlab.core.lean_context import strip_comments
from mathlab.core.revocation import effective_events
from mathlab.knowledge.knowledge_ingest import structure_of
from mathlab.permissions import Tool
from mathlab.problems.leakage import related_problems
from mathlab.problems.problem_variants import ProblemVariantProjection

SCHEME: Final = "experience-v1"
"""Rules of extraction, rendering and search; a change needs a new scheme."""
MIN_ENTRY_CHARS = 600
"""Below this a failure has no room for statement, cause and condition side by side."""
MAX_CAUSE_CHARS = 200
MAX_APPROACH_TACTICS = 12
_MAX_MODEL_CHARS = 60

_TACTICS = frozenset(
    [
        "abel",
        "aesop",
        "all_goals",
        "any_goals",
        "apply",
        "apply_fun",
        "assumption",
        "bound",
        "by_cases",
        "by_contra",
        "calc",
        "cases",
        "change",
        "choose",
        "clear",
        "congr",
        "constructor",
        "continuity",
        "contradiction",
        "contrapose",
        "conv",
        "convert",
        "cutsat",
        "decide",
        "dsimp",
        "erw",
        "exact",
        "exact_mod_cast",
        "exfalso",
        "exists",
        "ext",
        "field_simp",
        "fin_cases",
        "first",
        "funext",
        "fun_prop",
        "gcongr",
        "generalize",
        "grind",
        "group",
        "have",
        "hint",
        "induction",
        "infer_instance",
        "interval_cases",
        "intro",
        "intros",
        "left",
        "let",
        "lift",
        "linarith",
        "linear_combination",
        "match",
        "measurability",
        "mod_cases",
        "mono",
        "native_decide",
        "nlinarith",
        "noncomm_ring",
        "norm_cast",
        "norm_num",
        "nth_rewrite",
        "obtain",
        "omega",
        "peel",
        "polyrith",
        "positivity",
        "push_cast",
        "push_neg",
        "qify",
        "rcases",
        "refine",
        "rename_i",
        "repeat",
        "replace",
        "revert",
        "rfl",
        "right",
        "ring",
        "ring_nf",
        "rintro",
        "rw",
        "rwa",
        "set",
        "show",
        "simp",
        "simp_all",
        "simp_rw",
        "simpa",
        "specialize",
        "split",
        "split_ifs",
        "subst",
        "suffices",
        "swap",
        "symm",
        "tauto",
        "trans",
        "trivial",
        "try",
        "unfold",
        "use",
        "zify",
    ]
)
_WORD = re.compile(r"[^\W\d][\w.'?!]*")
_IDENTIFIER = re.compile(r"[^\W\d][\w']*")
_NUMBER_TYPES = str.maketrans(
    {
        "\N{DOUBLE-STRUCK CAPITAL N}": "Nat",
        "\N{DOUBLE-STRUCK CAPITAL Z}": "Int",
        "\N{DOUBLE-STRUCK CAPITAL Q}": "Rat",
        "\N{DOUBLE-STRUCK CAPITAL R}": "Real",
        "\N{DOUBLE-STRUCK CAPITAL C}": "Complex",
    }
)
_INTRO_LINE = re.compile(r"\s*intros?\b[^;<]*")


class Embedder(Protocol):
    """The methods of ``mathlab.semantic.OllamaEmbedder`` this module needs."""

    def model_id(self) -> str:
        """Name and version of the weights."""
        ...

    def embed(self, texts: Sequence[str], *, query: bool = False) -> list[list[float]]: ...


class ExperienceKind(StrEnum):
    SUCCESS = "SUCCESS"
    FAILURE = "FAILURE"


class ExperienceEntry(BaseModel):
    """One experience: a proven statement with its steps, or a failed approach at one."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    kind: ExperienceKind
    statement: str = Field(min_length=1)
    """The proposition without the theorem's name."""
    structure: str | None
    """Structure fingerprint of the proposition; ``None`` if the parser cannot read it."""
    problem_id: UUID | None
    run_id: UUID
    step_id: UUID
    model: str | None
    budget: AttemptBudget | None
    approach: tuple[str, ...] = ()
    """Tactic names of the failed proof, in order; nothing else of the proof."""
    failure_class: FailureClass | None = None
    cause: str | None = Field(default=None, min_length=1, max_length=MAX_CAUSE_CHARS)
    steps: str | None = Field(default=None, min_length=1)
    """The supporting steps of a verified proof."""

    @model_validator(mode="after")
    def _complete(self) -> Self:
        failure = (self.failure_class, self.cause, self.budget)
        if self.kind is ExperienceKind.FAILURE:
            if None in failure or self.steps is not None:
                raise ValueError("a failure needs class, cause and budget, and holds no steps")
        elif self.steps is None or self.failure_class is not None or self.cause is not None:
            raise ValueError("a success needs its steps and no failure")
        return self

    @property
    def entry_id(self) -> str:
        return _digest(self.model_dump(mode="json"))

    @property
    def dead_end(self) -> tuple[str, ...] | None:
        """The signature of the failure, see ``dead_end_signature``; ``None`` for a success."""
        if self.failure_class is None:
            return None
        return _signature(self.failure_class, self.cause or "", self.approach)

    def render(self, max_chars: int) -> str:
        """The entry as prompt text of at most ``max_chars`` characters.

        A long statement is cut first, so that approach, failure and condition stay readable.
        """
        if self.kind is ExperienceKind.SUCCESS:
            assert self.steps is not None
            head, label = "Proved statement:\n", "\nSteps that proved it:\n"
            room = max_chars - len(head) - len(label)
            statement = _cut(self.statement, max(room - len(self.steps), room // 2))
            steps = _cut_lines(self.steps, room - len(statement))
            return _cut(head + statement + label + steps, max_chars)
        assert self.failure_class is not None
        assert self.budget is not None
        approach = list(self.approach[:MAX_APPROACH_TACTICS])
        while len(", ".join(approach)) > max_chars // 8:
            approach.pop()
        more = ", …" if len(self.approach) > len(approach) else ""
        tokens = "unlimited" if self.budget.tokens is None else str(self.budget.tokens)
        head = "Unproved statement:\n"
        tail = (
            f"\nApproach that failed: {', '.join(approach) or 'no known tactic'}{more}"
            f"\nFailure: {self.failure_class.value}: {_cut(self.cause or '', max_chars // 4)}"
            f"\nCondition: model {_cut(self.model or 'unknown', _MAX_MODEL_CHARS)}; "
            f"budget {self.budget.model_calls} "
            f"model calls, {self.budget.runtime_seconds:g} s, tokens {tokens}"
        )
        statement = _cut(self.statement, max_chars - len(head) - len(tail))
        return _cut(head + statement + tail, max_chars)


def experience_from_events(
    events: Iterable[EventEnvelope], *, budget: AttemptBudget | None = None
) -> tuple[ExperienceEntry, ...]:
    """Successes and failures of the proof steps in ``events``, without any model call.

    A step counts as success if ``proof.step.verified``, or ``lemma.verified`` for the last
    proposal on a lemma node, confirms it (a withdrawn result does not), and as failure if it was
    rejected; a rejected lemma counts against that last proposal as well. Steps on a node that
    states no theorem and failed fixed candidates, which cost no model call, give no entry. The
    budget of a failure comes from the recorded attempt, else from ``budget``, which the caller
    knows from the run.

    Raises:
        ValueError: If a failure has no budget from either source.
    """
    setups: dict[tuple[UUID, UUID], AttemptSetup] = {}
    goals: dict[tuple[UUID, UUID], str] = {}
    called: dict[tuple[UUID, str], str | None] = {}
    proposals: dict[tuple[UUID, UUID], tuple[ProofStepProposed, UUID | None, str | None]] = {}
    on_node: dict[tuple[UUID, UUID], UUID] = {}
    verdicts: dict[tuple[UUID, UUID], str | None] = {}
    """Per step the message of its rejection; ``None`` for a verified one."""
    problems: dict[tuple[UUID, UUID], UUID | None] = {}
    for event in effective_events(events):
        run = event.run_id
        match validate_payload(event):
            case ProofAttemptStarted() as started:
                setups[run, started.attempt_id] = started.setup
            case ProofGoalCreated() as goal:
                goals[run, goal.proof_node_id] = goal.goal
            case UsageRecorded() as usage if usage.operation == Tool.MODEL_COMPLETE.value:
                # The generator writes the usage of a call right before its proposal.
                called[run, usage.agent_id] = usage.model
            case ProofStepProposed() as proposed:
                key = (run, proposed.step_id)
                agent = (run, event.agent_id or "")
                model = called.pop(agent, None) if proposed.raw_response else None
                proposals[key] = (proposed, event.proof_node_id, model)
                problems[key] = event.problem_id
                if event.proof_node_id is not None:
                    on_node[run, event.proof_node_id] = proposed.step_id
            case ProofStepVerified() as verified:
                verdicts[run, verified.step_id] = None
            case LemmaVerified() as lemma if (run, lemma.lemma_id) in on_node:
                verdicts[run, on_node[run, lemma.lemma_id]] = None
            case ProofStepRejected() as rejected:
                # The check of a lemma names the lemma's node instead of a step.
                step = on_node.get((run, rejected.step_id), rejected.step_id)
                verdicts[run, step] = rejected.message

    entries = []
    for key, rejection in verdicts.items():
        if key not in proposals:
            continue
        run, step_id = key
        proposed, node, model = proposals[key]
        goal_text = None if node is None else goals.get((run, node))
        statement = None if goal_text is None else _proposition(goal_text)
        if goal_text is None or statement is None:
            continue
        setup = setups.get((run, proposed.attempt_id))
        common = {
            "statement": statement,
            "structure": _structure(statement),
            "problem_id": problems[key],
            "run_id": run,
            "step_id": step_id,
            "model": model or (None if setup is None else setup.model.name),
            "budget": budget if setup is None else setup.budget,
        }
        if rejection is None:
            steps = _supporting_steps(proposed.tactic)
            if steps:
                entries.append(ExperienceEntry(kind=ExperienceKind.SUCCESS, steps=steps, **common))
            continue
        if not proposed.raw_response or proposed.tactic == "<empty>":
            continue
        if common["budget"] is None:
            raise ValueError(f"the budget of failed step {step_id} is unknown")
        entries.append(
            ExperienceEntry(
                kind=ExperienceKind.FAILURE,
                approach=_approach(proposed.tactic),
                failure_class=classify(rejection).failure_class,
                cause=_cause(rejection),
                **common,
            )
        )
    return tuple(entries)


class FrozenMemory(BaseModel):
    """The entries with the vectors of their statements; it never changes (F-25.11)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    scheme: Literal["experience-v1"] = SCHEME
    embedder: str = Field(min_length=1)
    entries: tuple[ExperienceEntry, ...]
    vectors: tuple[tuple[float, ...], ...]
    """One vector per entry, of its statement."""

    @model_validator(mode="after")
    def _one_vector_each(self) -> Self:
        if len(self.vectors) != len(self.entries):
            raise ValueError("every entry needs exactly one vector")
        return self

    @property
    def content_hash(self) -> str:
        return _digest(self.model_dump(mode="json"))

    def save(self, path: Path) -> None:
        """Write the memory with its hash, atomically."""
        data = {"hash": self.content_hash, "memory": self.model_dump(mode="json")}
        fd, name = tempfile.mkstemp(dir=path.parent, prefix=f".{path.name}.", suffix=".tmp")
        temporary = Path(name)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(_canonical(data) + "\n")
                handle.flush()
                os.fsync(handle.fileno())
            temporary.replace(path)
        finally:
            temporary.unlink(missing_ok=True)

    @classmethod
    def load(cls, path: Path, *, expected_hash: str | None = None) -> Self:
        """Read a saved memory.

        Raises:
            ValueError: If the file is no saved memory, was changed after saving or is not the
                memory with ``expected_hash``.
        """
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict) or set(data) != {"hash", "memory"}:
            raise ValueError(f"{path} is no saved experience memory")
        memory = cls.model_validate(data["memory"])
        if memory.content_hash != data["hash"]:
            raise ValueError(f"{path} was changed: its hash does not match")
        if expected_hash is not None and memory.content_hash != expected_hash:
            raise ValueError(f"{path} holds another memory than {expected_hash}")
        return memory


def freeze(entries: Iterable[ExperienceEntry], embedder: Embedder) -> FrozenMemory:
    """The memory of ``entries``, its statements embedded by ``embedder``."""
    ordered = tuple(sorted({e.entry_id: e for e in entries}.values(), key=lambda e: e.entry_id))
    statements = sorted({e.statement for e in ordered})
    vectors = dict(zip(statements, embedder.embed(statements) if statements else (), strict=True))
    return FrozenMemory(
        embedder=embedder.model_id(),
        entries=ordered,
        vectors=tuple(tuple(vectors[e.statement]) for e in ordered),
    )


@dataclass(frozen=True)
class ExperienceLimits:
    """How many entries of each kind a statement gets, and how long one may be."""

    successes: int = 2
    failures: int = 2
    max_entry_chars: int = 800

    def __post_init__(self) -> None:
        if self.successes < 0 or self.failures < 0:
            raise ValueError("the number of entries must not be negative")
        if self.max_entry_chars < MIN_ENTRY_CHARS:
            raise ValueError(f"max_entry_chars must be at least {MIN_ENTRY_CHARS}")


@dataclass(frozen=True)
class Recalled:
    """One entry found for a statement, with the text a prompt shows."""

    entry_id: str
    kind: ExperienceKind
    similarity: float
    text: str
    run_id: UUID
    step_id: UUID


class ExperienceRecall:
    """A frozen memory as one run searches it.

    ``problem_id`` and ``variants`` name what else counts as the run's own target: entries of the
    problem and of its recorded variants are left out (ADR-0013).
    """

    def __init__(
        self,
        memory: FrozenMemory,
        embedder: Embedder,
        limits: ExperienceLimits | None = None,
        *,
        problem_id: UUID | None = None,
        variants: ProblemVariantProjection | None = None,
    ) -> None:
        self._memory = memory
        self._embedder = embedder
        self.limits = limits or ExperienceLimits()
        self.memory_hash = memory.content_hash
        self.embedder = memory.embedder
        self._problem_id = problem_id
        self._variants = variants
        self._compared = tuple(
            (_by_position(e.statement), {e.structure, _spelled(e.statement)} - {None})
            for e in memory.entries
        )

    def find(self, statement: str) -> tuple[Recalled, ...]:
        """Successes, then failures, of the statements most similar to ``statement``.

        At most the configured number of each; fewer if the memory has no more. Entries of
        different statements come first, a second entry of one statement only if places are left.
        A statement that is no theorem header gets none.

        Raises:
            ValueError: If the embedder is not the one the memory was built with.
            EngineUnavailableError: If the embedder is not reachable.
        """
        proposition = _proposition(statement)
        if proposition is None:
            return ()
        if self._embedder.model_id() != self._memory.embedder:
            raise ValueError(f"the memory was embedded with {self._memory.embedder}")
        structure = _structure(proposition)
        problems = set() if self._problem_id is None else {self._problem_id}
        structures = set() if structure is None else {structure}
        if self._variants is not None:
            problems, structures = related_problems(self._problem_id, structure, self._variants)
        if (spelled := _spelled(proposition)) is not None:
            structures.add(spelled)
        text = _by_position(proposition)
        eligible = [
            (entry, vector)
            for entry, vector, (other, prints) in zip(
                self._memory.entries, self._memory.vectors, self._compared, strict=True
            )
            if other != text and not prints & structures and entry.problem_id not in problems
        ]
        if not eligible:
            return ()
        query = self._embedder.embed([proposition])[0]
        ranked = sorted(
            ((_cosine(query, vector), entry) for entry, vector in eligible),
            key=lambda hit: (-hit[0], hit[1].statement, hit[1].entry_id),
        )
        return tuple(
            found
            for kind, limit in (
                (ExperienceKind.SUCCESS, self.limits.successes),
                (ExperienceKind.FAILURE, self.limits.failures),
            )
            for found in self._pick([hit for hit in ranked if hit[1].kind is kind], limit)
        )

    def _pick(self, ranked: list[tuple[float, ExperienceEntry]], limit: int) -> list[Recalled]:
        by_statement: dict[str, list[Recalled]] = {}
        seen: set[str] = set()
        for similarity, entry in ranked:
            text = entry.render(self.limits.max_entry_chars)
            if text in seen:
                continue
            seen.add(text)
            by_statement.setdefault(entry.statement, []).append(
                Recalled(
                    entry_id=entry.entry_id,
                    kind=entry.kind,
                    similarity=similarity,
                    text=text,
                    run_id=entry.run_id,
                    step_id=entry.step_id,
                )
            )
        rounds = zip_longest(*by_statement.values())
        return [found for group in rounds for found in group if found is not None][:limit]


def comparison_keys(statement: str) -> tuple[str | None, str] | None:
    """How recall compares statements: structure fingerprint (``None`` if the parser cannot read
    it) and text with positional names; ``None`` if ``statement`` states no theorem.
    """
    proposition = _proposition(statement)
    if proposition is None:
        return None
    return _spelled(proposition), _by_position(proposition)


def dead_end_signature(proof: str, message: str) -> tuple[str, ...]:
    """What makes two rejected proofs the same dead end: failure class, first error line without
    quoted names and numbers, and the leading tactic.
    """
    return _signature(classify(message).failure_class, _cause(message), _approach(proof))


_NAMES_AND_NUMBERS = re.compile(r"'[^']*'|`[^`]*`|\d+")


def _signature(failure_class: FailureClass, cause: str, approach: Sequence[str]) -> tuple[str, ...]:
    words = " ".join(_NAMES_AND_NUMBERS.sub("", cause).split())
    return (failure_class.value, words, *approach[:1])


def _proposition(statement: str) -> str | None:
    """The stated proposition with single blanks; ``None`` if ``statement`` states no theorem."""
    try:
        return " ".join(signature_prop(statement).split())
    except ValueError:
        return None


def _structure(proposition: str) -> str | None:
    """Fingerprint of ``proposition``; the same as of the theorem header that states it."""
    try:
        return structure_of(f"theorem t : {proposition}")
    except ValueError:
        return None


def _spelled(proposition: str) -> str | None:
    """Fingerprint with ``Nat`` and the other number types in one spelling."""
    return _structure(proposition.translate(_NUMBER_TYPES))


def _by_position(proposition: str) -> str:
    """``proposition`` for comparison: one spelling per number type, and the variables of the
    leading binders named by position, so that renaming them changes nothing.
    """
    text = proposition.translate(_NUMBER_TYPES)
    names: list[str] = []
    depth = start = 0
    if text.startswith("∀ "):
        for i, char in enumerate(text):
            if char in "([{⦃":
                if depth == 0:
                    start = i + 1
                depth += 1
            elif char in ")]}⦄":
                depth -= 1
                if depth == 0:
                    declared, colon, _ = text[start:i].partition(":")
                    names += declared.split() if colon else []
            elif char == "," and depth == 0:
                break
    order = {name: f"«{i}»" for i, name in enumerate(dict.fromkeys(names))}
    return _IDENTIFIER.sub(lambda word: order.get(word[0], word[0]), text)


def _code(proof: str) -> str:
    try:
        return strip_comments(proof)
    except ValueError:
        return proof


def _approach(proof: str) -> tuple[str, ...]:
    """The known tactic names of ``proof`` in order, without immediate repetitions.

    Only names of a fixed list get through, so no term, lemma or hypothesis of the proof does.
    """
    names: list[str] = []
    for word in _WORD.findall(_code(proof)):
        name = word.rstrip("?!.")
        if name in _TACTICS and (not names or names[-1] != name):
            names.append(name)
    return tuple(names)


def _cause(message: str) -> str:
    """The first line of the first error in the checker's message."""
    lines = message.splitlines()
    start = next((i for i, line in enumerate(lines) if line.startswith("error:")), 0)
    for line in lines[start:]:
        cause = " ".join(line.removeprefix("error:").split())
        if cause:
            return _cut(cause, MAX_CAUSE_CHARS)
    return "no message"


def _supporting_steps(proof: str) -> str:
    """The lines of ``proof`` that carry it: no comments, no ``by``, no mere introductions."""
    lines: list[str] = []
    for line in _code(proof).splitlines():
        if not lines:
            line = re.sub(r"^\s*by\b[ \t]*", "", line)
        if line.strip() and not _INTRO_LINE.fullmatch(line):
            lines.append(line.rstrip())
    return textwrap.dedent("\n".join(lines))


def _cut(text: str, max_chars: int) -> str:
    if len(text) <= max_chars:
        return text
    return text[: max(max_chars - 1, 0)] + "…"


def _cut_lines(text: str, max_chars: int) -> str:
    """``text`` cut after a whole line, so no tactic is shown half."""
    if len(text) <= max_chars:
        return text
    kept = text[: max(max_chars - 2, 0)].rpartition("\n")[0]
    return f"{kept}\n…" if kept else _cut(text, max_chars)


def _cosine(a: Sequence[float], b: Sequence[float]) -> float:
    norm = math.hypot(*a) * math.hypot(*b)
    if norm == 0:
        return 0.0
    return max(-1.0, min(1.0, sum(x * y for x, y in zip(a, b, strict=True)) / norm))


def _canonical(value: object) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def _digest(value: object) -> str:
    return "sha256:" + hashlib.sha256(_canonical(value).encode("utf-8")).hexdigest()


__all__ = [
    "MIN_ENTRY_CHARS",
    "SCHEME",
    "Embedder",
    "ExperienceEntry",
    "ExperienceKind",
    "ExperienceLimits",
    "ExperienceRecall",
    "FrozenMemory",
    "Recalled",
    "comparison_keys",
    "dead_end_signature",
    "experience_from_events",
    "freeze",
]
