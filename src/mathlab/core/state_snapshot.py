"""The open goals of a proof search at one step (F-17.12; ARCH §8, UI §7.1).

A search state is s = (G, H, L, D) (ARCH §8). The step events of a run record G, the texts of the
open goals, because the inspector's state diff (UI §7.1) has to show the goals a step leaves
alone as well as the ones it closes or adds. ``StateSnapshot`` holds those goals in the order the
search created them; its ``fingerprint`` is computed from exactly that text, so a step event can
carry the text and the fingerprint without the two drifting apart. H, L and D are not recorded.

``content_fingerprint`` is the one scheme for the content of a state. ``mathlab.search.proof_state``
builds on it, and a snapshot has the fingerprint of a ``SearchState`` with the same goals and no
hypotheses, lemmas or dependencies.
"""

import hashlib
import json
from collections.abc import Collection
from collections.abc import Set as AbstractSet
from typing import Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

STATE_FINGERPRINT_SCHEME_VERSION = 1
"""Version of the canonical form below; a change makes every old fingerprint incomparable."""


def content_fingerprint(
    goals: Collection[str],
    hypotheses: AbstractSet[str] = frozenset(),
    lemmas: AbstractSet[str] = frozenset(),
    dependencies: AbstractSet[tuple[str, str]] = frozenset(),
) -> str:
    """Deterministic ``sha256:<hex>`` over the content of a state.

    Goals keep their order, because Lean works on the first goal; hypotheses, lemmas and
    dependencies (source, target) are sets and are sorted.
    """
    canonical = json.dumps(
        {
            "scheme": STATE_FINGERPRINT_SCHEME_VERSION,
            "goals": list(goals),
            "hypotheses": sorted(hypotheses),
            "lemmas": sorted(lemmas),
            "dependencies": sorted([source, target] for source, target in dependencies),
        },
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return f"sha256:{hashlib.sha256(canonical.encode('utf-8')).hexdigest()}"


_FROZEN = ConfigDict(frozen=True, extra="forbid")
"""Not strict, unlike the payloads that hold a snapshot: a task input carries one as plain JSON
(``model_dump(mode="json")``), with the node ID as a string and the goals as a list."""


class SnapshotGoal(BaseModel):
    """One open goal: the proof node it belongs to and its text."""

    model_config = _FROZEN

    proof_node_id: UUID
    goal: str = Field(min_length=1)


class StateSnapshot(BaseModel):
    """The open goals of an attempt at one point of the search, in creation order.

    An empty snapshot means that no goal is open.
    """

    model_config = _FROZEN

    goals: tuple[SnapshotGoal, ...]

    @model_validator(mode="after")
    def _distinct_nodes(self) -> Self:
        nodes = [g.proof_node_id for g in self.goals]
        if len(set(nodes)) != len(nodes):
            raise ValueError("a proof node appears twice in the state")
        return self

    @property
    def fingerprint(self) -> str:
        """Fingerprint of the goal texts; equal goals in equal order give an equal value."""
        return content_fingerprint([g.goal for g in self.goals])


__all__ = [
    "STATE_FINGERPRINT_SCHEME_VERSION",
    "SnapshotGoal",
    "StateSnapshot",
    "content_fingerprint",
]
