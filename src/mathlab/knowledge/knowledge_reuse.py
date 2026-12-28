"""Cross-problem reuse of verified lemmas (ARCH §19 phase 3, §1.1 capability 6; F-10.09).

A lemma verified in one run is ingested into the knowledge graph with its archive manifest
as proof artifact (F-10.03). A later run on another problem finds it with the Knowledge Agent
(F-07.11) and applies it like this:

1. ``load_reusable`` reads the manifest and its archived source, checking every hash. Only a
   ``VERIFIED`` entry whose archive is intact can be reused.
2. ``inline`` turns the lemma into a ``have`` that the new proof starts with. The checker
   compiles only the confirmed statement of the new problem plus the proof, so the lemma must
   be part of the proof; Lean checks it again inside the new proof.
3. The proposing agent names the lemma in ``proof.step.proposed.sources`` with ``source_ref``.
   That reference is the documented provenance: knowledge object, and through it the origin
   run and the archive manifest of the first check.

``find_reusable`` does step 1 for every ``VERIFIED`` premise the Knowledge Agent finds for a
target and yields one lemma per premise. A premise can stand for several entries with the same
statement (F-10.30); the first of them that can be loaded and is allowed represents it, so a
broken or excluded copy does not hide another one. Different lemmas can have the same theorem
name; a later one is offered as ``name_2``, ``name_3`` and so on, so that no ``have`` shadows
another and the cited lemma is the one the proof refers to (F-10.31). ``with_lemmas`` does
steps 2 and 3 for a proposed proof, for exactly the lemmas the proof names. The Tactic
Generator uses both (F-10.21).

In ``BLIND_REDISCOVERY`` the known solution stays hidden. ``blind_reuse`` binds the lookup to one
target and drops every lemma that could reveal it (ADR-0013): a lemma whose statement has the
structure fingerprint of the target or of a recorded variant (F-03.07, F-03.08), and a lemma
from a run on the same problem or on a variant. A statement the fingerprint parser cannot read
is dropped, because its equivalence cannot be ruled out; a target it cannot read gets no lemmas.

``reuse_counts`` counts a reuse only when the step that names the lemma was verified by the
checker (``proof.step.verified``). A proposal, an accepted step or a rejected step counts
nothing (UI §12.2: only real reuse).

``reusing_problems`` answers which other problems reuse an object by that definition (UI §6.3;
F-21.16). Runs belong to one problem if they share the ``problem_id`` or the ``statement_hash``:
a golden task gets a new ``problem_id`` at every start (F-10.23). The problem of the run that
verified the object is not another problem and is left out.
"""

import logging
import re
from collections import Counter
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from itertools import count
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import ProblemCreated, RunCreated, validate_payload
from mathlab.core.lean_context import close_line_comment
from mathlab.core.primitives import ArtifactRef
from mathlab.core.provenance import SourceKind, SourceRef
from mathlab.core.revocation import effective_events
from mathlab.core.status import VerificationStatus
from mathlab.core.target import ConfirmedStatement
from mathlab.engines.lean_check import theorem_name, theorem_parts
from mathlab.engines.verification_archive import VerificationManifest
from mathlab.knowledge.knowledge_agent import KnowledgeAgent, KnowledgeInput
from mathlab.knowledge.knowledge_ingest import statement_text, structure_of
from mathlab.knowledge.retrieval import KnowledgeSource, SemanticSearch
from mathlab.problems.leakage import related_problems
from mathlab.problems.problem_variants import ProblemVariantProjection
from mathlab.storage.artifacts import ArtifactError, ArtifactStore

log = logging.getLogger(__name__)

PREFIX = "knowledge:"
"""``SourceRef.identifier`` prefix of a reused knowledge object."""


class ReuseError(ValueError):
    """The knowledge object cannot be reused."""


class ReusableLemma(BaseModel):
    """A verified lemma with everything needed to apply it and to cite its origin."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    object_id: UUID
    name: str = Field(min_length=1)
    """The name a proof refers to it by; ``statement`` declares the same name."""
    statement: str = Field(min_length=1)
    proof_code: str = Field(min_length=1)
    origin_source_id: UUID
    """The run that verified the lemma."""
    manifest: ArtifactRef
    verification_result_id: UUID


def load_reusable(
    source: KnowledgeSource, artifacts: ArtifactStore, object_id: UUID
) -> ReusableLemma:
    """The lemma ``object_id`` from the knowledge graph and its verification archive.

    Raises:
        ReuseError: If the object is unknown, not ``VERIFIED`` or has no proof artifact.
        ArtifactNotFoundError, ArtifactIntegrityError: If an archived artifact is missing or
            was changed.
    """
    obj = source.get(object_id)
    if obj is None:
        raise ReuseError(f"unknown knowledge object {object_id}")
    if obj.verification_status is not VerificationStatus.VERIFIED or obj.proof_artifact_id is None:
        raise ReuseError(f"knowledge object {object_id} is not verified")
    manifest = VerificationManifest.model_validate_json(artifacts.get(obj.proof_artifact_id))
    for ref in (manifest.source, manifest.log, manifest.axiom_report, manifest.recheck):
        if ref is not None:
            artifacts.get(ref)  # raises if missing or tampered
    return ReusableLemma(
        object_id=obj.object_id,
        name=theorem_name(manifest.target.lean_code),
        statement=manifest.target.lean_code,
        proof_code=manifest.proof_code,
        origin_source_id=obj.source_id,
        manifest=obj.proof_artifact_id,
        verification_result_id=manifest.verification_result_id,
    )


def inline(lemma: ReusableLemma) -> str:
    """The lemma as a ``have`` line for the start of a tactic proof."""
    try:
        binders, conclusion = theorem_parts(lemma.statement)
    except ValueError as error:
        raise ReuseError(str(error)) from error
    proof = close_line_comment(lemma.proof_code.strip())
    body = f"(show {close_line_comment(conclusion)} from {proof})"
    value = f"fun {close_line_comment(binders)} => {body}" if binders else body
    return f"have {lemma.name} := {value}"


def source_ref(lemma: ReusableLemma) -> SourceRef:
    """The provenance an agent puts into ``proof.step.proposed.sources``."""
    return SourceRef(kind=SourceKind.VERIFIER, identifier=f"{PREFIX}{lemma.object_id}")


def find_reusable(
    source: KnowledgeSource,
    artifacts: ArtifactStore,
    lean_statement: str,
    semantic: SemanticSearch | None = None,
    allows: Callable[[ReusableLemma], bool] | None = None,
) -> tuple[ReusableLemma, ...]:
    """Verified lemmas from the knowledge graph that may help to prove ``lean_statement``.

    Only usable premises with trust level ``VERIFIED`` and an intact archive are returned, and
    only lemmas that ``allows`` accepts. An entry that cannot be loaded is skipped and logged; a
    target that is no theorem header yields nothing. Every returned lemma has a name of its own.
    """
    try:
        goal = statement_text(lean_statement)
    except ValueError:
        return ()
    try:
        found = KnowledgeAgent(source, semantic=semantic).lookup(KnowledgeInput(goal=goal))
    except ValueError:
        return ()
    lemmas: list[ReusableLemma] = []
    for premise in found.premises:
        if not premise.usable or premise.trust_level != "VERIFIED":
            continue
        for object_id in (premise.object_id, *premise.duplicates):
            try:
                lemma = load_reusable(source, artifacts, object_id)
            except (ReuseError, ArtifactError, ValueError) as error:
                log.warning("knowledge object %s not reusable: %s", object_id, error)
                continue
            if allows is None or allows(lemma):
                lemmas.append(lemma)
                break
    return _distinct_names(lemmas)


def _renamed(lemma: ReusableLemma, name: str) -> ReusableLemma:
    """``lemma`` with ``name`` as its theorem name."""
    statement = re.sub(
        rf"(\btheorem\s+){re.escape(lemma.name)}",
        lambda match: match[1] + name,
        lemma.statement,
        count=1,
    )
    return lemma.model_copy(update={"name": name, "statement": statement})


def _distinct_names(lemmas: Sequence[ReusableLemma]) -> tuple[ReusableLemma, ...]:
    """``lemmas`` in the same order, each under a name of its own.

    The first lemma of a name keeps it. A later one is renamed in ``name`` and ``statement``,
    so that the prompt and the ``have`` agree; the suffix skips names that other lemmas have.
    """
    taken = {lemma.name for lemma in lemmas}
    used: set[str] = set()
    named: list[ReusableLemma] = []
    for lemma in lemmas:
        name = lemma.name
        if name in used:
            name = next(n for i in count(2) if (n := f"{lemma.name}_{i}") not in taken)
            lemma = _renamed(lemma, name)
            taken.add(name)
        used.add(name)
        named.append(lemma)
    return tuple(named)


def _names(proof: str, name: str) -> bool:
    return re.search(rf"(?<![\w.']){re.escape(name)}(?![\w'])", proof) is not None


def with_lemmas(proof: str, lemmas: Sequence[ReusableLemma]) -> tuple[str, tuple[SourceRef, ...]]:
    """``proof`` with a ``have`` for every lemma it names, and the provenance of those lemmas.

    A lemma the proof does not name is neither inlined nor cited, so only real use is recorded.
    A proof that does not start with ``by`` is returned unchanged. The names of ``lemmas`` must
    differ, as those of ``find_reusable`` do.
    """
    used = [lemma for lemma in lemmas if _names(proof, lemma.name)]
    if not used or not proof.startswith("by"):
        return proof, ()
    try:
        haves = "".join(f"\n  {inline(lemma)}" for lemma in used)
    except ReuseError:
        return proof, ()
    rest = proof[2:].lstrip(" ")
    body = rest if rest.startswith("\n") else f"\n  {rest}"
    return f"by{haves}{body}", tuple(source_ref(lemma) for lemma in used)


@dataclass(frozen=True)
class TargetLemmas:
    """Verified lemmas a run on one target may reuse without seeing its solution (ADR-0013)."""

    source: KnowledgeSource
    artifacts: ArtifactStore
    problems: frozenset[UUID]
    """The target's problem and the problems linked to it by variants."""
    structures: frozenset[str]
    """Structure fingerprints of the target and of its variants."""
    run_problem: Callable[[UUID], UUID | None]
    """Problem of a run; ``None`` if the origin is no known run, e.g. an import."""
    semantic: SemanticSearch | None = None
    """Semantic retrieval stage (F-10.19); its hits pass ``allows`` like any other."""

    def allows(self, lemma: ReusableLemma) -> bool:
        """Whether ``lemma`` neither states the target nor comes from a run on a related problem."""
        if self.run_problem(lemma.origin_source_id) in self.problems:
            return False
        try:
            return structure_of(lemma.statement) not in self.structures
        except ValueError:
            return False

    def find(self, lean_statement: str) -> tuple[ReusableLemma, ...]:
        """``find_reusable`` for ``lean_statement`` without the lemmas ``allows`` rejects."""
        return find_reusable(
            self.source, self.artifacts, lean_statement, self.semantic, self.allows
        )


def blind_reuse(
    source: KnowledgeSource,
    artifacts: ArtifactStore,
    target: ConfirmedStatement,
    *,
    run_problem: Callable[[UUID], UUID | None],
    variants: ProblemVariantProjection | None = None,
    semantic: SemanticSearch | None = None,
) -> TargetLemmas | None:
    """The lemmas a ``BLIND_REDISCOVERY`` run on ``target`` may reuse.

    ``None`` if the fingerprint parser cannot read the target: then equivalence of a lemma with
    the target cannot be ruled out, and the run gets no lemmas.
    """
    try:
        structure = structure_of(target.lean_code)
    except ValueError:
        return None
    problems, prints = related_problems(
        target.problem_id, structure, variants or ProblemVariantProjection()
    )
    return TargetLemmas(
        source, artifacts, frozenset(problems), frozenset(prints), run_problem, semantic
    )


def prompt_hint(lemmas: Sequence[ReusableLemma]) -> str:
    """The prompt part that offers ``lemmas`` to the model; empty without lemmas."""
    if not lemmas:
        return ""
    listed = "\n".join(f"- {lemma.statement}" for lemma in lemmas)
    return (
        "\nThese verified lemmas are available by name; use one if it helps, "
        f"without restating or proving it:\n{listed}\n"
    )


def reuse_counts(events: Iterable[EventEnvelope]) -> Counter[UUID]:
    """Verified steps per reused knowledge object; unverified steps count nothing."""
    cited: dict[str, set[UUID]] = {}
    verified: set[str] = set()
    for event in effective_events(events):
        payload = event.payload
        if event.type == "proof.step.proposed":
            sources = payload.get("sources")
            ids = {
                UUID(str(s["identifier"])[len(PREFIX) :])
                for s in (sources if isinstance(sources, list) else [])
                if isinstance(s, dict) and str(s.get("identifier", "")).startswith(PREFIX)
            }
            if ids:
                cited[str(payload["step_id"])] = ids
        elif event.type == "proof.step.verified":
            verified.add(str(payload["step_id"]))
    return Counter(oid for step, ids in cited.items() if step in verified for oid in ids)


class ReusingProblem(BaseModel):
    """A problem with a verified step that cites the object."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    problem_id: UUID
    """Of the earliest reusing run."""
    title: str
    run_ids: tuple[UUID, ...] = Field(min_length=1)
    """Runs with such a step, earliest first."""


@dataclass(frozen=True)
class _ProblemRun:
    run_id: UUID
    problem_id: UUID
    title: str
    keys: frozenset[tuple[str, str]]
    """What identifies the problem of the run: its ID and, if recorded, its statement hash."""


def _problem_of(run_id: UUID, events: Sequence[EventEnvelope]) -> _ProblemRun | None:
    first: dict[str, EventEnvelope] = {}
    for event in events:
        if event.type in ("run.created", "problem.created"):
            first.setdefault(event.type, event)
    created = validate_payload(first["run.created"]) if "run.created" in first else None
    problem = validate_payload(first["problem.created"]) if "problem.created" in first else None
    statement = None
    if isinstance(created, RunCreated):
        problem_id, title, statement = created.problem_id, created.title, created.statement_hash
    elif isinstance(problem, ProblemCreated):
        problem_id, title = problem.problem_id, problem.title
    elif events and events[0].problem_id is not None:
        problem_id, title = events[0].problem_id, str(events[0].problem_id)
    else:
        return None
    keys = {("problem", str(problem_id))}
    if statement is not None:
        keys.add(("statement", statement))
    return _ProblemRun(run_id, problem_id, title, frozenset(keys))


def reusing_problems(
    object_id: UUID, origin: UUID, runs: Mapping[UUID, Sequence[EventEnvelope]]
) -> tuple[ReusingProblem, ...]:
    """Other problems with a verified step that cites ``object_id``, earliest reuse first.

    Args:
        object_id: The knowledge object.
        origin: The run that verified it; its problem is left out.
        runs: Every run with its full event log.
    """
    ordered = sorted(
        (i for i in runs.items() if i[1]), key=lambda i: (i[1][0].timestamp, str(i[0]))
    )
    folded = [r for r in (_problem_of(run_id, events) for run_id, events in ordered) if r]
    # One problem is a set of keys that runs connect, so merge every overlapping set.
    problems: list[set[tuple[str, str]]] = []
    for run in folded:
        overlapping = [keys for keys in problems if keys & run.keys]
        problems = [keys for keys in problems if not keys & run.keys]
        problems.append(set(run.keys).union(*overlapping))
    found = []
    for keys in problems:
        members = [r for r in folded if r.keys <= keys]
        if any(r.run_id == origin for r in members):
            continue
        reusing = [r for r in members if reuse_counts(runs[r.run_id])[object_id]]
        if reusing:
            found.append(reusing)
    found.sort(key=lambda reusing: folded.index(reusing[0]))
    return tuple(
        ReusingProblem(
            problem_id=reusing[0].problem_id,
            title=reusing[0].title,
            run_ids=tuple(r.run_id for r in reusing),
        )
        for reusing in found
    )
