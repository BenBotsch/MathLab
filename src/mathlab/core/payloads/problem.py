"""Payloads of problems, their sources and the formalization of statements."""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from mathlab.core.entities import VariantKind
from mathlab.core.fidelity import CHECKLIST, FidelityItem
from mathlab.core.payloads.base import Payload
from mathlab.core.primitives import ArtifactRef, JsonObject


class ProblemCreated(Payload):
    """A problem was registered.

    F-03.01 adds the input format and the artifact holding the unchanged original input, both
    optional so earlier payloads stay valid. F-14.27 adds the informal text given next to a Lean
    statement, which the fidelity review compares it with. F-03.09 adds ``source``, where the
    problem comes from; for a paper section it is a ``SourceReference`` to a ``source.imported``
    event.
    """

    problem_id: UUID
    title: str = Field(min_length=1)
    input_format: Literal["TEXT", "LATEX", "LEAN"] | None = None
    original: ArtifactRef | None = Field(default=None, min_length=1)
    informal_statement: str | None = Field(default=None, min_length=1)
    source: str | None = Field(default=None, min_length=1)


class SourceImported(Payload):
    """An external document was archived unchanged (F-03.09).

    A paper, a dataset or a simulation model comes from outside and is untrusted (F-24.05): the
    event records the archived bytes and where they came from, and nothing in it is a claim.
    ``document`` is the artifact holding the bytes exactly as given. ``origin`` names where they
    came from (a DOI, an arXiv id, a URL). A problem taken from a paper section points at this
    event by ``source_id`` in the ``source`` of its ``problem.created`` event.
    """

    source_id: UUID
    kind: Literal["PAPER", "DATASET", "SIMULATION_MODEL"]
    title: str = Field(min_length=1)
    document: ArtifactRef = Field(min_length=1)
    media_type: str = Field(min_length=1)
    origin: str | None = Field(default=None, min_length=1)


class ProblemFormalized(Payload):
    """A formal statement was produced for a problem."""

    problem_id: UUID
    formal_statement_id: UUID
    statement_hash: str = Field(min_length=1)


class ProblemCanonicalized(Payload):
    """A new version of the canonical form of a problem was created (F-03.10).

    ``form`` is the complete ``mathlab.canonical.CanonicalForm`` as JSON, so a projection can
    restore every version. The core does not import the problem engine, so the form stays a
    JSON object here; ``CanonicalFormProjection`` validates it and checks it against the fields
    copied alongside for lookup.
    """

    problem_id: UUID
    canonical_form_id: UUID
    version: int = Field(ge=1)
    content_hash: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    supersedes_id: UUID | None = None
    form: JsonObject


class AmbiguityReadingRecord(BaseModel):
    """One reading of an ambiguity in an event; mirrors ``mathlab.problems.ambiguity.Reading``."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    label: str = Field(min_length=1)
    interpretation: str = Field(min_length=1)


class ProblemAmbiguityRecorded(Payload):
    """An ambiguity in a problem statement was found, with its readings (F-03.13).

    Mirrors ``mathlab.problems.ambiguity.Ambiguity``. A relevant ambiguity stays an open question
    until ``problem.ambiguity.resolved`` picks one of its readings.
    """

    ambiguity_id: UUID
    problem_id: UUID
    canonical_form_id: UUID | None = None
    excerpt: str = Field(min_length=1)
    readings: tuple[AmbiguityReadingRecord, ...] = Field(min_length=2)
    relevant: bool
    rationale: str = Field(min_length=1)


class ProblemAmbiguityResolved(Payload):
    """A person chose one reading of a recorded ambiguity (F-03.13).

    Mirrors ``mathlab.problems.ambiguity.AmbiguityResolution``. A changed decision is a new event;
    the latest one counts.
    """

    resolution_id: UUID
    ambiguity_id: UUID
    problem_id: UUID
    chosen: str = Field(min_length=1)
    """Label of the chosen reading."""
    reviewer: str = Field(min_length=1)
    """Pseudonymous reviewer ID, never a name or e-mail address."""
    notes: str | None = None


class ProblemCandidateChecked(Payload):
    """A formal candidate was compared with the canonical form of its problem (F-22.10).

    ``lean_code`` elaborated in Lean, which says nothing about its meaning. ``status`` is the
    result of the automatic comparison (F-03.11). ``MATCH`` is no approval: only a person confirms
    a statement as target, with ``statement.fidelity.reviewed``. ``findings`` name the deviations.
    """

    problem_id: UUID
    canonical_form_id: UUID
    lean_code: str = Field(min_length=1)
    status: Literal["MATCH", "SEMANTIC_MISMATCH", "UNKNOWN"]
    findings: tuple[str, ...] = ()


class StatementFidelityReviewed(Payload):
    """A person approved or rejected a formal statement against the original (F-03.12).

    Mirrors ``mathlab.core.fidelity.FidelityReview``; ``approved`` must agree with the
    checklist, so an event cannot claim an approval the checklist does not support.
    """

    fidelity_review_id: UUID
    formal_statement_id: UUID
    statement_hash: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    reviewer: str = Field(min_length=1)
    """Pseudonymous reviewer ID, never a name or e-mail address."""
    checklist: dict[FidelityItem, bool]
    approved: bool
    notes: str | None = None

    @model_validator(mode="after")
    def _approval_matches_checklist(self) -> "StatementFidelityReviewed":
        if set(self.checklist) != set(CHECKLIST):
            raise ValueError("checklist incomplete")
        if self.approved != all(self.checklist.values()):
            raise ValueError("approved does not match the checklist")
        return self


class ProblemClassified(Payload):
    """The Problem Classifier assigned a domain, suitable methods and a complexity (F-03.06).

    ``methods`` is ordered, most suitable first. ``complexity`` is an estimate on the golden
    levels 1 to 3, not evidence. A later event for the same problem supersedes an earlier one.
    """

    problem_id: UUID
    domain: str = Field(min_length=1)
    methods: tuple[str, ...] = Field(min_length=1)
    complexity: int = Field(ge=1, le=3)
    classifier: str = Field(min_length=1)
    classifier_version: str = Field(min_length=1)


class ProblemVariantCreated(Payload):
    """A variant of a problem was recorded with its origin and kind of change (F-03.08).

    ``variant`` is the complete ``ProblemVariant`` as JSON; ``problem_id`` and ``kind`` are
    copied alongside for lookup. ``ProblemVariantProjection`` checks that they agree.
    """

    problem_id: UUID
    variant_id: UUID
    kind: VariantKind
    variant: JsonObject
