"""Auxiliary lemmas from model replies and their checker targets (ARCH §7.2 step 6; F-08.14).

A model reply may state reusable auxiliary lemmas before its proof, each as its own
``theorem <name> ... := <proof>`` (or ``lemma``) block starting at the beginning of a line.
:func:`split_lemmas` takes these blocks out of the reply; the rest is the proof of the main goal
as before. The main proof stays self-contained: it is checked against the confirmed target alone,
and a lemma is never put in front of that statement, because text there could change how the
target statement is read (user decision of 2026-12-03).

Each lemma is checked on its own as a ``LEMMA`` obligation (F-04.08). The checker accepts only
confirmed targets (F-04.04), so ``LemmaTargets`` confirms the lemma's own Lean statement. This
confirmation has no fidelity review by a person: a lemma has no informal source, its Lean
statement is all it claims, and the review records the reviewer ``lemma-obligation``. The
registry is kept apart from the run targets. The server gives lemma obligations a checker that
looks up only lemma targets, so a lemma target can never verify the main goal, and the main
checker never sees a lemma target.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID, uuid5

from mathlab.core.entities import FormalStatement
from mathlab.core.fidelity import CHECKLIST, FidelityReview
from mathlab.core.target import ConfirmedStatement, statement_hash

REVIEWER = "lemma-obligation"
"""Reviewer recorded on every lemma target; marks it as confirmed by the system."""

_NAMESPACE = UUID("0d8f3c1e-58a4-4c55-a0c9-2b7f4d6e9a31")
_START = re.compile(r"^(?:theorem|lemma)\s+([^\s:({\[]+)", re.M)
_END = re.compile(r"^(?:theorem\s|lemma\s|by\b|```)", re.M)
_EMPTY_FENCE = re.compile(r"```(?:lean4?)?[ \t]*\n\s*```[ \t]*\n?")


@dataclass(frozen=True)
class LemmaCandidate:
    """One auxiliary lemma of a model reply."""

    name: str
    lean_statement: str
    """The declaration up to ``:=``, always starting with ``theorem``."""
    proof: str


def split_lemmas(text: str) -> tuple[tuple[LemmaCandidate, ...], str]:
    """Lemma blocks of ``text`` and the text without them.

    A block starts with ``theorem <name>`` or ``lemma <name>`` at the start of a line and ends
    before the next such line, a line starting with ``by`` or a code fence. A block without
    ``:=`` or without proof is left in the text. A code fence left empty is dropped.
    """
    lemmas: list[LemmaCandidate] = []
    rest: list[str] = []
    position = 0
    for start in _START.finditer(text):
        if start.start() < position:
            continue
        end_match = _END.search(text, start.end())
        end = len(text) if end_match is None else end_match.start()
        block = text[start.start() : end]
        statement, found, proof = block.partition(":=")
        if not found or not proof.strip():
            continue
        rest.append(text[position : start.start()])
        position = end
        declaration = re.sub(r"^lemma\b", "theorem", statement.strip())
        lemmas.append(LemmaCandidate(start[1], declaration, proof.strip()))
    if not lemmas:
        return (), text
    rest.append(text[position:])
    return tuple(lemmas), _EMPTY_FENCE.sub("", "".join(rest))


class LemmaTargets:
    """Confirmed Lean statements of auxiliary lemmas, one per statement text and imports."""

    def __init__(self, toolchain: str) -> None:
        self._toolchain = toolchain
        self._targets: dict[UUID, ConfirmedStatement] = {}

    def confirm(
        self, lean_statement: str, imports: Sequence[str], created_at: datetime
    ) -> ConfirmedStatement:
        """The target of ``lean_statement``; the same text always yields the same target."""
        imports = tuple(imports)
        digest = statement_hash(lean_statement, imports, self._toolchain)
        target_id = uuid5(_NAMESPACE, f"target:{digest}")
        if target_id in self._targets:
            return self._targets[target_id]
        draft = FormalStatement(
            id=uuid5(_NAMESPACE, f"statement:{digest}"),
            version=1,
            created_at=created_at,
            problem_id=uuid5(_NAMESPACE, f"problem:{digest}"),
            lean_code=lean_statement,
            imports=imports,
        )
        review = FidelityReview(
            id=uuid5(_NAMESPACE, f"review:{digest}"),
            version=1,
            created_at=created_at,
            formal_statement_id=draft.id,
            statement_hash=digest,
            reviewer=REVIEWER,
            checklist=dict.fromkeys(CHECKLIST, True),
        )
        target = ConfirmedStatement.confirm(
            draft, review=review, id=target_id, created_at=created_at, toolchain=self._toolchain
        )
        self._targets[target_id] = target
        return target

    def get(self, target_id: UUID) -> ConfirmedStatement | None:
        """The lemma target with ``target_id``; ``None`` for every other id."""
        return self._targets.get(target_id)


__all__ = ["REVIEWER", "LemmaCandidate", "LemmaTargets", "split_lemmas"]
