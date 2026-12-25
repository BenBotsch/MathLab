"""Explanations of both depths for the golden tasks (F-13.02).

For every task the tactic generator proves the target in ``BLIND_REDISCOVERY`` like the golden
suite, the steps of the archived proof are extracted (F-13.01) and the Explanation Agent writes
both depths. ``main`` needs the Lean image and the Claude CLI and writes one JSON file per task.
A task with a file is skipped, so an interrupted run resumes.

Texts of holdout tasks stay in the artifact store only: they describe solutions the repository
must not show (ARCH §16.4).
"""

import argparse
import asyncio
import shutil
import subprocess
from collections.abc import Callable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict

from mathlab.agents.explanation_agent import Depth, ExplanationAgent, load_explanation
from mathlab.benchmarks.golden_suite import confirm_task, prepare_run
from mathlab.core.attempt_protocol import AttemptBudget
from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import ExplanationCreated, ProofStepVerified, validate_payload
from mathlab.engines.lean_check import LeanChecker, TargetLookup
from mathlab.engines.verification_archive import archived_result
from mathlab.model_adapter import ClaudeCliAdapter, ModelAdapter
from mathlab.orchestrator import AgentTask, Orchestrator
from mathlab.problems.golden import GOLDEN_M1, REPO_ROOT, GoldenTask, load_golden
from mathlab.proofs.claims import Paragraph
from mathlab.proofs.proof_steps import StepRunner, extract_steps, run_extraction
from mathlab.storage.artifacts import ArtifactStore, FileSystemArtifactStore
from mathlab.storage.events import EventDraft

REPORT_DIR = REPO_ROOT / "benchmarks" / "reports" / "explanations-m5"
BUDGET = AttemptBudget(model_calls=6, tokens=None, runtime_seconds=1800)


class StoredExplanation(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    depth: Depth
    version: int
    explanation_id: UUID
    artifact: str
    """Content reference of the ``Explanation`` artifact."""
    model_version: str
    prompt_version: str
    referenced: int
    """Paragraphs that name a step, a lemma or the statement."""
    unproven: int
    text: str | None
    """``None`` for a holdout task."""
    paragraphs: tuple[Paragraph, ...] | None
    """``None`` for a holdout task."""


class TaskExplanations(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    task_id: str
    statement_hash: str
    verification_result_id: UUID
    created_at: datetime
    explanations: tuple[StoredExplanation, ...]


class _Sink:
    def __init__(self) -> None:
        self.events: list[EventEnvelope] = []

    def append(self, draft: EventDraft) -> EventEnvelope:
        event = EventEnvelope(sequence=len(self.events) + 1, **draft.model_dump())
        validate_payload(event)
        self.events.append(event)
        return event


def explain_task(
    task: GoldenTask,
    model: ModelAdapter,
    checkers: Callable[[TargetLookup], LeanChecker],
    store: ArtifactStore,
    *,
    model_name: str,
    runner: StepRunner = run_extraction,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
) -> TaskExplanations | None:
    """Prove ``task`` and explain the proof; ``None`` if no proof was accepted."""
    target = confirm_task(task, now())
    checker = checkers({target.id: target}.get)
    run, agents, start = prepare_run(
        task.id, target, model, checker, store, BUDGET, model_name, uuid4(), now
    )
    sink = _Sink()
    asyncio.run(Orchestrator(run, sink, agents, clock=now).execute([start]))
    verified = [e for e in sink.events if e.type == "proof.step.verified"]
    if not verified:
        return None
    proof = verified[0]
    archived = validate_payload(proof)
    assert isinstance(archived, ProofStepVerified) and archived.artifact is not None
    result = archived_result(store, archived.artifact, created_at=proof.timestamp)
    steps = extract_steps(store, result, runner=runner)
    explainer = ExplanationAgent(model, store, model_name=model_name)
    explain = AgentTask(
        task_id=f"{task.id}-explain",
        agent_id="explanation",
        input={
            "natural_statement": task.natural_statement,
            "steps": steps.model_dump(mode="json"),
        },
    )
    second = _Sink()
    asyncio.run(Orchestrator(run, second, {"explanation": explainer}, clock=now).execute([explain]))
    stored = []
    for event in second.events:
        payload = validate_payload(event)
        if isinstance(payload, ExplanationCreated):
            found = load_explanation(store, payload)
            referenced = sum(1 for p in found.paragraphs if p.references)
            stored.append(
                StoredExplanation(
                    depth=payload.depth,
                    version=payload.version,
                    explanation_id=payload.explanation_id,
                    artifact=str(event.payload["artifact"]),
                    model_version=payload.model_version,
                    prompt_version=payload.prompt_version,
                    referenced=referenced,
                    unproven=len(found.paragraphs) - referenced,
                    text=None if task.holdout else found.text,
                    paragraphs=None if task.holdout else found.paragraphs,
                )
            )
    if len(stored) != 2:
        return None
    return TaskExplanations(
        task_id=task.id,
        statement_hash=target.statement_hash,
        verification_result_id=result.id,
        created_at=now(),
        explanations=tuple(stored),
    )


def main(argv: Sequence[str] | None = None) -> int:
    """Explain the golden tasks with the Lean image and the Claude CLI."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--image", required=True, help="Lean image, e.g. mathlab-lean:latest")
    parser.add_argument("--artifacts", type=Path, required=True)
    parser.add_argument("--model", required=True)
    parser.add_argument("--cli", default=shutil.which("claude"), help="Claude CLI executable")
    parser.add_argument("--output", type=Path, default=REPORT_DIR)
    parser.add_argument("--task", action="append", help="only these task ids")
    args = parser.parse_args(argv)

    cli = args.cli
    if cli is None:
        parser.error("the Claude CLI is not installed")
    version = subprocess.run(
        [cli, "--version"], capture_output=True, text=True, check=True
    ).stdout.split()[0]
    model = ClaudeCliAdapter(version, executable=cli)
    store = FileSystemArtifactStore(args.artifacts)
    args.output.mkdir(parents=True, exist_ok=True)
    failed = []
    for task in load_golden(GOLDEN_M1).tasks:
        path = args.output / f"{task.id}.json"
        if (args.task and task.id not in args.task) or path.exists():
            continue
        found = explain_task(
            task,
            model,
            lambda targets: LeanChecker(args.image, targets=targets),
            store,
            model_name=args.model,
        )
        if found is None:
            failed.append(task.id)
        else:
            path.write_text(found.model_dump_json(indent=2) + "\n", encoding="utf-8")
        print(task.id, "failed" if found is None else "explained", flush=True)
    print("failed:", ", ".join(failed) or "none")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
