"""Export of a counterexample with its conditions, and its exact reproduction (UI §11.2; F-21.10).

``export_counterexample`` reads one counterexample from the events of its run and returns a
self-contained ``CounterexampleExport``: the violated statement with its variable domains, the
exact assignment, the search that found it, the check and the Lean source of the existence proof.
``reproduce`` needs nothing but that file. It evaluates every hypothesis and the claim again with
exact fractions.

A reproduction is a computation and no proof. It never sets a verification status; the status in
the file is what the run recorded, and only a run of the Lean source confirms it.

An exported file may come from someone else. ``reproduce`` therefore trusts nothing in it: it reads
only the conditions and the assignment, and it refuses what would take too long to compute.
"""

import re
from collections.abc import Iterable
from fractions import Fraction
from typing import Literal
from uuid import UUID

from pydantic import AwareDatetime, BaseModel, ConfigDict

from mathlab.core.entities import ArtifactRef, JsonObject
from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import (
    CounterexampleConditions,
    HypothesisCreated,
    HypothesisFormalized,
    SimulationRunCompleted,
    validate_payload,
)
from mathlab.core.lean_context import with_proof
from mathlab.core.provenance import SourceKind, SourceRef
from mathlab.core.status import VerificationStatus
from mathlab.counterexamples import rebuild_counterexamples
from mathlab.refutation import (
    Conjecture,
    RelationValue,
    check_domains,
    evaluate,
    refutation_target,
    relation_weight,
    witness_proof,
)

MAX_FILE_BYTES = 10_000_000
"""Limit for an exported file; a file of the server is a few kilobytes long."""
MAX_CONDITION_CHARACTERS = 5000
"""Limit for all conditions together, checked before parsing: that takes quadratic time."""
MAX_VALUE_DIGITS = 1000
"""Limit for the length of one exact value of the assignment."""
MAX_DIGITS = 100_000
"""Limit for the digits of a computed value, estimated from the size of the relations, with every
power multiplied out, and the longest value of the assignment."""

_NUMBER = re.compile(r"-?[0-9]+(/0*[1-9][0-9]*)?")


class UnknownCounterexampleError(LookupError):
    """The run has no such counterexample."""


class NotReproducibleError(ValueError):
    """The counterexample or the file lacks what a reproduction needs, or exceeds its limits."""


class _Model(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class RecordedCheck(_Model):
    """What the run recorded about the formal check; ``OPEN`` means that there was none."""

    status: VerificationStatus
    verification_result_id: UUID | None = None
    artifact: ArtifactRef | None = None


class LeanWitness(_Model):
    """The existence statement with the assignment as witness, as a complete Lean file."""

    toolchain: str
    source: str


class CounterexampleExport(_Model):
    format: Literal["mathlab.counterexample/1"] = "mathlab.counterexample/1"
    run_id: UUID
    counterexample_id: UUID
    found_at: AwareDatetime
    formal_statement_id: UUID
    hypothesis_id: UUID | None
    """The hypothesis of the run that states the violated statement, if there is one."""
    statement: str
    conditions: CounterexampleConditions
    assignment: JsonObject
    description: str
    source: SourceRef | None
    simulation: SimulationRunCompleted | None
    """Settings of the simulation that sampled the point, without its findings."""
    check: RecordedCheck
    lean: LeanWitness


class Reproduction(_Model):
    statement: str
    assignment: dict[str, str]
    hypotheses: tuple[RelationValue, ...]
    claim: RelationValue
    reproduced: bool
    """The assignment meets every hypothesis and falsifies the claim, computed exactly."""


def _conjecture(conditions: CounterexampleConditions, statement_id: UUID) -> Conjecture:
    variables = {v.symbol: str(v.domain) for v in conditions.variables}
    if len(variables) != len(conditions.variables):
        raise NotReproducibleError("a variable is declared twice")
    return Conjecture(
        statement_id=statement_id,
        variables=variables,
        hypotheses=conditions.hypotheses,
        claim=conditions.claim,
    )


def _assignment(conjecture: Conjecture, values: JsonObject) -> dict[str, Fraction]:
    """The exact value of every variable, in the order of the variables."""
    if set(values) != set(conjecture.variables):
        raise NotReproducibleError("the assignment does not give every variable one value")
    exact = {}
    for name, domain in conjecture.variables.items():
        value = values[name]
        # A float is no exact value, and Fraction would expand "1e999999999".
        if isinstance(value, bool) or not isinstance(value, int | str):
            raise NotReproducibleError(f"the value of {name} is not exact")
        text = str(value)
        if len(text) > MAX_VALUE_DIGITS or _NUMBER.fullmatch(text) is None:
            raise NotReproducibleError(f"the value of {name} is no integer or fraction p/q")
        exact[name] = Fraction(text)
        if domain == "integer" and exact[name].denominator != 1:
            raise NotReproducibleError(f"the value of {name} is no integer")
    return exact


def export_counterexample(
    events: Iterable[EventEnvelope], counterexample_id: UUID
) -> CounterexampleExport:
    """The export of one counterexample from the events of its run.

    Raises:
        UnknownCounterexampleError: If the events have no such counterexample.
        NotReproducibleError: If it was recorded without its conditions (before F-21.10).
    """
    events = list(events)
    view = rebuild_counterexamples(events).get(counterexample_id)
    if view is None:
        raise UnknownCounterexampleError(f"counterexample {counterexample_id} not found")
    if view.conditions is None:
        raise NotReproducibleError(
            f"counterexample {counterexample_id} was recorded without its conditions"
        )
    found = view.counterexample
    conjecture = _conjecture(view.conditions, found.formal_statement_id)
    target = refutation_target(conjecture, problem_id=view.run_id, created_at=found.created_at)
    proof = witness_proof(conjecture, _assignment(conjecture, found.assignment))
    imports = "".join(f"import {name}\n" for name in target.imports)
    return CounterexampleExport(
        run_id=view.run_id,
        counterexample_id=found.id,
        found_at=found.created_at,
        formal_statement_id=found.formal_statement_id,
        hypothesis_id=_hypothesis(events, found.formal_statement_id),
        statement=conjecture.text,
        conditions=view.conditions,
        assignment=found.assignment,
        description=found.description,
        source=found.source,
        simulation=_simulation(events, found.source),
        check=RecordedCheck(
            status=view.verification_status,
            verification_result_id=view.verification_result_id,
            artifact=view.verification_artifact,
        ),
        lean=LeanWitness(
            toolchain=target.toolchain, source=f"{imports}\n{with_proof(target.lean_code, proof)}\n"
        ),
    )


def _hypothesis(events: Iterable[EventEnvelope], statement_id: UUID) -> UUID | None:
    """The hypothesis formalized as ``statement_id``, else the one that carries this id itself."""
    created = None
    for event in events:
        payload = validate_payload(event)
        if isinstance(payload, HypothesisFormalized):
            if payload.formal_statement_id == statement_id:
                return payload.hypothesis_id
        elif isinstance(payload, HypothesisCreated) and payload.hypothesis_id == statement_id:
            created = payload.hypothesis_id
    return created


def _simulation(
    events: Iterable[EventEnvelope], source: SourceRef | None
) -> SimulationRunCompleted | None:
    """The simulation ``source`` names as ``tool@version#run id``."""
    if source is None or source.kind is not SourceKind.SIMULATION:
        return None
    run_id = source.identifier.rpartition("#")[2]
    for event in events:
        payload = validate_payload(event)
        if isinstance(payload, SimulationRunCompleted) and str(payload.simulation_run_id) == run_id:
            return payload.model_copy(update={"findings": {}})
    return None


def _check_size(conditions: CounterexampleConditions) -> None:
    texts = [v.symbol for v in conditions.variables] + [*conditions.hypotheses, conditions.claim]
    # Every entry counts at least one character, so the limit bounds their number as well.
    if sum(len(text) + 1 for text in texts) > MAX_CONDITION_CHARACTERS:
        raise NotReproducibleError("the conditions are too long")


def reproduce(export: CounterexampleExport) -> Reproduction:
    """Evaluate the conditions of ``export`` at its assignment, exactly.

    Raises:
        NotReproducibleError: If the file holds no supported conditions or no exact assignment, or
            if they exceed ``MAX_CONDITION_CHARACTERS`` or ``MAX_DIGITS``.
    """
    try:
        _check_size(export.conditions)
        conjecture = _conjecture(export.conditions, export.formal_statement_id)
        env = _assignment(conjecture, export.assignment)
        formal = check_domains(conjecture)
        weight = sum(map(relation_weight, (*formal.hypotheses, formal.claim)))
        if weight * max(len(str(value)) for value in env.values()) > MAX_DIGITS:
            raise NotReproducibleError("the conditions are too large to compute")
        hypotheses, claim = evaluate(formal, env)
    except NotReproducibleError:
        raise
    except (ValueError, RecursionError) as error:  # RefutationError is a ValueError
        raise NotReproducibleError(f"the conditions cannot be evaluated: {error}") from error
    return Reproduction(
        statement=conjecture.text,
        assignment={name: str(value) for name, value in env.items()},
        hypotheses=hypotheses,
        claim=claim,
        reproduced=formal.violates(env),
    )


__all__ = [
    "CounterexampleExport",
    "NotReproducibleError",
    "Reproduction",
    "UnknownCounterexampleError",
    "export_counterexample",
    "reproduce",
]
