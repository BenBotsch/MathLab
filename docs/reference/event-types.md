# Eventtypen

Generiert aus `src/mathlab/core/event_types.py` mit
`uv run python -m mathlab.core.event_types`. Nicht von Hand bearbeiten.

Felder mit `?` sind optional.

| Eventtyp | Payload | Felder | Beschreibung |
| --- | --- | --- | --- |
| `problem.created` | `ProblemCreated` | `problem_id`, `title`, `input_format`?, `original`? | A problem was registered. |
| `problem.formalized` | `ProblemFormalized` | `problem_id`, `formal_statement_id`, `statement_hash` | A formal statement was produced for a problem. |
| `problem.canonicalized` | `ProblemCanonicalized` | `problem_id`, `canonical_form_id`, `version`, `content_hash`, `supersedes_id`?, `form` | A new version of the canonical form of a problem was created (F-03.10). |
| `problem.ambiguity.recorded` | `ProblemAmbiguityRecorded` | `ambiguity_id`, `problem_id`, `canonical_form_id`?, `excerpt`, `readings`, `relevant`, `rationale` | An ambiguity in a problem statement was found, with its readings (F-03.13). |
| `problem.ambiguity.resolved` | `ProblemAmbiguityResolved` | `resolution_id`, `ambiguity_id`, `problem_id`, `chosen`, `reviewer`, `notes`? | A person chose one reading of a recorded ambiguity (F-03.13). |
| `statement.fidelity.reviewed` | `StatementFidelityReviewed` | `fidelity_review_id`, `formal_statement_id`, `statement_hash`, `reviewer`, `checklist`, `approved`, `notes`? | A person approved or rejected a formal statement against the original (F-03.12). |
| `problem.classified` | `ProblemClassified` | `problem_id`, `domain`, `methods`, `complexity`, `classifier`, `classifier_version` | The Problem Classifier assigned a domain, suitable methods and a complexity (F-03.06). |
| `strategy.selected` | `StrategySelected` | `method`, `attempt_id`?, `method_version`?, `problem_id`?, `reason`?, `alternatives`?, `policy`?, `policy_version`? | A proof method was chosen. |
| `proof.attempt.started` | `ProofAttemptStarted` | `attempt_id`, `problem_id`, `formal_statement_id`, `parent_attempt_id`, `agent_id`, `agent_version`, `strategy_id`, `strategy_parameters`, `setup` | An agent began a proof attempt (ARCH §9.1); ``setup`` holds the ARCH §9.2 fields. |
| `proof.attempt.finished` | `ProofAttemptFinished` | `attempt_id`, `state_before_id`?, `state_after_id`?, `generated_lemma_ids`?, `unresolved_goals`?, `duration_ms`, `model_calls`, `input_tokens`, `output_tokens`, `peak_memory_bytes`, `retries`, `stop_reason`, `remaining_budget`, `recommended_next_experiment`, `verified_progress`?, `novelty`?, `estimated_solvability`?, `next_actions`? | An attempt ended; search, resources, stop reason and estimates (ARCH §9.1, §9.2). |
| `proof.branch.created` | `ProofBranchCreated` | `branch_id`, `parent_branch_id`? | The search branched. |
| `proof.goal.created` | `ProofGoalCreated` | `proof_node_id`, `goal`, `parent_node_id`?, `latex`? | A new (sub)goal appeared in the proof graph. |
| `proof.expansion.created` | `ProofExpansionCreated` | `expansion_id`, `goal_node_id`, `action_kind`, `action`, `step_id`? | An action was applied to a goal; its subgoals must all be proven (AND node, F-08.02). |
| `proof.relation.added` | `ProofRelationAdded` | `relation`, `source_id`, `target_node_id` | A cross edge of the proof hypergraph (UI §4.1; F-08.02). |
| `proof.step.proposed` | `ProofStepProposed` | `step_id`, `attempt_id`, `tactic`, `state_before_fingerprint`, `raw_response`, `sources`, `library_references` | A tactic or tool call was proposed. Not yet checked. |
| `proof.step.accepted` | `ProofStepAccepted` | `step_id` | Search accepted a proposed step into the attempt; no formal check implied (ARCH §9.4). |
| `proof.step.verified` | `ProofStepVerified` | `step_id`, `verification_result_id`, `state_after_fingerprint`, `artifact`? | The trusted checker confirmed a step; needs a verification result (UI §8.1). |
| `proof.step.rejected` | `ProofStepRejected` | `step_id`, `failure_code`, `message`, `state_after_fingerprint` | A step was rejected; ``failure_code`` follows ARCH §9.3, ``None`` if unclassified. |
| `lemma.discovered` | `LemmaDiscovered` | `lemma_id`, `name` | A candidate lemma was found. |
| `lemma.verified` | `LemmaVerified` | `lemma_id`, `verification_result_id`, `artifact`? | The checker confirmed a lemma. |
| `hypothesis.created` | `HypothesisCreated` | `hypothesis_id`, `statement` | A hypothesis was formulated. |
| `counterexample.found` | `CounterexampleFound` | `counterexample_id`, `formal_statement_id`, `assignment`?, `description`?, `source`?, `artifact`? | A counterexample to a formal statement was found; unchecked until ``.checked`` (F-05.07). |
| `counterexample.checked` | `CounterexampleChecked` | `counterexample_id`, `verification_status`, `verification_result_id` | An exact re-check of a counterexample finished (ARCH §7.5 step 4; F-05.07). |
| `symbolic.calculation.completed` | `SymbolicCalculationCompleted` | `operation`, `expression`, `result`, `steps`?, `source`?, `source_version`?, `assumptions`?, `formal_statement_id`?, `evidence_id`?, `epistemic_level`? | A symbolic computation finished. Evidence only, never a proof (ARCH §13.2). |
| `simulation.sample.received` | `SimulationSampleReceived` | `simulation_run_id`, `sample_index`, `values` | A simulation delivered one sample. Evidence only. |
| `proof.completed` | `ProofCompleted` | `attempt_id`, `verification_result_id` | A complete proof was checked. |
| `proof.verification.failed` | `ProofVerificationFailed` | `attempt_id`, `failure_code`, `message`? | Checking a proof failed. |
| `experiment.completed` | `ExperimentCompleted` | `experiment_id`, `summary` | An experiment or evaluation run finished. |
| `knowledge.updated` | `KnowledgeUpdated` | `entity_id`, `entity_type`, `entity_version` | An entity of the knowledge base was added or changed (as a new version). |
| `model.trained` | `ModelTrained` | `model_version_id` | A new model version was trained. |
| `agent.started` | `AgentStarted` | `agent_id`, `agent_version`, `execution_id`, `task_id`?, `workflow_step`?, `parent_task_id`?, `role`?, `goal`?, `model`?, `inference`?, `tool_grants`? | An agent execution started. |
| `agent.result.reported` | `AgentResultReported` | `message`, `downgraded_parts`? | An agent reported a result (ARCH §6.3; F-07.02). |
| `agent.status.changed` | `AgentStatusChanged` | `agent_id`, `execution_id`, `status`, `reason`? | An agent execution changed its technical status (F-07.03). |
| `agent.tool.called` | `AgentToolCalled` | `agent_id`, `execution_id`, `call_id`, `tool`, `parameters`? | An agent passed the permission check for a tool and called it (F-18.02). |
| `agent.tool.finished` | `AgentToolFinished` | `agent_id`, `execution_id`, `call_id`, `tool`, `ok`, `tokens_used`? | A tool call of ``agent.tool.called`` returned; ``ok`` is false if it raised (F-18.02). |
| `reference_solution.denied` | `ReferenceSolutionDenied` | `agent_id`, `execution_id`, `mode` | An agent asked for the reference solution in a mode that hides it (F-11.02). |
| `resource.used` | `ResourceUsed` | `agent_id`, `execution_id`, `kind`, `reference` | An agent used an external resource, e.g. a known lemma or a search hit (F-11.02). |
| `usage.recorded` | `UsageRecorded` | `agent_id`, `execution_id`, `operation`, `model`?, `input_tokens`?, `output_tokens`?, `cost`?, `cpu_seconds`?, `gpu_seconds`?, `peak_memory_bytes`? | Resources and cost of one call of an agent, e.g. a model call (F-23.05; ARCH §9.2). |
| `quota.exceeded` | `QuotaExceeded` | `scope`, `resource`, `limit`, `used`, `agent_id`?, `execution_id`? | A quota was reached; the orchestrator stops the run or the agent (F-24.06; ARCH §21). |
| `budget.updated` | `BudgetUpdated` | `model_calls_used`, `tokens_used`?, `runtime_seconds_used`, `branch_id`?, `limits`?, `reason`? | Consumed budget so far (ADR-0003), or a change of the limits (F-08.04). |
| `branch.prioritized` | `BranchPrioritized` | `branch_id`, `old_priority`, `new_priority`, `old_budget`, `new_budget`, `reason`? | The priority of a search branch changed and its budget was shared anew (F-20.03). |
| `branch.investigation.requested` | `BranchInvestigationRequested` | `branch_id`, `parent_branch_id`, `proof_node_id`?, `task_id`, `agent_id`, `strategy`, `max_runtime_seconds`, `model_profile`, `reason`? | A person asked for a new linked attempt on a search branch (UI §10.3, §16.3; F-20.04). |
| `run.created` | `RunCreated` | `problem_id`, `title`, `mode`, `max_model_calls`, `max_tokens`?, `max_runtime_seconds`, `natural_statement`?, `statement_id`, `statement_hash`, `lean_code`, `latex`? | First event of a run: what it works on and under which limits (F-14.18). |
| `run.paused` | `RunPaused` | `reason`? | The run was paused. |
| `run.resumed` | `RunResumed` |  | A paused run continues (F-07.03). |
| `run.completed` | `RunCompleted` | `final_status`, `stop_reason`? | The run ended in a terminal status; ``stop_reason`` says why (F-08.04). |
| `command.accepted` | `CommandAccepted` | `command`, `run_status`, `sender`?, `sender_role`? | The server executed a command; audit event of the Control API (F-14.04). |
| `command.rejected` | `CommandRejected` | `command`, `error`, `reason`, `sender`?, `sender_role`? | The server refused a command and did not execute it (F-14.04). |
