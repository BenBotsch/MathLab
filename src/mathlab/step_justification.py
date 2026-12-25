"""Why one step of a checked proof is valid (F-13.06, ARCH §14.3).

The answer is read from the derivation stored in a report version, so no Lean runs for it. It
names what the step relies on: hypotheses, theorems and other steps. Each dependency carries a
status, and only the archived check of the whole proof makes one ``VERIFIED``; without that
confirmation everything is marked ``NOT_VERIFIED``.
"""

from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict

from mathlab.core.status import VerificationStatus
from mathlab.proof_report import ProofReport, ProofSection
from mathlab.proofs.proof_steps import Concept, Premise, ProofStep


class DependencyStatus(StrEnum):
    VERIFIED = "VERIFIED"
    """Part of a proof the archived check confirms."""
    ASSUMPTION = "ASSUMPTION"
    """A hypothesis of the target statement: assumed by it, not proven."""
    INTRODUCED = "INTRODUCED"
    """Introduced by a step: assumed in this part of the proof (``intro``, ``by_contra``, a case)
    or derived there (``have``). The record does not say which, so it counts as neither."""
    AXIOM = "AXIOM"
    """An axiom the confirmed proof is allowed to use: accepted, not proven."""
    NOT_VERIFIED = "NOT_VERIFIED"
    """No proof of it is confirmed."""


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class HypothesisDependency(_Model):
    name: str
    type: str
    introduced_by: int | None
    """Index of the step the hypothesis comes from; ``None`` if the statement provides it."""
    status: DependencyStatus


class PremiseDependency(_Model):
    name: str
    type: str
    module: str | None
    """Library module; ``None`` if the proof itself declares it."""
    cited: bool
    """Written in the source; such a name is listed even if the proof term may not use it."""
    status: DependencyStatus


class StepDependency(_Model):
    index: int
    tactic: str
    text: str
    status: DependencyStatus


class StepJustification(_Model):
    verification_result_id: UUID
    index: int
    tactic: str
    text: str
    goals: tuple[str, ...]
    """The goals the step works on."""
    status: DependencyStatus
    hypotheses: tuple[HypothesisDependency, ...]
    premises: tuple[PremiseDependency, ...]
    builds_on: tuple[StepDependency, ...]
    """Earlier steps that opened its goal or gave it a hypothesis."""
    closed_by: tuple[StepDependency, ...]
    """Later steps that prove the goals this step opened."""
    definitions: tuple[Concept, ...]
    """Context without a status: definitions and concepts of the whole proof."""


class UnknownStepError(LookupError):
    """The report version has no such proof, derivation or step."""


def _confirmed(proof: ProofSection) -> bool:
    check = proof.verification
    return check.status is VerificationStatus.VERIFIED and check.archive_confirms is True


def _premise_status(premise: Premise, proof: ProofSection) -> DependencyStatus:
    if not _confirmed(proof) or premise.name == "sorryAx":
        return DependencyStatus.NOT_VERIFIED
    if premise.kind != "axiom":
        return DependencyStatus.VERIFIED
    # A name can be written in the source without being part of the checked proof term.
    report = proof.verification.axioms
    if report is None or premise.name not in report.axioms:
        return DependencyStatus.NOT_VERIFIED
    return DependencyStatus.AXIOM


def justify_step(
    report: ProofReport, verification_result_id: UUID, index: int
) -> StepJustification:
    """What step ``index`` of one proof of ``report`` relies on.

    Raises:
        UnknownStepError: If the version has no such proof, no derivation of it or no such step.
    """
    proof = next(
        (p for p in report.content.proofs if p.verification_result_id == verification_result_id),
        None,
    )
    if proof is None:
        raise UnknownStepError(f"the report has no proof {verification_result_id}")
    if proof.derivation is None:
        raise UnknownStepError(f"the report has no derivation of proof {verification_result_id}")
    steps = {step.index: step for step in proof.derivation.steps}
    if index not in steps:
        raise UnknownStepError(f"proof {verification_result_id} has no step {index}")
    step = steps[index]
    confirmed = _confirmed(proof)
    checked = DependencyStatus.VERIFIED if confirmed else DependencyStatus.NOT_VERIFIED

    def dependency(other: int) -> StepDependency:
        found: ProofStep | None = steps.get(other)
        if found is None:  # a gap in the record is shown, not skipped
            return StepDependency(
                index=other, tactic="", text="", status=DependencyStatus.NOT_VERIFIED
            )
        return StepDependency(index=other, tactic=found.tactic, text=found.text, status=checked)

    def hypothesis_status(introduced_by: int | None) -> DependencyStatus:
        if not confirmed or (introduced_by is not None and introduced_by not in steps):
            return DependencyStatus.NOT_VERIFIED
        return DependencyStatus.ASSUMPTION if introduced_by is None else DependencyStatus.INTRODUCED

    return StepJustification(
        verification_result_id=verification_result_id,
        index=step.index,
        tactic=step.tactic,
        text=step.text,
        goals=tuple(goal.target for goal in step.goals_before),
        status=checked,
        hypotheses=tuple(
            HypothesisDependency(
                name=h.name,
                type=h.type,
                introduced_by=h.introduced_by,
                status=hypothesis_status(h.introduced_by),
            )
            for h in step.hypotheses
        ),
        premises=tuple(
            PremiseDependency(
                name=p.name,
                type=p.type,
                module=p.module,
                cited=p.cited,
                status=_premise_status(p, proof),
            )
            for p in step.premises
        ),
        builds_on=tuple(dependency(i) for i in step.depends_on),
        closed_by=tuple(dependency(i) for i in step.proved_by),
        definitions=proof.derivation.concepts,
    )
