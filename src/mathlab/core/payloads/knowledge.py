"""Payloads of retrieval, the knowledge base and model training."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from mathlab.core.payloads.base import Payload
from mathlab.core.primitives import ArtifactRef
from mathlab.core.status import VerificationStatus


class RetrievedKnowledge(BaseModel):
    """One knowledge entry a retrieval returned, with trust level and origin (F-07.11)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    object_id: UUID
    name: str = Field(min_length=1)
    object_class: str = Field(min_length=1)
    trust_level: Literal["VERIFIED", "PLAUSIBLE", "SIMILAR"]
    verification_status: VerificationStatus
    source_id: UUID
    """The run, import or agent the entry came from."""
    proof_artifact_id: ArtifactRef | None = None
    found_by: tuple[str, ...]
    """Retrieval stages (``EXACT``, ``GRAPH`` ...) or the relation that led to the entry."""
    usable: bool
    """False if validation against the proof state rejected the entry."""
    reason: str = ""
    duplicates: tuple[UUID, ...] = ()
    """Further usable entries with the same statement and domain; they got no entry of their own."""


class KnowledgeWarning(BaseModel):
    """A known dead end for the looked-up goal in its context (F-10.08).

    It names a failed attempt whose context matches the request (F-09.04). A warning is a hint,
    not a refutation: the method may still work with another budget or other assumptions.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    attempt_id: UUID
    method: str = Field(min_length=1)
    failure_code: str | None
    stop_reason: str = Field(min_length=1)
    message: str = Field(min_length=1)


class KnowledgeRetrieved(Payload):
    """The Knowledge Agent looked up premises, methods and negative results (F-07.11).

    A hit is a suggestion, not evidence: it changes no status. ``data_version`` names the state
    of the knowledge graph the lookup saw.
    """

    goal: str = Field(min_length=1)
    stages: tuple[str, ...]
    data_version: str = Field(min_length=1)
    premises: tuple[RetrievedKnowledge, ...]
    related: tuple[RetrievedKnowledge, ...] = ()
    """Methods, counterexamples and dependencies linked to usable premises."""
    warnings: tuple[KnowledgeWarning, ...] = ()
    """Known dead ends for the goal in the requested context (F-10.08)."""


class RecalledExperience(BaseModel):
    """One experience entry as a prompt showed it, with the step it came from (F-25.11)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    entry_id: str = Field(min_length=1)
    kind: Literal["SUCCESS", "FAILURE"]
    similarity: float = Field(ge=-1, le=1)
    text: str = Field(min_length=1)
    source_run_id: UUID
    source_step_id: UUID


class ExperienceRecalled(Payload):
    """Experience of earlier attempts was put into an agent's prompts (F-25.11).

    ``entries`` may be fewer than requested; the places stay empty. An entry is a hint and no
    evidence: it changes no status.
    """

    attempt_id: UUID
    memory_hash: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    embedder: str = Field(min_length=1)
    successes_requested: int = Field(ge=0)
    failures_requested: int = Field(ge=0)
    entries: tuple[RecalledExperience, ...]


class KnowledgeUpdated(Payload):
    """An entity of the knowledge base was added or changed (as a new version)."""

    entity_id: UUID
    entity_type: str = Field(min_length=1)
    entity_version: int = Field(ge=1)


class ModelTrained(Payload):
    """A new model version was trained."""

    model_version_id: UUID
