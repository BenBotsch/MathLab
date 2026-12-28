"""Object classes and storage schema of the knowledge graph (ARCH §11.1, §17.2, §18.4; F-10.01).

The knowledge graph is a projection in PostgreSQL, not a separate graph database (ARCH §17.2).
A graph database is introduced only through an ADR with a performance measurement. This module
holds the nodes in ``knowledge_objects`` and the typed, directed relations between them in
``knowledge_edges`` (ARCH §11.2; F-10.02).

An object reuses the ID of the domain entity it describes, so a lemma is found under the same ID
in the proof graph and in the knowledge graph (F-10.03). Every entry carries ``source_id``,
``proof_artifact_id`` and ``verification_status`` (ARCH §18.4). ``proof_artifact_id`` is the
content hash of the proof artifact in the artifact store (``ArtifactRef``, ADR-0006), e.g. the
archive manifest of the verification result (F-04.07). ``VERIFIED`` requires a proof
artifact, both in the model and as a database constraint (invariant "no VERIFIED without proof").

Every edge carries its relation type, direction (``from_object_id`` to ``to_object_id``), source
document, proof artifact, provenance with conditions and version context (``Provenance``),
verification status and an optional similarity or confidence measure in [0, 1]. An edge without
provenance or verification status is rejected by the model and by the database. Both ends must be
stored objects, and an edge never connects an object with itself.

Every object and edge reports its trust level (``TrustLevel``, ARCH §11.2; F-10.04) and whether
it is quarantined. Both are derived from the stored fields, so no query can return an entry
without them and no caller can set them:

* ``VERIFIED``: the entry is ``VERIFIED``, i.e. it carries a proof artifact.
* ``PLAUSIBLE``: an unverified entry, typically an agentic hypothesis.
* ``SIMILAR``: a ``SIMILAR_TO`` edge. Statistical similarity is never read as mathematical
  equivalence, so such an edge stays ``SIMILAR`` even when its status is ``VERIFIED``.

Every entry below ``VERIFIED`` is quarantined (ARCH §21, "selbstverstärkende falsche Memory").
Only the verification backend can lift the quarantine, by storing a new ``VERIFIED`` entry; a
validation workflow that confirms or discards quarantined entries without a proof is F-10.16.

A stored object can get a formal statement (``add_statement``, F-10.05) together with the
domain it holds on (``ValidityScope``: scope restrictions and exceptions, as in a
``CanonicalForm``; F-10.18). The store parses the statement
(``mathlab.core.fingerprint``), normalizes it and keeps its structure fingerprint, dependency
fingerprint and the symbols of the normalized tree in ``knowledge_statements``. These values are
derived from the statement text: ``reindex`` recomputes those of an older
``NORMALIZATION_REVISION`` (column ``scheme``) and leaves objects, statements and domains as they
are. ``search`` finds objects exactly, by

* theorem name, also without its namespace (``odd_add_odd`` finds ``Nat.odd_add_odd``),
* statement: the same structure fingerprint, so an alpha-equivalent renaming or an AC reordering
  within a commutative structure finds the same lemma (ARCH §11.4),
* symbols: operators, quantifiers and binders, constants and types that the statement must use,
* pattern: a subtree pattern with placeholders such as ``?a + ?b = ?b + ?a``
  (``mathlab.core.term_pattern``, F-10.18),
* validity: exactly the given scope restrictions and exceptions, in any order. Restrictions
  are compared as text, as in the structure fingerprint; no domain is derived from another, so
  an unrestricted statement is not a hit for a restricted search,
* object class.

Criteria combine with AND. Every hit is a ``KnowledgeObject`` and so carries its trust level.
Semantic and graph-based retrieval follow in F-10.06.

Objects and edges are immutable. Adding an identical one again is a no-op, adding different
content under an existing ID raises ``KnowledgeObjectConflictError`` or
``KnowledgeEdgeConflictError``. A changed entry is a new entry.
"""

import logging
from collections.abc import Sequence
from enum import Enum
from itertools import islice
from uuid import UUID

import psycopg
from psycopg.types.json import Jsonb
from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    computed_field,
    field_validator,
    model_validator,
)

from mathlab.core.fingerprint import (
    NORMALIZATION_REVISION,
    Term,
    TermKind,
    fingerprint,
    normalize,
    parse_term,
)
from mathlab.core.primitives import ArtifactRef, JsonObject
from mathlab.core.provenance import Provenance
from mathlab.core.status import VerificationStatus
from mathlab.core.term_pattern import TermPattern, parse_pattern
from mathlab.storage.connection import connect
from mathlab.storage.migrations import migrate

log = logging.getLogger(__name__)


class ObjectClass(Enum):
    """The 15 object classes of ARCH §11.1; they include the node types of UI §6.1."""

    PROBLEM = "Problem"
    FORMAL_STATEMENT = "FormalStatement"
    DEFINITION = "Definition"
    THEOREM = "Theorem"
    LEMMA = "Lemma"
    EQUATION = "Equation"
    EXPRESSION = "Expression"
    PROOF = "Proof"
    PROOF_METHOD = "ProofMethod"
    CONCEPT = "Concept"
    COUNTEREXAMPLE = "Counterexample"
    EXPERIMENT = "Experiment"
    MODEL = "Model"
    PUBLICATION = "Publication"
    AGENT_RUN = "AgentRun"


class Relation(Enum):
    """The twelve typed relations of ARCH §11.2 and UI §6.2."""

    USES_THEOREM = "USES_THEOREM"
    DEPENDS_ON = "DEPENDS_ON"
    IS_EQUIVALENT_TO = "IS_EQUIVALENT_TO"
    IMPLIES = "IMPLIES"
    GENERALIZES = "GENERALIZES"
    IS_SPECIAL_CASE_OF = "IS_SPECIAL_CASE_OF"
    USES_PROOF_METHOD = "USES_PROOF_METHOD"
    HAS_COUNTEREXAMPLE = "HAS_COUNTEREXAMPLE"
    PROVEN_BY = "PROVEN_BY"
    SIMILAR_TO = "SIMILAR_TO"
    DERIVED_FROM = "DERIVED_FROM"
    REQUIRES_ASSUMPTION = "REQUIRES_ASSUMPTION"


class TrustLevel(Enum):
    """The three trust levels of a knowledge entry (ARCH §11.2; F-10.04)."""

    VERIFIED = "VERIFIED"
    PLAUSIBLE = "PLAUSIBLE"
    SIMILAR = "SIMILAR"


def _trust(status: VerificationStatus, relation: Relation | None = None) -> TrustLevel:
    if relation is Relation.SIMILAR_TO:
        return TrustLevel.SIMILAR
    if status is VerificationStatus.VERIFIED:
        return TrustLevel.VERIFIED
    return TrustLevel.PLAUSIBLE


class KnowledgeObjectConflictError(Exception):
    """An ``object_id`` was added again with content that differs from the stored object."""


class KnowledgeEdgeConflictError(Exception):
    """An ``edge_id`` was added again with content that differs from the stored edge."""


class KnowledgeStatementConflictError(Exception):
    """An object got a statement although a different statement is stored for it."""


class UnknownKnowledgeObjectError(LookupError):
    """An edge or statement refers to an object that is not stored."""


class ValidityScope(BaseModel):
    """The domain a statement holds on beyond its variable types (``CanonicalContent``).

    Both sets are kept sorted and without duplicates; empty means unrestricted.
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    scope: tuple[str, ...] = ()
    exceptions: tuple[str, ...] = ()

    @field_validator("scope", "exceptions")
    @classmethod
    def _as_set(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        if not all(item.strip() for item in value):
            raise ValueError("a restriction must not be empty")
        return tuple(sorted({item.strip() for item in value}))


UNRESTRICTED = ValidityScope()


class StatementIndex(BaseModel):
    """What ``search`` matches of one statement."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    scheme: int
    structure: str
    dependencies: str
    symbols: tuple[str, ...]
    """Sorted operators, binders, constants and types of the normalized tree."""


def _contains(pattern: TermPattern, statement: str) -> bool:
    """Whether ``pattern`` occurs in a stored ``statement``; not in one that is unreadable now."""
    try:
        return pattern.occurs_in(parse_term(statement))
    except ValueError:
        return False


def index_statement(statement: str) -> StatementIndex:
    """Parse and fingerprint ``statement``.

    Raises:
        ValueError: If ``statement`` is outside the Lean subset of ``parse_term``.
    """
    term = parse_term(statement)
    found = fingerprint(term)
    return StatementIndex(
        scheme=NORMALIZATION_REVISION,
        structure=found.structure,
        dependencies=found.dependencies,
        symbols=tuple(sorted(_symbols(normalize(term)[0]))),
    )


def _symbols(term: Term) -> set[str]:
    found = {term.name} if term.kind in (TermKind.CONST, TermKind.OP, TermKind.BIND) else set()
    for arg in term.args:
        found |= _symbols(arg)
    return found


class KnowledgeObject(BaseModel):
    """One node of the knowledge graph."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    object_id: UUID
    object_class: ObjectClass
    name: str = Field(min_length=1)
    content: JsonObject = Field(default_factory=dict)
    source_id: UUID
    proof_artifact_id: ArtifactRef | None = Field(min_length=1)
    verification_status: VerificationStatus
    created_at: AwareDatetime

    @model_validator(mode="after")
    def _verified_needs_proof(self) -> "KnowledgeObject":
        if self.verification_status is VerificationStatus.VERIFIED and (
            self.proof_artifact_id is None
        ):
            raise ValueError("a VERIFIED knowledge object needs a proof_artifact_id")
        return self

    @computed_field  # type: ignore[prop-decorator]
    @property
    def trust_level(self) -> TrustLevel:
        """``VERIFIED`` for a verified object, ``PLAUSIBLE`` otherwise."""
        return _trust(self.verification_status)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def quarantined(self) -> bool:
        """True for every object below ``VERIFIED``."""
        return self.trust_level is not TrustLevel.VERIFIED


LIBRARY_KEY = "library"
"""Content key of a theorem of a Lean library that checked proofs use (F-10.26)."""


def is_library_entry(obj: KnowledgeObject) -> bool:
    """True for a library theorem. It is no statement of this graph: nobody checked it here."""
    return obj.object_class is ObjectClass.THEOREM and LIBRARY_KEY in obj.content


EQUIVALENCE_RULE = "equivalence-rule:"
"""Prefix of a provenance condition naming the rule that makes two statements equivalent."""


class KnowledgeEdge(BaseModel):
    """One typed, directed relation of the knowledge graph."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    edge_id: UUID
    relation: Relation
    from_object_id: UUID
    to_object_id: UUID
    source_id: UUID
    proof_artifact_id: ArtifactRef | None = Field(min_length=1)
    verification_status: VerificationStatus
    provenance: Provenance
    confidence: float | None = Field(default=None, ge=0, le=1)
    created_at: AwareDatetime

    @model_validator(mode="after")
    def _check(self) -> "KnowledgeEdge":
        if self.from_object_id == self.to_object_id:
            raise ValueError("an edge cannot connect an object with itself")
        if self.verification_status is VerificationStatus.VERIFIED and (
            self.proof_artifact_id is None
        ):
            raise ValueError("a VERIFIED knowledge edge needs a proof_artifact_id")
        if self.relation is Relation.IS_EQUIVALENT_TO and not self.equivalence_justified:
            raise ValueError(
                "IS_EQUIVALENT_TO needs a VERIFIED proof or an equivalence rule in the"
                f" provenance conditions ('{EQUIVALENCE_RULE}<name>'); use SIMILAR_TO otherwise"
            )
        return self

    @property
    def equivalence_justified(self) -> bool:
        """A checked proof or a normalization rule supports the edge (ARCH §11.4; F-10.11)."""
        return self.verification_status is VerificationStatus.VERIFIED or any(
            c.startswith(EQUIVALENCE_RULE) for c in self.provenance.conditions
        )

    @computed_field  # type: ignore[prop-decorator]
    @property
    def trust_level(self) -> TrustLevel:
        """``SIMILAR`` for ``SIMILAR_TO``, else ``VERIFIED`` or ``PLAUSIBLE`` by status."""
        return _trust(self.verification_status, self.relation)

    @computed_field  # type: ignore[prop-decorator]
    @property
    def quarantined(self) -> bool:
        """True for every edge below ``VERIFIED``, including every ``SIMILAR_TO`` edge."""
        return self.trust_level is not TrustLevel.VERIFIED


_EDGE_COLUMNS = (
    "edge_id, relation, from_object_id, to_object_id, source_id, proof_artifact_id,"
    " verification_status, provenance, confidence, created_at"
)
_EDGE_SELECT = _EDGE_COLUMNS.replace("provenance,", "provenance::text,")

_COLUMNS = (
    "object_id, object_class, name, content, source_id, proof_artifact_id,"
    " verification_status, created_at"
)


class PostgresKnowledgeStore:
    """Knowledge objects on one PostgreSQL database. Each call opens its own connection."""

    def __init__(self, conninfo: str) -> None:
        self._conninfo = conninfo

    def migrate(self) -> None:
        """Bring the whole database to the latest schema version; safe to run repeatedly."""
        migrate(self._conninfo)

    def reindex(self) -> int:
        """Recompute the indexes of an older normalization; returns how many.

        A statement the parser no longer reads keeps its index and is not found by statement.
        """
        updated = 0
        with connect(self._conninfo) as conn:
            rows = conn.execute(
                "SELECT object_id, statement FROM knowledge_statements WHERE scheme < %s",
                (NORMALIZATION_REVISION,),
            ).fetchall()
            for object_id, statement in rows:
                try:
                    index = index_statement(statement)
                except ValueError as error:
                    log.warning("statement of %s not reindexed: %s", object_id, error)
                    continue
                conn.execute(
                    "UPDATE knowledge_statements"
                    " SET scheme = %s, structure = %s, dependencies = %s, symbols = %s"
                    " WHERE object_id = %s",
                    (
                        index.scheme,
                        index.structure,
                        index.dependencies,
                        list(index.symbols),
                        object_id,
                    ),
                )
                updated += 1
        return updated

    def add(self, obj: KnowledgeObject) -> KnowledgeObject:
        """Store ``obj``; returns the stored object.

        Raises:
            KnowledgeObjectConflictError: If ``object_id`` is stored with different content.
        """
        with connect(self._conninfo) as conn:
            inserted = conn.execute(
                f"INSERT INTO knowledge_objects ({_COLUMNS})"
                " VALUES (%s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (object_id) DO NOTHING",
                (
                    obj.object_id,
                    obj.object_class.value,
                    obj.name,
                    Jsonb(obj.content),
                    obj.source_id,
                    obj.proof_artifact_id,
                    obj.verification_status.value,
                    obj.created_at,
                ),
            ).rowcount
        if inserted:
            return obj
        existing = self.get(obj.object_id)
        if existing != obj:
            raise KnowledgeObjectConflictError(
                f"knowledge object {obj.object_id} is already stored with different content"
            )
        return obj

    def withdraw(self, artifact: ArtifactRef) -> int:
        """Quarantine every ``VERIFIED`` entry that rests on ``artifact``; returns how many.

        For a proof a later recheck rejected (F-04.26): objects and edges become ``REJECTED``.
        An equivalence that only this proof justified becomes ``SIMILAR_TO``, as an unproven
        ``IS_EQUIVALENT_TO`` edge is not allowed. Calling it again changes nothing.
        """
        rejected = VerificationStatus.REJECTED.value
        verified = VerificationStatus.VERIFIED.value
        with connect(self._conninfo) as conn, conn.transaction():
            objects = conn.execute(
                "UPDATE knowledge_objects SET verification_status = %s"
                " WHERE proof_artifact_id = %s AND verification_status = %s",
                (rejected, artifact, verified),
            ).rowcount
            edges = conn.execute(
                "UPDATE knowledge_edges SET verification_status = %s, relation = CASE"
                " WHEN relation = %s AND NOT EXISTS (SELECT 1 FROM"
                " jsonb_array_elements_text(provenance -> 'conditions') AS c(value)"
                " WHERE starts_with(c.value, %s)) THEN %s ELSE relation END"
                " WHERE proof_artifact_id = %s AND verification_status = %s",
                (
                    rejected,
                    Relation.IS_EQUIVALENT_TO.value,
                    EQUIVALENCE_RULE,
                    Relation.SIMILAR_TO.value,
                    artifact,
                    verified,
                ),
            ).rowcount
        return objects + edges

    def get(self, object_id: UUID) -> KnowledgeObject | None:
        """The stored object with ``object_id``, or ``None``."""
        with connect(self._conninfo) as conn:
            row = conn.execute(
                f"SELECT {_COLUMNS} FROM knowledge_objects WHERE object_id = %s", (object_id,)
            ).fetchone()
        return None if row is None else _from_row(row)

    def by_class(self, object_class: ObjectClass) -> list[KnowledgeObject]:
        """All objects of ``object_class``, ordered by ``created_at`` and ``object_id``."""
        with connect(self._conninfo) as conn:
            rows = conn.execute(
                f"SELECT {_COLUMNS} FROM knowledge_objects WHERE object_class = %s"
                " ORDER BY created_at, object_id",
                (object_class.value,),
            ).fetchall()
        return [_from_row(row) for row in rows]

    def objects(self) -> list[KnowledgeObject]:
        """All objects, ordered by ``created_at`` and ``object_id`` (F-21.01)."""
        with connect(self._conninfo) as conn:
            rows = conn.execute(
                f"SELECT {_COLUMNS} FROM knowledge_objects ORDER BY created_at, object_id"
            ).fetchall()
        return [_from_row(row) for row in rows]

    def edges(self) -> list[KnowledgeEdge]:
        """All edges, ordered by ``created_at`` and ``edge_id`` (F-21.01)."""
        return self._edges("TRUE")

    def add_edge(self, edge: KnowledgeEdge) -> KnowledgeEdge:
        """Store ``edge``; returns the stored edge.

        Raises:
            UnknownKnowledgeObjectError: If an end of ``edge`` is not stored.
            KnowledgeEdgeConflictError: If ``edge_id`` is stored with different content.
        """
        self.add_edges((edge,))
        return edge

    def add_edges(self, edges: Sequence[KnowledgeEdge]) -> None:
        """Store all ``edges`` in one transaction, so a reader finds all of them or none.

        Raises:
            UnknownKnowledgeObjectError: If an end of an edge is not stored.
            KnowledgeEdgeConflictError: If an ``edge_id`` is stored with different content.
        """
        with connect(self._conninfo) as conn:
            for edge in edges:
                try:
                    inserted = conn.execute(
                        f"INSERT INTO knowledge_edges ({_EDGE_COLUMNS})"
                        " VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)"
                        " ON CONFLICT (edge_id) DO NOTHING",
                        (
                            edge.edge_id,
                            edge.relation.value,
                            edge.from_object_id,
                            edge.to_object_id,
                            edge.source_id,
                            edge.proof_artifact_id,
                            edge.verification_status.value,
                            Jsonb(edge.provenance.model_dump(mode="json")),
                            edge.confidence,
                            edge.created_at,
                        ),
                    ).rowcount
                except psycopg.errors.ForeignKeyViolation as error:
                    raise UnknownKnowledgeObjectError(
                        f"edge {edge.edge_id} refers to an object that is not stored"
                    ) from error
                if not inserted and self.get_edge(edge.edge_id) != edge:
                    raise KnowledgeEdgeConflictError(
                        f"knowledge edge {edge.edge_id} is already stored with different content"
                    )

    def get_edge(self, edge_id: UUID) -> KnowledgeEdge | None:
        """The stored edge with ``edge_id``, or ``None``."""
        rows = self._edges("edge_id = %s", edge_id)
        return rows[0] if rows else None

    def edges_from(self, object_id: UUID) -> list[KnowledgeEdge]:
        """Outgoing edges of ``object_id``, ordered by ``created_at`` and ``edge_id``."""
        return self._edges("from_object_id = %s", object_id)

    def edges_to(self, object_id: UUID) -> list[KnowledgeEdge]:
        """Incoming edges of ``object_id``, ordered by ``created_at`` and ``edge_id``."""
        return self._edges("to_object_id = %s", object_id)

    def add_statement(
        self, object_id: UUID, statement: str, validity: ValidityScope = UNRESTRICTED
    ) -> StatementIndex:
        """Index the formal ``statement`` of a stored object; adding it again is a no-op.

        ``validity`` is the domain the statement holds on.

        Raises:
            ValueError: If ``statement`` cannot be parsed.
            UnknownKnowledgeObjectError: If ``object_id`` is not stored.
            KnowledgeStatementConflictError: If a different statement or domain is stored for it.
        """
        index = index_statement(statement)
        try:
            with connect(self._conninfo) as conn:
                conn.execute(
                    "INSERT INTO knowledge_statements"
                    " (object_id, statement, scheme, structure, dependencies, symbols,"
                    " scope, exceptions)"
                    " VALUES (%s, %s, %s, %s, %s, %s, %s, %s)"
                    " ON CONFLICT (object_id) DO NOTHING",
                    (
                        object_id,
                        statement,
                        index.scheme,
                        index.structure,
                        index.dependencies,
                        list(index.symbols),
                        list(validity.scope),
                        list(validity.exceptions),
                    ),
                )
                row = conn.execute(
                    "SELECT statement, scope, exceptions FROM knowledge_statements"
                    " WHERE object_id = %s",
                    (object_id,),
                ).fetchone()
        except psycopg.errors.ForeignKeyViolation as error:
            raise UnknownKnowledgeObjectError(
                f"knowledge object {object_id} is not stored"
            ) from error
        expected = (statement, list(validity.scope), list(validity.exceptions))
        if row is None or tuple(row) != expected:
            raise KnowledgeStatementConflictError(
                f"knowledge object {object_id} already has a different statement or domain"
            )
        return index

    def statement(self, object_id: UUID) -> str | None:
        """The indexed formal statement of ``object_id``, or ``None`` if it has none."""
        with connect(self._conninfo) as conn:
            row = conn.execute(
                "SELECT statement FROM knowledge_statements WHERE object_id = %s", (object_id,)
            ).fetchone()
        return None if row is None else str(row[0])

    def validity(self, object_id: UUID) -> ValidityScope:
        """The domain of the statement of ``object_id``; unrestricted if it has none."""
        with connect(self._conninfo) as conn:
            row = conn.execute(
                "SELECT scope, exceptions FROM knowledge_statements WHERE object_id = %s",
                (object_id,),
            ).fetchone()
        if row is None:
            return UNRESTRICTED
        return ValidityScope(scope=tuple(row[0]), exceptions=tuple(row[1]))

    def search(
        self,
        *,
        name: str | None = None,
        statement: str | None = None,
        symbols: tuple[str, ...] = (),
        pattern: str | None = None,
        validity: ValidityScope | None = None,
        object_class: ObjectClass | None = None,
        limit: int = 50,
    ) -> list[KnowledgeObject]:
        """Objects matching every given criterion, ordered by ``created_at`` and ``object_id``.

        Raises:
            ValueError: If no criterion is given, ``limit`` is not positive or ``statement`` or
                ``pattern`` cannot be parsed.
        """
        given = (name, statement, pattern, validity, object_class)
        if all(c is None for c in given) and not symbols:
            raise ValueError("search needs at least one criterion")
        if limit < 1:
            raise ValueError("limit must be positive")
        where: list[str] = []
        params: list[object] = []
        if name is not None:
            where.append("(o.name = %s OR o.name LIKE %s ESCAPE '\\')")
            escaped = name.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            params += [name, "%." + escaped]
        if statement is not None:
            index = index_statement(statement)
            where.append("s.scheme = %s AND s.structure = %s")
            params += [index.scheme, index.structure]
        if symbols:
            where.append("s.symbols @> %s")
            params.append(list(symbols))
        subtree = None if pattern is None else parse_pattern(pattern)
        if subtree is not None and subtree.symbols:
            # Only statements with these symbols can contain the pattern; the trees decide.
            where.append("s.symbols @> %s")
            params.append(sorted(subtree.symbols))
        if validity is not None:
            where.append("s.scope = %s::text[] AND s.exceptions = %s::text[]")
            params += [list(validity.scope), list(validity.exceptions)]
        if object_class is not None:
            where.append("o.object_class = %s")
            params.append(object_class.value)
        needs_statement = (
            bool(symbols) or statement is not None or pattern is not None or validity is not None
        )
        join = "JOIN" if needs_statement else "LEFT JOIN"
        columns = ", ".join(f"o.{c.strip()}" for c in _COLUMNS.split(","))
        query = (
            f"SELECT {columns}, s.statement FROM knowledge_objects o"
            f" {join} knowledge_statements s ON s.object_id = o.object_id"
            f" WHERE {' AND '.join(where)} ORDER BY o.created_at, o.object_id"
        )
        if subtree is None:
            query += " LIMIT %s"
            params.append(limit)
        with connect(self._conninfo) as conn:
            rows = conn.execute(query, params).fetchall()
        if subtree is not None:
            # The limit applies to the matches, so it cannot be left to the query.
            matches = (row for row in rows if _contains(subtree, row[-1]))
            rows = list(islice(matches, limit))
        return [_from_row(row[:-1]) for row in rows]

    def _edges(self, where: str, value: UUID | None = None) -> list[KnowledgeEdge]:
        with connect(self._conninfo) as conn:
            rows = conn.execute(
                f"SELECT {_EDGE_SELECT} FROM knowledge_edges WHERE {where}"
                " ORDER BY created_at, edge_id",
                () if value is None else (value,),
            ).fetchall()
        return [_edge_from_row(row) for row in rows]


def _edge_from_row(row: tuple[object, ...]) -> KnowledgeEdge:
    names = [c.strip() for c in _EDGE_COLUMNS.split(",")]
    values = dict(zip(names, row, strict=True))
    assert isinstance(values["provenance"], str)
    return KnowledgeEdge.model_validate(
        {
            **values,
            "relation": Relation(values["relation"]),
            "verification_status": VerificationStatus(values["verification_status"]),
            "provenance": Provenance.model_validate_json(values["provenance"]),
        }
    )


def _from_row(row: tuple[object, ...]) -> KnowledgeObject:
    names = [c.strip() for c in _COLUMNS.split(",")]
    values = dict(zip(names, row, strict=True))
    return KnowledgeObject.model_validate(
        {
            **values,
            "object_class": ObjectClass(values["object_class"]),
            "verification_status": VerificationStatus(values["verification_status"]),
        }
    )


__all__ = [
    "UNRESTRICTED",
    "KnowledgeEdge",
    "KnowledgeEdgeConflictError",
    "KnowledgeObject",
    "KnowledgeObjectConflictError",
    "KnowledgeStatementConflictError",
    "ObjectClass",
    "PostgresKnowledgeStore",
    "Relation",
    "StatementIndex",
    "TrustLevel",
    "UnknownKnowledgeObjectError",
    "ValidityScope",
    "index_statement",
]
