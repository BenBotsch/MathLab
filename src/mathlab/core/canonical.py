"""Versioned canonical representation of a problem (ARCH §3.1, §7.1 step 2; F-03.02).

A ``CanonicalForm`` records variables with quantifier and type, hypotheses, the goal, scope
restrictions, exceptions and context of a problem. It is immutable and carries a content hash.
Every change goes through ``revise``, which creates the next version pointing to its
predecessor, in the same way as ``ConfirmedStatement`` (F-01.03).

``parse_lean`` derives a form from a Lean theorem signature as used by the golden list: binder
groups before the colon, plus leading ``∀``/``∃`` binders of the goal. Binders whose name starts
with ``h`` are hypotheses, the Mathlib naming convention. The parser covers this subset only and
is not a Lean parser. Types Lean infers (``∃ p, …``) stay ``None``, which ``missing_fields``
reports, so a form is complete only once someone fills them in.

Every version is stored as a ``problem.canonicalized`` event (F-03.10): ``canonicalized_payload``
builds its payload and ``CanonicalFormProjection`` restores the current and every earlier version
from the event log.
"""

import hashlib
import json
import re
from enum import StrEnum
from pathlib import Path
from typing import Any, Self
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, model_validator

from mathlab.core.entities import Entity
from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import ProblemCanonicalized, validate_payload
from mathlab.core.lean_context import split_context, strip_comments
from mathlab.core.primitives import JsonObject

HASH_SCHEME_VERSION = 1


class ImmutableFormError(ValueError):
    """Raised on any attempt to change a canonical form in place."""


class Quantifier(StrEnum):
    UNIVERSAL = "UNIVERSAL"
    EXISTENTIAL = "EXISTENTIAL"


class _Value(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)


class Variable(_Value):
    name: str = Field(min_length=1)
    type: str | None = Field(default=None, min_length=1)
    """``None`` while the type is unknown, e.g. inferred by Lean."""
    quantifier: Quantifier = Quantifier.UNIVERSAL


class Hypothesis(_Value):
    name: str = Field(min_length=1)
    statement: str = Field(min_length=1)


class CanonicalContent(_Value):
    """The hashed content of a canonical form."""

    variables: tuple[Variable, ...] = ()
    hypotheses: tuple[Hypothesis, ...] = ()
    goal: str = Field(min_length=1)
    scope: tuple[str, ...] = ()
    """Restrictions of the domain beyond the variable types, e.g. ``n ≥ 1`` stated in prose."""
    exceptions: tuple[str, ...] = ()
    context: tuple[str, ...] = ()
    """Imports, notation or background the statement relies on."""

    @model_validator(mode="after")
    def _unique_names(self) -> Self:
        names = [v.name for v in self.variables] + [h.name for h in self.hypotheses]
        if len(names) != len(set(names)):
            raise ValueError("variable and hypothesis names must be unique")
        return self

    def content_hash(self) -> str:
        payload = {"scheme": HASH_SCHEME_VERSION, **self.model_dump(mode="json")}
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
        return "sha256:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def missing_fields(self) -> tuple[str, ...]:
        """Fields still needed for a complete representation; empty when complete."""
        return tuple(f"variables.{v.name}.type" for v in self.variables if v.type is None)


class CanonicalForm(Entity):
    """One version of the canonical representation of a problem."""

    problem_id: UUID
    content: CanonicalContent
    content_hash: str = Field(pattern=r"^sha256:[0-9a-f]{64}$")
    supersedes_id: UUID | None = None
    change_reason: str | None = None

    @model_validator(mode="after")
    def _consistent(self) -> Self:
        if self.content_hash != self.content.content_hash():
            raise ValueError("content_hash does not match content")
        if (self.supersedes_id is None) != (self.change_reason is None):
            raise ValueError("a revision needs both supersedes_id and change_reason")
        if (self.version == 1) != (self.supersedes_id is None):
            raise ValueError("only version 1 has no predecessor")
        return self

    def __setattr__(self, name: str, value: Any) -> None:
        raise ImmutableFormError("a canonical form cannot be changed; use revise()")

    def model_copy(self, *, update: Any = None, deep: bool = False) -> Self:
        if update:
            raise ImmutableFormError("a canonical form cannot be changed; use revise()")
        return super().model_copy(deep=deep)

    @classmethod
    def create(
        cls, problem_id: UUID, content: CanonicalContent, *, id: UUID, created_at: AwareDatetime
    ) -> Self:
        return cls(
            id=id,
            version=1,
            created_at=created_at,
            problem_id=problem_id,
            content=content,
            content_hash=content.content_hash(),
        )

    def revise(
        self, content: CanonicalContent, *, id: UUID, created_at: AwareDatetime, reason: str
    ) -> Self:
        """Create the next version. This instance stays unchanged.

        Raises:
            ImmutableFormError: If ``content`` equals the current content.
        """
        new_hash = content.content_hash()
        if new_hash == self.content_hash:
            raise ImmutableFormError("revision does not change the canonical form")
        return type(self)(
            id=id,
            version=self.version + 1,
            created_at=created_at,
            problem_id=self.problem_id,
            content=content,
            content_hash=new_hash,
            supersedes_id=self.id,
            change_reason=reason,
        )


# Lean forms whose content ``strip_comments`` would read as comment markers: «names»,
# interpolated and raw strings and escaped characters.
_UNREAD_BY_STRIPPING = re.compile(r"""«|!\s*"|(?<![\w'])r#*"|'\\""")
# The name ends before a binder, ``:`` or space, unless these stand inside ``«…»``; a universe list
# ``.{u}`` belongs to it.
_HEAD = re.compile(r"^\s*theorem\s+(?:«[^»]*»|[^\s({\[⦃:.«]|\.(?!\{))+(?:\.\{[^}]*\})?\s*")
_IDENTIFIER = re.compile(r"[^\W\d][\w'!?]*")
_LEADING = re.compile(r"^(∀|∃)\s+([^,:]+?)\s*(?::\s*([^,]+?))?\s*,\s*")


def _split_binders(text: str) -> tuple[list[str], str]:
    """Split ``(a : T) (h : P) : goal`` into binder groups and the goal."""
    groups: list[str] = []
    i = 0
    while True:
        while i < len(text) and text[i].isspace():
            i += 1
        if i >= len(text) or text[i] != "(":
            break
        depth, start = 0, i
        for j in range(i, len(text)):
            depth += {"(": 1, ")": -1}.get(text[j], 0)
            if depth == 0:
                groups.append(text[start + 1 : j])
                i = j + 1
                break
        else:
            raise ValueError("unbalanced parentheses in binders")
    rest = text[i:].lstrip()
    if not rest.startswith(":"):
        raise ValueError("expected ':' before the goal")
    return groups, rest[1:].strip()


def signature_prop(statement: str) -> str:
    """The proposition a theorem signature states: ``∀ (a : T) (h : P), goal`` or ``goal``.

    It holds in the context of ``statement`` (F-04.20), which is not part of the result. Comments
    are ignored (F-03.21), except in a signature with a form that ``strip_comments`` does not read:
    a raw or interpolated string, an escaped character or a ``«name»``. What looks like a comment
    may be text there, so such a signature is taken as it is.

    Raises:
        ValueError: If the signature is outside the supported subset.
    """
    _, signature = split_context(statement)
    if not _UNREAD_BY_STRIPPING.search(signature):
        signature = strip_comments(signature)
    head = _HEAD.match(signature)
    if head is None:
        raise ValueError("statement must declare 'theorem <name>'")
    groups, goal = _split_binders(signature[head.end() :])
    if not goal:
        raise ValueError("empty goal")
    if not groups:
        return goal
    return "∀ " + " ".join(f"({group.strip()})" for group in groups) + f", {goal}"


def parse_lean(statement: str, *, context: tuple[str, ...] = ()) -> CanonicalContent:
    """Derive the canonical content from a Lean theorem signature without proof.

    Comments are ignored. A statement with Lean context before the theorem (F-04.20) is outside the
    subset, because definitions and ``open`` can change what the signature means. So is a binder
    that uses a name bound only after it: Lean takes that name for another, automatically bound
    variable, while the result here has no order between hypotheses and variables.

    Raises:
        ValueError: If the signature is outside the supported subset.
    """
    statement = strip_comments(statement)
    head = _HEAD.match(statement)
    if head is None:
        raise ValueError("statement must start with 'theorem <name>'")
    groups, goal = _split_binders(statement[head.end() :])
    variables: list[Variable] = []
    hypotheses: list[Hypothesis] = []
    used: set[str] = set()

    def bind(name: str) -> None:
        if name in used:
            raise ValueError(f"{name!r} is used before it is bound")

    for group in groups:
        names, sep, type_ = group.partition(":")
        if not sep or not names.split() or not type_.strip():
            raise ValueError(f"unsupported binder ({group})")
        used |= set(_IDENTIFIER.findall(type_))
        for name in names.split():
            bind(name)
            if name.startswith("h"):
                hypotheses.append(Hypothesis(name=name, statement=type_.strip()))
            else:
                variables.append(Variable(name=name, type=type_.strip()))
    while match := _LEADING.match(goal):
        quantifier = Quantifier.UNIVERSAL if match[1] == "∀" else Quantifier.EXISTENTIAL
        bound_type = match[3].strip() if match[3] else None
        used |= set(_IDENTIFIER.findall(bound_type or ""))
        for name in match[2].split():
            bind(name)
            variables.append(Variable(name=name, type=bound_type, quantifier=quantifier))
        goal = goal[match.end() :]
    return CanonicalContent(
        variables=tuple(variables), hypotheses=tuple(hypotheses), goal=goal, context=context
    )


def load_canonical(path: Path) -> dict[str, CanonicalContent]:
    """Load a checked-in file ``{"forms": {task_id: content}}`` of canonical contents."""
    data = json.loads(path.read_text(encoding="utf-8"))
    return {
        task_id: CanonicalContent.model_validate_json(json.dumps(form))
        for task_id, form in data["forms"].items()
    }


CANONICALIZED = "problem.canonicalized"


def canonicalized_payload(form: CanonicalForm) -> JsonObject:
    """Payload of the ``problem.canonicalized`` event that records ``form``."""
    return ProblemCanonicalized(
        problem_id=form.problem_id,
        canonical_form_id=form.id,
        version=form.version,
        content_hash=form.content_hash,
        supersedes_id=form.supersedes_id,
        form=form.model_dump(mode="json"),
    ).model_dump(mode="json")


class CanonicalVersionError(ValueError):
    """A recorded version does not continue the version chain of its problem."""


class CanonicalFormProjection:
    """Versions of the canonical form per problem, rebuilt from ``problem.canonicalized``.

    Other event types are ignored. Versions must arrive in order: version ``n + 1`` supersedes
    version ``n``. Re-applying a recorded version is a no-op, so replays are safe.
    """

    def __init__(self) -> None:
        self._versions: dict[UUID, list[CanonicalForm]] = {}

    def apply(self, event: EventEnvelope) -> None:
        if event.type != CANONICALIZED:
            return
        payload = validate_payload(event)
        assert isinstance(payload, ProblemCanonicalized)
        form = CanonicalForm.model_validate_json(json.dumps(payload.form))
        if (
            form.id != payload.canonical_form_id
            or form.problem_id != payload.problem_id
            or form.version != payload.version
            or form.content_hash != payload.content_hash
            or form.supersedes_id != payload.supersedes_id
        ):
            raise CanonicalVersionError(f"event {event.event_id}: payload fields contradict form")
        chain = self._versions.setdefault(form.problem_id, [])
        if form.version <= len(chain) and chain[form.version - 1] == form:
            return
        previous = chain[-1].id if chain else None
        if form.version != len(chain) + 1 or form.supersedes_id != previous:
            raise CanonicalVersionError(
                f"event {event.event_id}: version {form.version} does not follow version "
                f"{len(chain)} of problem {form.problem_id}"
            )
        chain.append(form)

    def versions(self, problem_id: UUID) -> tuple[CanonicalForm, ...]:
        """All versions of the problem, oldest first; empty if none was recorded."""
        return tuple(self._versions.get(problem_id, ()))

    def current(self, problem_id: UUID) -> CanonicalForm | None:
        chain = self._versions.get(problem_id)
        return chain[-1] if chain else None

    def state(self) -> dict[UUID, tuple[CanonicalForm, ...]]:
        return {pid: tuple(chain) for pid, chain in self._versions.items()}


__all__ = [
    "CANONICALIZED",
    "CanonicalContent",
    "CanonicalForm",
    "CanonicalFormProjection",
    "CanonicalVersionError",
    "Hypothesis",
    "ImmutableFormError",
    "Quantifier",
    "Variable",
    "canonicalized_payload",
    "load_canonical",
    "parse_lean",
    "signature_prop",
]
