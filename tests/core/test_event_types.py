"""Event type catalogue (F-02.02)."""

import json
from pathlib import Path
from typing import Any
from uuid import UUID, uuid4

import pytest
from pydantic import ValidationError

from mathlab.core.contracts import FailureCode
from mathlab.core.event import EventEnvelope
from mathlab.core.event_types import (
    EVENT_PAYLOADS,
    ProofStepRejected,
    RunCompleted,
    UnknownEventTypeError,
    render_reference,
    validate_payload,
)
from mathlab.core.fidelity import FidelityItem
from mathlab.core.run import RunStatus
from mathlab.testing.events import (
    attempt_finished,
    attempt_started,
    step_proposed,
    step_rejected,
    step_verified,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
U = "00000000-0000-4000-8000-0000000000"

ARCH_9_4 = [
    "problem.created",
    "problem.formalized",
    "strategy.selected",
    "proof.attempt.started",
    "proof.step.accepted",
    "proof.step.rejected",
    "lemma.discovered",
    "lemma.verified",
    "counterexample.found",
    "proof.completed",
    "proof.verification.failed",
    "experiment.completed",
    "knowledge.updated",
    "model.trained",
]
UI_8_1 = [
    "agent.started",
    "hypothesis.created",
    "strategy.selected",
    "proof.branch.created",
    "proof.goal.created",
    "proof.step.proposed",
    "proof.step.verified",
    "proof.step.rejected",
    "lemma.verified",
    "symbolic.calculation.completed",
    "simulation.sample.received",
    "visualization.published",
    "counterexample.found",
    "budget.updated",
    "run.paused",
    "run.completed",
]

WORKFLOW_HASH = "sha256:" + "a" * 64

EXAMPLES: dict[str, dict[str, Any]] = {
    "agent.tool.called": {
        "agent_id": "tactic_generator",
        "execution_id": U + "01",
        "call_id": U + "02",
        "tool": "lean.verify",
        "parameters": {"kind": "STEP"},
    },
    "agent.tool.finished": {
        "agent_id": "tactic_generator",
        "execution_id": U + "01",
        "call_id": U + "02",
        "tool": "lean.verify",
        "ok": True,
        "tokens_used": 420,
    },
    "reference_solution.denied": {
        "agent_id": "tactic_generator",
        "execution_id": U + "01",
        "mode": "BLIND_REDISCOVERY",
    },
    "resource.used": {
        "agent_id": "tactic_generator",
        "execution_id": U + "01",
        "kind": "lemma",
        "reference": "Nat.add_comm",
    },
    "quota.exceeded": {
        "scope": "AGENT",
        "resource": "cost",
        "limit": 0.5,
        "used": 0.6,
        "agent_id": "tactic_generator",
        "execution_id": U + "01",
    },
    "usage.recorded": {
        "agent_id": "tactic_generator",
        "execution_id": U + "01",
        "operation": "model.complete",
        "model": "claude-test",
        "input_tokens": 120,
        "output_tokens": 30,
        "cpu_seconds": 0.5,
    },
    "agent.result.reported": {
        "message": {
            "task_id": "TASK-1042",
            "agent": "induction_prover",
            "status": "PARTIAL_SUCCESS",
            "method": "mathematical_induction",
            "verification": {"base_case": "UNRESOLVED"},
            "evidence_ids": [],
            "generated_lemmas": [],
            "remaining_goals": 1,
            "recommended_next_action": None,
        },
        "downgraded_parts": ["base_case"],
    },
    "problem.created": {"problem_id": U + "01", "title": "Odd sums"},
    "source.imported": {
        "source_id": U + "04",
        "kind": "PAPER",
        "title": "On sequences",
        "document": "sha256:" + "0" * 64,
        "media_type": "application/x-latex",
    },
    "run.start.rejected": {
        "title": "g08",
        "resource": "cost",
        "limit": 1.0,
        "reserved": 0.8,
        "requested": 0.5,
        "reason": "user quota for cost is 1",
        "started_by": "local",
        "started_by_role": "ADMIN",
    },
    "configuration.changed": {
        "kind": "PROFILE",
        "name": "default",
        "version": 2,
        "content_hash": "sha256:" + "0" * 64,
        "previous_version": 1,
        "changed_by": "local",
        "changed_by_role": "ADMIN",
    },
    "problem.ambiguity.recorded": {
        "ambiguity_id": U + "05",
        "problem_id": U + "01",
        "excerpt": "n - 1 < n",
        "readings": [
            {"label": "NAT", "interpretation": "n : Nat"},
            {"label": "INT", "interpretation": "n : Int"},
        ],
        "relevant": True,
        "rationale": "Für n = 0 unterscheiden sich die Lesarten.",
    },
    "problem.ambiguity.resolved": {
        "resolution_id": U + "06",
        "ambiguity_id": U + "05",
        "problem_id": U + "01",
        "chosen": "INT",
        "reviewer": "reviewer-1",
    },
    "statement.fidelity.reviewed": {
        "fidelity_review_id": U + "04",
        "formal_statement_id": U + "02",
        "statement_hash": "sha256:" + "0" * 64,
        "reviewer": "reviewer-1",
        "checklist": {item: True for item in FidelityItem},
        "approved": True,
    },
    "problem.canonicalized": {
        "problem_id": U + "01",
        "canonical_form_id": U + "03",
        "version": 1,
        "content_hash": "sha256:" + "0" * 64,
        "form": {"goal": "n + 0 = n"},
    },
    "problem.candidate.checked": {
        "problem_id": U + "01",
        "canonical_form_id": U + "03",
        "lean_code": "theorem t (n : Nat) : n + 0 = n",
        "status": "SEMANTIC_MISMATCH",
        "findings": ["GOAL: goal uses < where the original states ≤"],
    },
    "problem.formalized": {
        "problem_id": U + "01",
        "formal_statement_id": U + "02",
        "statement_hash": "sha256:" + "0" * 64,
    },
    "problem.classified": {
        "problem_id": U + "01",
        "domain": "number_theory",
        "methods": ["mathematical_induction"],
        "complexity": 2,
        "classifier": "rules",
        "classifier_version": "1",
    },
    "problem.variant.created": {
        "problem_id": U + "01",
        "variant_id": U + "02",
        "kind": "SPECIALIZATION",
        "variant": {"id": U + "02"},
    },
    "strategy.selected": {"method": "proof.induction.natural_numbers"},
    "proof.attempt.started": attempt_started(
        UUID(U + "03"), problem_id=U + "01", formal_statement_id=U + "02"
    ),
    "proof.attempt.finished": attempt_finished(UUID(U + "03")),
    "run.postprocessed": {
        "final_status": "COMPLETED",
        "metrics": {"proof_attempts": 1},
        "alternatives": [
            {
                "attempt_id": U + "03",
                "method": "proof.induction.natural_numbers",
                "verification_status": "VERIFIED",
                "valid_steps": 1,
                "invalid_steps": 0,
                "steps": 1,
            }
        ],
        "knowledge_entry_ids": [],
        "knowledge_skipped": [],
        "negative_evidence": [],
        "replay_marked": [U + "03"],
    },
    "run.postprocessing.recorded": {
        "source_run_id": U + "99",
        "result": {"step": "replay", "marked": [U + "03"], "already_marked": []},
    },
    "run.knowledge.ingested": {"knowledge_entry_ids": [U + "18"], "knowledge_skipped": []},
    "report.created": {
        "report_id": U + "16",
        "version": 1,
        "artifact": "sha256:" + "a" * 64,
        "covered_sequence": 9,
        "verification_result_ids": [U + "17"],
        "complete": True,
    },
    "explanation.created": {
        "explanation_id": U + "19",
        "verification_result_id": U + "17",
        "depth": "BEGINNER",
        "version": 1,
        "artifact": "sha256:" + "a" * 64,
        "model_version": "m1",
        "prompt_version": "explanation-v1",
    },
    "proof.tactic.checked": {
        "step_id": U + "06",
        "attempt_id": U + "05",
        "index": 0,
        "tactic": "simp",
        "goals_before": ["n : Nat\n⊢ n + 0 = n"],
        "goals_after": [],
        "checker": "lean-repl",
        "checker_version": "v4.36.0",
    },
    "replay.data.marked": {
        "attempt_id": U + "03",
        "marker": "replay-marker/1",
        "agent_id": "search",
        "model_name": "m",
        "model_version": "1",
        "prompt_version": "p1",
        "problem_id": U + "01",
        "formal_statement_id": U + "02",
        "verification_status": "OPEN",
        "sft_eligible": False,
    },
    "proof.branch.created": {"branch_id": U + "04"},
    "proof.goal.created": {"proof_node_id": U + "05", "goal": "n + 0 = n"},
    "proof.expansion.created": {
        "expansion_id": U + "06",
        "goal_node_id": U + "05",
        "action_kind": "CASE_SPLIT",
        "action": "rcases h with h | h",
    },
    "proof.goal.abandoned": {
        "proof_node_id": U + "05",
        "failed_node_id": U + "06",
        "reason": "a sibling subgoal failed",
    },
    "proof.critique.reported": {
        "statement_id": U + "02",
        "findings": [{"kind": "GAP", "message": "the proof contains sorry", "source": "rule"}],
    },
    "research.plan.created": {
        "plan_id": U + "0a",
        "statement_id": U + "02",
        "mode": "CONJECTURE_RESEARCH",
        "goal": "x > 1 → x ** 2 > x",
        "hypotheses": [
            {"hypothesis_id": U + "02", "statement": "x > 1 → x ** 2 > x", "source": "target"}
        ],
        "questions": [
            {
                "question": "Can the statement be stated precisely?",
                "hypothesis_id": U + "02",
                "step": "FORMULATE",
                "model_calls": 1,
                "runtime_seconds": 60,
                "source": "rule",
            }
        ],
        "risks": [
            {"description": "numerical support is evidence", "severity": "MEDIUM", "source": "rule"}
        ],
        "budget": {"model_calls": 4, "runtime_seconds": 600},
    },
    "knowledge.retrieved": {
        "goal": "a + b = b + a",
        "stages": ["EXACT"],
        "data_version": "sha256:" + "0" * 64,
        "premises": [],
    },
    "knowledge.experience.recalled": {
        "attempt_id": U + "03",
        "memory_hash": "sha256:" + "0" * 64,
        "embedder": "qwen3-embedding:0.6b@0123456789ab",
        "successes_requested": 2,
        "failures_requested": 2,
        "entries": [],
    },
    "proof.relation.added": {
        "relation": "REFUTES",
        "source_id": U + "07",
        "target_node_id": U + "05",
    },
    "proof.step.proposed": step_proposed(UUID(U + "06"), UUID(U + "03")),
    "proof.step.accepted": {"step_id": U + "06"},
    "proof.step.verified": step_verified(UUID(U + "06"), UUID(U + "07")),
    "proof.step.rejected": step_rejected(UUID(U + "06"), failure_code="TYPE_ERROR"),
    "proof.expansion.checked": {
        "expansion_id": U + "20",
        "subgoal_node_ids": [U + "05"],
        "verification_result_id": U + "07",
    },
    "lemma.discovered": {"lemma_id": U + "08", "name": "aux"},
    "lemma.verified": {"lemma_id": U + "08", "verification_result_id": U + "07"},
    "hypothesis.created": {"hypothesis_id": U + "09", "statement": "n^2 is a sum of odds"},
    "hypothesis.formalized": {
        "hypothesis_id": U + "09",
        "formal_statement_id": U + "02",
        "lean_code": "theorem t : True",
    },
    "hypothesis.level.changed": {
        "hypothesis_id": U + "09",
        "from_level": "NUMERICALLY_SUPPORTED",
        "to_level": "UNRESOLVED",
        "reason": "the checker rejected all proof attempts",
    },
    "counterexample.found": {"counterexample_id": U + "10", "formal_statement_id": U + "02"},
    "counterexample.checked": {
        "counterexample_id": U + "10",
        "verification_status": "VERIFIED",
        "verification_result_id": U + "07",
    },
    "symbolic.calculation.completed": {
        "operation": "simplify",
        "expression": "x + 0",
        "result": "x",
    },
    "symbolic.reconstruction.completed": {
        "evidence_id": U + "12",
        "formal_statement_id": U + "02",
        "statement_id": U + "13",
        "statement_hash": "sha256:abc",
        "attempts": 1,
        "tactic": "by ring",
        "epistemic_level": "FORMALLY_VERIFIED",
        "verification_result_id": U + "07",
    },
    "simulation.run.completed": {
        "simulation_run_id": U + "11",
        "experiment": "scan",
        "parameters": {"expression": "x**2 - 2", "variable": "x", "range": [0, 3]},
        "seed": 7,
        "precision": "float64",
        "tolerance": 1e-9,
        "tool_version": "numpy@2.3.4",
        "model_version": "m@1",
        "findings": {"sign_changes": [{"between": [1.41, 1.42]}]},
    },
    "simulation.sample.received": {
        "simulation_run_id": U + "11",
        "sample_index": 0,
        "values": {"n": 3, "sum": 9},
    },
    "visualization.published": {
        "visualization_id": U + "14",
        "kind": "equation",
        "title": "Summe der ersten n Zahlen",
        "epistemic_level": "SYMBOLICALLY_DERIVED",
        "equation": "\\sum_{k=1}^n k = \\frac{n(n+1)}{2}",
    },
    "proof.completed": {"attempt_id": U + "03", "verification_result_id": U + "07"},
    "proof.verification.failed": {"attempt_id": U + "03", "failure_code": "MISSING_LEMMA"},
    "proof.verification.revoked": {
        "verification_result_id": U + "07",
        "artifact": "sha256:" + "a" * 64,
        "recheck": "sha256:" + "b" * 64,
        "reason": "the recheck rejects the proof",
    },
    "experiment.completed": {"experiment_id": U + "12", "summary": {"solved": 1}},
    "knowledge.updated": {"entity_id": U + "08", "entity_type": "Lemma", "entity_version": 2},
    "model.trained": {"model_version_id": U + "13"},
    "agent.started": {
        "agent_id": "induction-agent-01",
        "agent_version": "0.1.0",
        "execution_id": U + "14",
    },
    "budget.updated": {"model_calls_used": 3, "tokens_used": 1200, "runtime_seconds_used": 4.5},
    "branch.investigation.requested": {
        "branch_id": U + "03",
        "parent_branch_id": U + "01",
        "proof_node_id": U + "04",
        "task_id": "investigate-1",
        "agent_id": "local_prover",
        "strategy": "algebraic_lemmas",
        "max_runtime_seconds": 900,
        "model_profile": "local_prover",
        "reason": "induction step stalls",
    },
    "hint.added": {
        "hint_id": U + "15",
        "version": 1,
        "artifact": "sha256:" + "a" * 64,
        "proof_node_id": U + "04",
        "author": {"kind": "HUMAN", "identifier": "alice"},
        "command_id": "cmd-1",
    },
    "human.escalation.requested": {
        "escalation_id": U + "07",
        "proof_node_id": U + "04",
        "agent_id": "formalizer",
        "execution_id": U + "14",
        "reason_code": "AMBIGUOUS_FORMALIZATION",
        "reason": "n - 1 < n holds over Int but not as stated over Nat",
    },
    "human.escalation.resolved": {
        "escalation_id": U + "07",
        "proof_node_id": U + "04",
        "resolution": "Read n as an integer.",
    },
    "lemma.recheck.requested": {
        "lemma_id": U + "05",
        "origin_execution_id": U + "14",
        "origin_verification_result_id": U + "06",
        "task_id": "lemma-recheck-1",
        "agent_id": "verifier",
        "reason": "Mathlib update",
    },
    "experiment.version.requested": {
        "origin_simulation_run_id": U + "0b",
        "origin_execution_id": U + "14",
        "version": 2,
        "changes": {"seed": 8, "parameters": {"samples": 20}},
        "task_id": "experiment-version-1",
        "agent_id": "experimental",
        "reason": "more points",
    },
    "agent.follow_up.requested": {
        "origin_execution_id": U + "14",
        "origin_agent_id": "induction-agent-01",
        "origin_task_id": "t1",
        "task_id": "follow-up-1",
        "agent_id": "local_prover",
        "model_profile": "local_prover",
        "instruction": "try strong induction",
        "instruction_version": 1,
        "reason": "compare models",
    },
    "proof.node.assessed": {
        "proof_node_id": U + "01",
        "estimated_solvability": 0.7,
        "estimator": "fake-model",
        "basis": "MODEL_ESTIMATE",
    },
    "branch.prioritized": {
        "branch_id": U + "01",
        "old_priority": "NORMAL",
        "new_priority": "HIGH",
        "old_budget": [
            {"branch_id": U + "01", "iterations": 10},
            {"branch_id": U + "02", "iterations": 10},
        ],
        "new_budget": [
            {"branch_id": U + "01", "iterations": 13},
            {"branch_id": U + "02", "iterations": 6},
        ],
        "reason": "promising",
    },
    "run.created": {
        "problem_id": str(uuid4()),
        "title": "g08",
        "mode": "BLIND_REDISCOVERY",
        "max_model_calls": 4,
        "max_runtime_seconds": 60,
        "natural_statement": "The sum of the first n odd numbers is n^2.",
        "statement_id": str(uuid4()),
        "statement_hash": "sha256:" + "a" * 64,
        "lean_code": "theorem odd_sum (n : Nat) : True",
    },
    "run.paused": {"reason": "user request"},
    "run.resumed": {},
    "command.accepted": {
        "command": {
            "command_id": "cmd-00119",
            "command_type": "run.pause",
            "requested_by": "user",
            "expected_state_version": 35,
            "parameters": {"reason": "review"},
        },
        "run_status": "PAUSED",
    },
    "workflow.run.started": {
        "workflow": {
            "name": "verification",
            "version": 1,
            "content_hash": WORKFLOW_HASH,
        },
        "environment_fingerprint": WORKFLOW_HASH,
        "seed": 7,
        "mode": "BLIND_REDISCOVERY",
    },
    "workflow.step.started": {"step": "check", "visit": 1, "seed": 42},
    "workflow.step.finished": {
        "step": "check",
        "visit": 1,
        "result": "SUCCEEDED",
        "next_step": "accepted",
    },
    "workflow.run.finished": {"reason": "END_REACHED", "outcome": "SUCCESS", "step": "accepted"},
    "command.rejected": {
        "command": {
            "command_id": "cmd-00120",
            "command_type": "proof_node.set_verified",
            "requested_by": "user",
            "expected_state_version": 36,
            "proof_node_id": U + "10",
        },
        "error": "VALIDATION_ERROR",
        "reason": "unknown command type",
    },
    "agent.status.changed": {
        "agent_id": "induction-agent-01",
        "execution_id": U + "14",
        "status": "FAILED",
        "reason": "RuntimeError: crashed",
    },
    "run.completed": {"final_status": "COMPLETED"},
}


def envelope(event_type: str, payload: dict[str, Any]) -> EventEnvelope:
    data = {
        "event_id": U + "99",
        "sequence": 1,
        "timestamp": "2026-11-23T12:00:00Z",
        "type": event_type,
        "schema_version": 1,
        "run_id": U + "98",
        "trace_id": U + "97",
        "payload": payload,
    }
    return EventEnvelope.model_validate_json(json.dumps(data))


EXTENSIONS = [
    "hypothesis.formalized",  # F-17.14, formal statement, domains and theorems of a hypothesis
    "hypothesis.level.changed",  # F-25.07, path of a conjecture through the epistemic levels
    "proof.verification.revoked",  # F-04.26, a later recheck rejected a verified result
    "run.postprocessed",  # F-09.06, Workflow D after every run
    "run.postprocessing.recorded",  # F-22.11, step of Workflow D executed as a run
    "run.knowledge.ingested",  # F-10.20, repeated knowledge ingestion
    "report.created",  # F-13.04, versions of the proof report
    "explanation.created",  # F-13.02, versions of the explanation of a proof
    "proof.tactic.checked",  # F-12.06, Lean feedback per tactic
    "replay.data.marked",  # F-12.08, replay marker per attempt
    "proof.attempt.finished",  # F-09.01, rebuilds an ARCH §9.1 attempt
    "agent.result.reported",  # F-07.02, logs an ARCH §6.3 agent message
    "counterexample.checked",  # F-05.07, exact re-check of ARCH §7.5
    "agent.status.changed",  # F-07.03, orchestrator state changes
    "run.resumed",  # F-07.03, a paused run continues
    "proof.expansion.created",  # F-08.02, AND node of the proof hypergraph
    "proof.expansion.checked",  # F-08.22, the checker returned the subgoals of a split
    "branch.investigation.requested",  # F-20.04, UI §10.3 new linked attempt
    "hint.added",  # F-20.05, UI §5.3/§10.1 mathematical hint as versioned artifact
    "agent.follow_up.requested",  # F-20.06, UI §5.3/§10.1 follow-up task and alternative model
    "lemma.recheck.requested",  # F-20.07, UI §10.1 new verification run of a lemma
    "experiment.version.requested",  # F-20.08, UI §10.1 new experiment version, changed settings
    "human.escalation.requested",  # F-20.11, ARCH §21 an agent asks a person
    "human.escalation.resolved",  # F-20.11, UI §10 a person answers an escalation
    "proof.node.assessed",  # F-16.10, UI §4.2 estimated solvability of a proof node
    "branch.prioritized",  # F-20.03, UI §10.1 budget redistribution by branch priority
    "proof.goal.abandoned",  # F-08.06, backtracking leaves abandoned goals visible
    "knowledge.retrieved",  # F-07.11, lookup of the Knowledge Agent
    "knowledge.experience.recalled",  # F-25.11, experience shown to the Tactic Generator
    "proof.critique.reported",  # F-07.10, independent review by the Critic Agent
    "research.plan.created",  # F-07.12, research plan of the Research Agent
    "proof.relation.added",  # F-08.02, DEPENDS_ON, REUSES and REFUTES of UI §4.1
    "command.accepted",  # F-14.04, audit event of the Control API
    "command.rejected",  # F-14.04, audit event of the Control API
    "run.created",  # F-14.18, header data of a run
    "agent.tool.called",  # F-18.02, last tool call of the agent card
    "agent.tool.finished",  # F-18.02, open tool results of the agent card
    "reference_solution.denied",  # F-11.02, refused reference access in a blind mode
    "resource.used",  # F-11.02, external resources of a run
    "usage.recorded",  # F-23.05, resources and cost per call
    "quota.exceeded",  # F-24.06, early stopping at a quota
    "problem.canonicalized",  # F-03.10, versions of the canonical form
    "statement.fidelity.reviewed",  # F-03.12, fidelity approval or rejection
    "problem.ambiguity.recorded",  # F-03.13, ambiguity with its readings
    "problem.ambiguity.resolved",  # F-03.13, a person's choice of a reading
    "problem.candidate.checked",  # F-22.10, formal candidate compared with its original
    "problem.classified",  # F-03.06, result of the Problem Classifier
    "problem.variant.created",  # F-03.08, variant with origin and kind of change
    "source.imported",  # F-03.09, archived paper, dataset or simulation model
    "configuration.changed",  # F-15.12, audit event of the system configuration
    "run.start.rejected",  # F-24.10, run start refused by a user quota
    "symbolic.reconstruction.completed",  # F-05.11, outcome of a Lean reconstruction
    "simulation.run.completed",  # F-21.04, settings and findings of a simulation
    "workflow.run.started",  # F-22.04, reproducible execution of a workflow
    "workflow.step.started",  # F-22.04, reproducible execution of a workflow
    "workflow.step.finished",  # F-22.04, reproducible execution of a workflow
    "workflow.run.finished",  # F-22.04, reproducible execution of a workflow
]


def test_catalogue_is_union_of_both_sources_plus_extensions() -> None:
    assert set(EVENT_PAYLOADS) == set(ARCH_9_4) | set(UI_8_1) | set(EXTENSIONS)


def test_every_type_has_an_example() -> None:
    assert set(EXAMPLES) == set(EVENT_PAYLOADS)


@pytest.mark.parametrize("event_type", list(EVENT_PAYLOADS))
def test_example_payload_validates(event_type: str) -> None:
    payload = validate_payload(envelope(event_type, EXAMPLES[event_type]))
    assert isinstance(payload, EVENT_PAYLOADS[event_type])
    assert json.loads(payload.model_dump_json(exclude_defaults=True)) == EXAMPLES[event_type]


@pytest.mark.parametrize("event_type", list(EVENT_PAYLOADS))
def test_unknown_payload_field_is_rejected(event_type: str) -> None:
    with pytest.raises(ValidationError):
        validate_payload(envelope(event_type, {**EXAMPLES[event_type], "extra": 1}))


@pytest.mark.parametrize(
    "event_type",
    [t for t, s in EVENT_PAYLOADS.items() if any(f.is_required() for f in s.model_fields.values())],
)
def test_empty_payload_is_rejected_when_fields_are_required(event_type: str) -> None:
    with pytest.raises(ValidationError):
        validate_payload(envelope(event_type, {}))


@pytest.mark.parametrize(
    "event_type",
    [
        "proof.step.verified",
        "proof.expansion.checked",
        "lemma.verified",
        "proof.completed",
        "counterexample.checked",
        "symbolic.reconstruction.completed",
    ],
)
def test_verification_claims_need_a_verification_result(event_type: str) -> None:
    payload = {k: v for k, v in EXAMPLES[event_type].items() if k != "verification_result_id"}
    with pytest.raises(ValidationError):
        validate_payload(envelope(event_type, payload))


LEVEL_CHANGE = {"hypothesis_id": U + "09", "reason": "because"}


@pytest.mark.parametrize(
    ("from_level", "to_level", "basis", "accepted"),
    [
        ("CONJECTURED", "NUMERICALLY_SUPPORTED", {"evidence_id": U + "11"}, True),
        ("CONJECTURED", "NUMERICALLY_SUPPORTED", {}, False),
        ("NUMERICALLY_SUPPORTED", "FORMALLY_VERIFIED", {"verification_result_id": U + "07"}, True),
        ("NUMERICALLY_SUPPORTED", "FORMALLY_VERIFIED", {"evidence_id": U + "11"}, False),
        ("NUMERICALLY_SUPPORTED", "REFUTED", {"counterexample_id": U + "10"}, True),
        ("NUMERICALLY_SUPPORTED", "REFUTED", {}, False),
        ("CONJECTURED", "UNRESOLVED", {}, True),
        ("NUMERICALLY_SUPPORTED", "CONJECTURED", {}, False),
        ("FORMALLY_VERIFIED", "REFUTED", {"counterexample_id": U + "10"}, False),
    ],
)
def test_level_change_needs_an_allowed_move_and_its_basis(
    from_level: str, to_level: str, basis: dict[str, str], accepted: bool
) -> None:
    payload = {**LEVEL_CHANGE, "from_level": from_level, "to_level": to_level, **basis}
    if accepted:
        validate_payload(envelope("hypothesis.level.changed", payload))
    else:
        with pytest.raises(ValidationError):
            validate_payload(envelope("hypothesis.level.changed", payload))


def test_unknown_type_is_rejected() -> None:
    with pytest.raises(UnknownEventTypeError):
        validate_payload(envelope("proof.step.teleported", {}))


def test_failure_code_is_typed() -> None:
    payload = validate_payload(envelope("proof.step.rejected", EXAMPLES["proof.step.rejected"]))
    assert isinstance(payload, ProofStepRejected)
    assert payload.failure_code is FailureCode.TYPE_ERROR
    with pytest.raises(ValidationError):
        validate_payload(
            envelope("proof.step.rejected", {"step_id": U + "06", "failure_code": "OOPS"})
        )


@pytest.mark.parametrize("status", [RunStatus.RUNNING, RunStatus.PAUSED])
def test_run_completed_needs_terminal_status(status: RunStatus) -> None:
    with pytest.raises(ValidationError):
        RunCompleted(final_status=status)


def test_budget_has_no_currency() -> None:
    with pytest.raises(ValidationError):
        validate_payload(envelope("budget.updated", {**EXAMPLES["budget.updated"], "usd": 1.0}))


def test_reference_doc_matches_catalogue() -> None:
    on_disk = (REPO_ROOT / "docs" / "reference" / "event-types.md").read_text(encoding="utf-8")
    assert on_disk == render_reference(), "run `uv run python -m mathlab.core.event_types`"


def test_accepted_step_carries_no_verification_claim() -> None:
    with pytest.raises(ValidationError):
        validate_payload(
            envelope(
                "proof.step.accepted",
                {**EXAMPLES["proof.step.accepted"], "verification_result_id": U + "07"},
            )
        )


@pytest.mark.parametrize("event_type", ["proof.goal.created", "run.created"])
def test_a_goal_statement_may_carry_an_optional_latex_rendering(event_type: str) -> None:
    """ADR-0008: ``latex`` is optional, but never an empty string."""
    with_latex = validate_payload(
        envelope(event_type, EXAMPLES[event_type] | {"latex": r"n + 0 = n"})
    )
    assert with_latex.model_dump()["latex"] == "n + 0 = n"
    assert (
        validate_payload(envelope(event_type, EXAMPLES[event_type])).model_dump()["latex"] is None
    )
    with pytest.raises(ValidationError):
        validate_payload(envelope(event_type, EXAMPLES[event_type] | {"latex": ""}))


def test_a_run_may_carry_an_optional_project_name() -> None:
    """ADR-0014: ``project`` is optional, but never an empty string."""
    example = EXAMPLES["run.created"]
    named = validate_payload(envelope("run.created", example | {"project": "Primes"}))
    assert named.model_dump()["project"] == "Primes"
    assert validate_payload(envelope("run.created", example)).model_dump()["project"] is None
    with pytest.raises(ValidationError):
        validate_payload(envelope("run.created", example | {"project": ""}))


@pytest.mark.parametrize("value", [-0.1, 1.5])
def test_node_assessment_is_bounded(value: float) -> None:
    payload = {
        "proof_node_id": str(uuid4()),
        "estimated_solvability": value,
        "estimator": "fake-model",
        "basis": "MODEL_ESTIMATE",
    }
    with pytest.raises(ValidationError):
        EVENT_PAYLOADS["proof.node.assessed"].model_validate(payload)


def test_node_assessment_names_its_estimator() -> None:
    payload = {
        "proof_node_id": str(uuid4()),
        "estimated_solvability": 0.5,
        "estimator": "",
        "basis": "HEURISTIC",
    }
    with pytest.raises(ValidationError):
        EVENT_PAYLOADS["proof.node.assessed"].model_validate(payload)


def _visualization(**over: object) -> dict[str, object]:
    return {**EXAMPLES["visualization.published"], **over}


@pytest.mark.parametrize("level", ["PARTIALLY_PROVEN", "FORMALLY_VERIFIED"])
def test_visualization_never_claims_a_checked_level(level: str) -> None:
    with pytest.raises(ValidationError):
        validate_payload(envelope("visualization.published", _visualization(epistemic_level=level)))


@pytest.mark.parametrize(
    "over",
    [
        {"equation": None},  # equation without content
        {"series": [{"label": "f", "points": [[0.0, 1.0]]}]},  # plot data on an equation
        {"kind": "plot", "equation": None, "series": []},  # plot without series
        {"kind": "plot", "equation": None, "series": [{"label": "f", "points": [[0.0, "x"]]}]},
        {
            "kind": "plot",
            "equation": None,
            "series": [{"label": "f", "points": [[0.0, float("inf")]]}],
        },
        {"kind": "diagram", "equation": None, "nodes": []},  # diagram without nodes
        {
            "kind": "diagram",
            "equation": None,
            "nodes": [{"node_id": "a", "label": "A"}],
            "edges": [{"source": "a", "target": "missing"}],
        },
        {
            "kind": "diagram",
            "equation": None,
            "nodes": [{"node_id": "a", "label": "A"}, {"node_id": "a", "label": "B"}],
        },
    ],
)
def test_visualization_rejects_inconsistent_content(over: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        validate_payload(envelope("visualization.published", _visualization(**over)))


def test_visualization_accepts_plot_and_diagram() -> None:
    plot = {
        "kind": "plot",
        "equation": None,
        "series": [{"label": "f", "points": [[0, 1], [1, 4]]}],
    }
    diagram = {
        "kind": "diagram",
        "equation": None,
        "nodes": [{"node_id": "a", "label": "A"}, {"node_id": "b", "label": "B"}],
        "edges": [{"source": "a", "target": "b", "label": "impliziert"}],
    }
    for over in (plot, diagram):
        validate_payload(envelope("visualization.published", _visualization(**over)))
