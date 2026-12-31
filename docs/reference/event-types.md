# Eventtypen

Generiert aus `src/mathlab/core/event_types.py` mit
`uv run python -m mathlab.core.event_types`. Nicht von Hand bearbeiten.

Felder mit `?` sind optional. „Version“ ist die `schema_version`, mit der neue Ereignisse
geschrieben werden.

Kompatible Änderungen behalten die Version: ein neues optionales Feld mit Vorgabewert,
ein neuer Enum-Wert, ein weiterer Typ. Inkompatible Änderungen erhöhen die Version
um eins und registrieren in `src/mathlab/core/event_versions.py` einen Upcaster von der
Vorversion: ein neues Pflichtfeld, ein umbenanntes oder entferntes Feld, ein engerer Typ,
ein entfernter Enum-Wert. Gespeicherte Ereignisse werden nie umgeschrieben, sondern beim
Lesen migriert. Das Schema-Gate der CI lässt eine inkompatible Änderung eines
Payload-Schemas nur mit höherer Version zu.

| Eventtyp | Version | Payload | Felder | Beschreibung |
| --- | --- | --- | --- | --- |
| `problem.created` | 1 | `ProblemCreated` | `problem_id`, `title`, `input_format`?, `original`?, `informal_statement`?, `source`? | A problem was registered. |
| `source.imported` | 1 | `SourceImported` | `source_id`, `kind`, `title`, `document`, `media_type`, `origin`? | An external document was archived unchanged (F-03.09). |
| `configuration.changed` | 1 | `ConfigurationChanged` | `kind`, `name`, `version`, `content_hash`, `previous_version`?, `changed_by`, `changed_by_role` | A new version of a system configuration was saved (F-15.12, UI §2.1). |
| `run.start.rejected` | 1 | `RunStartRejected` | `title`, `resource`, `limit`, `reserved`, `requested`?, `reason`, `started_by`, `started_by_role` | A run start was refused because it would exceed a user quota (F-24.10; ARCH §21). |
| `problem.formalized` | 1 | `ProblemFormalized` | `problem_id`, `formal_statement_id`, `statement_hash` | A formal statement was produced for a problem. |
| `problem.canonicalized` | 1 | `ProblemCanonicalized` | `problem_id`, `canonical_form_id`, `version`, `content_hash`, `supersedes_id`?, `form` | A new version of the canonical form of a problem was created (F-03.10). |
| `problem.ambiguity.recorded` | 1 | `ProblemAmbiguityRecorded` | `ambiguity_id`, `problem_id`, `canonical_form_id`?, `excerpt`, `readings`, `relevant`, `rationale` | An ambiguity in a problem statement was found, with its readings (F-03.13). |
| `problem.ambiguity.resolved` | 1 | `ProblemAmbiguityResolved` | `resolution_id`, `ambiguity_id`, `problem_id`, `chosen`, `reviewer`, `notes`? | A person chose one reading of a recorded ambiguity (F-03.13). |
| `problem.candidate.checked` | 1 | `ProblemCandidateChecked` | `problem_id`, `canonical_form_id`, `lean_code`, `status`, `findings`? | A formal candidate was compared with the canonical form of its problem (F-22.10). |
| `statement.fidelity.reviewed` | 1 | `StatementFidelityReviewed` | `fidelity_review_id`, `formal_statement_id`, `statement_hash`, `reviewer`, `checklist`, `approved`, `notes`? | A person approved or rejected a formal statement against the original (F-03.12). |
| `problem.classified` | 1 | `ProblemClassified` | `problem_id`, `domain`, `methods`, `complexity`, `classifier`, `classifier_version` | The Problem Classifier assigned a domain, suitable methods and a complexity (F-03.06). |
| `problem.variant.created` | 1 | `ProblemVariantCreated` | `problem_id`, `variant_id`, `kind`, `variant` | A variant of a problem was recorded with its origin and kind of change (F-03.08). |
| `strategy.selected` | 1 | `StrategySelected` | `method`, `attempt_id`?, `method_version`?, `problem_id`?, `reason`?, `alternatives`?, `policy`?, `policy_version`? | A proof method was chosen. |
| `proof.attempt.started` | 1 | `ProofAttemptStarted` | `attempt_id`, `problem_id`, `formal_statement_id`, `parent_attempt_id`, `agent_id`, `agent_version`, `strategy_id`, `strategy_parameters`, `setup` | An agent began a proof attempt (ARCH §9.1); ``setup`` holds the ARCH §9.2 fields. |
| `proof.attempt.finished` | 1 | `ProofAttemptFinished` | `attempt_id`, `state_before_id`?, `state_after_id`?, `generated_lemma_ids`?, `unresolved_goals`?, `duration_ms`, `model_calls`, `input_tokens`, `output_tokens`, `peak_memory_bytes`, `retries`, `stop_reason`, `remaining_budget`, `recommended_next_experiment`, `verified_progress`?, `novelty`?, `estimated_solvability`?, `next_actions`? | An attempt ended; search, resources, stop reason and estimates (ARCH §9.1, §9.2). |
| `replay.data.marked` | 1 | `ReplayDataMarked` | `attempt_id`, `marker`, `agent_id`, `agent_version`?, `model_name`, `model_version`, `prompt_version`, `strategy_id`?, `problem_id`, `problem_class`?, `formal_statement_id`, `verification_status`, `verification_result_id`?, `sft_eligible` | A finished attempt was marked for later training runs (ARCH §7.4 step 5; F-12.08). |
| `proof.branch.created` | 1 | `ProofBranchCreated` | `branch_id`, `parent_branch_id`? | The search branched. |
| `proof.goal.created` | 1 | `ProofGoalCreated` | `proof_node_id`, `goal`, `parent_node_id`?, `latex`? | A new (sub)goal appeared in the proof graph. |
| `proof.node.assessed` | 1 | `ProofNodeAssessed` | `proof_node_id`, `estimated_solvability`, `estimator`, `basis` | Someone estimated how solvable a proof node is (UI §4.2; F-16.10). |
| `proof.goal.abandoned` | 1 | `ProofGoalAbandoned` | `proof_node_id`, `failed_node_id`, `reason` | An open goal is no longer pursued (backtracking, F-08.06). |
| `proof.critique.reported` | 1 | `ProofCritiqueReported` | `statement_id`, `step_id`?, `findings`, `model_version`? | An independent critic reviewed a proof (ARCH §6.2, §6.4; F-07.10). |
| `research.plan.created` | 1 | `ResearchPlanCreated` | `plan_id`, `statement_id`, `mode`, `goal`, `hypotheses`, `questions`, `risks`, `budget`, `model_version`? | The Research Agent defined a research plan (ARCH §6.2; F-07.12). |
| `knowledge.retrieved` | 1 | `KnowledgeRetrieved` | `goal`, `stages`, `data_version`, `premises`, `related`?, `warnings`? | The Knowledge Agent looked up premises, methods and negative results (F-07.11). |
| `knowledge.experience.recalled` | 1 | `ExperienceRecalled` | `attempt_id`, `memory_hash`, `embedder`, `successes_requested`, `failures_requested`, `entries` | Experience of earlier attempts was put into an agent's prompts (F-25.11). |
| `proof.expansion.created` | 1 | `ProofExpansionCreated` | `expansion_id`, `goal_node_id`, `action_kind`, `action`, `step_id`? | An action was applied to a goal; its subgoals must all be proven (AND node, F-08.02). |
| `proof.expansion.checked` | 1 | `ProofExpansionChecked` | `expansion_id`, `subgoal_node_ids`, `verification_result_id` | The checker applied the action of an expansion and returned these subgoals (F-08.22). |
| `proof.relation.added` | 1 | `ProofRelationAdded` | `relation`, `source_id`, `target_node_id` | A cross edge of the proof hypergraph (UI §4.1; F-08.02). |
| `proof.step.proposed` | 1 | `ProofStepProposed` | `step_id`, `attempt_id`, `tactic`, `state_before_fingerprint`, `raw_response`, `sources`, `library_references`, `state_before`? | A tactic or tool call was proposed. Not yet checked. |
| `proof.step.accepted` | 1 | `ProofStepAccepted` | `step_id` | Search accepted a proposed step into the attempt; no formal check implied (ARCH §9.4). |
| `proof.step.verified` | 1 | `ProofStepVerified` | `step_id`, `verification_result_id`, `state_after_fingerprint`, `artifact`?, `state_after`? | The trusted checker confirmed a step; needs a verification result (UI §8.1). |
| `proof.step.rejected` | 1 | `ProofStepRejected` | `step_id`, `failure_code`, `message`, `state_after_fingerprint`, `state_after`? | A step was rejected; ``failure_code`` follows ARCH §9.3, ``None`` if unclassified. |
| `proof.tactic.checked` | 1 | `ProofTacticChecked` | `step_id`, `attempt_id`, `index`, `tactic`, `goals_before`, `goals_after`, `failure_code`?, `message`?, `checker`, `checker_version` | Lean feedback on one tactic of a checked step, replayed afterwards (F-12.06). |
| `lemma.discovered` | 1 | `LemmaDiscovered` | `lemma_id`, `name` | A candidate lemma was found. |
| `lemma.verified` | 1 | `LemmaVerified` | `lemma_id`, `verification_result_id`, `artifact`? | The checker confirmed a lemma. |
| `hypothesis.created` | 1 | `HypothesisCreated` | `hypothesis_id`, `statement`, `epistemic_level`?, `simulation_run_ids`?, `findings`? | A hypothesis was formulated. |
| `hypothesis.formalized` | 1 | `HypothesisFormalized` | `hypothesis_id`, `formal_statement_id`, `lean_code`, `domains`?, `preconditions`?, `related_theorems`? | A hypothesis was linked to its formal statement, domains and related theorems (F-17.14). |
| `hypothesis.level.changed` | 1 | `HypothesisLevelChanged` | `hypothesis_id`, `from_level`, `to_level`, `reason`, `evidence_id`?, `simulation_run_ids`?, `counterexample_id`?, `verification_result_id`? | The epistemic level of a hypothesis changed (ARCH §1.2; F-25.07). |
| `counterexample.found` | 1 | `CounterexampleFound` | `counterexample_id`, `formal_statement_id`, `assignment`?, `description`?, `source`?, `artifact`?, `conditions`? | A counterexample to a formal statement was found; unchecked until ``.checked`` (F-05.07). |
| `counterexample.checked` | 1 | `CounterexampleChecked` | `counterexample_id`, `verification_status`, `verification_result_id`, `artifact`? | An exact re-check of a counterexample finished (ARCH §7.5 step 4; F-05.07). |
| `symbolic.calculation.completed` | 1 | `SymbolicCalculationCompleted` | `operation`, `expression`, `result`, `expression_latex`?, `result_latex`?, `steps`?, `source`?, `source_version`?, `assumptions`?, `formal_statement_id`?, `evidence_id`?, `epistemic_level`? | A symbolic computation finished. Evidence only, never a proof (ARCH §13.2). |
| `symbolic.reconstruction.completed` | 1 | `SymbolicReconstructionCompleted` | `evidence_id`, `formal_statement_id`, `statement_id`, `statement_hash`, `attempts`, `tactic`?, `epistemic_level`, `verification_result_id`? | A Lean reconstruction of a symbolic result finished (ARCH §13.2; F-04.10, F-05.11). |
| `simulation.run.completed` | 1 | `SimulationRunCompleted` | `simulation_run_id`, `experiment`, `parameters`, `seed`, `precision`, `tolerance`?, `tool_version`, `model_version`?, `version`?, `derived_from`?, `findings`?, `result_class`?, `result_artifact`? | A simulation finished: its settings and findings (UI §11.2; F-21.04). Evidence only. |
| `simulation.sample.received` | 1 | `SimulationSampleReceived` | `simulation_run_id`, `sample_index`, `values` | A simulation delivered one sample. Evidence only. |
| `visualization.published` | 1 | `VisualizationPublished` | `visualization_id`, `kind`, `title`, `explanation`?, `epistemic_level`, `equation`?, `series`?, `nodes`?, `edges`?, `figure`? | An agent published a structured visualization for the live view (F-21.13). |
| `proof.completed` | 1 | `ProofCompleted` | `attempt_id`, `verification_result_id` | A complete proof was checked. |
| `proof.verification.failed` | 1 | `ProofVerificationFailed` | `attempt_id`, `failure_code`, `message`? | Checking a proof failed. |
| `proof.verification.revoked` | 1 | `ProofVerificationRevoked` | `verification_result_id`, `artifact`, `recheck`, `reason` | A later recheck rejected a result that was recorded as verified (F-04.26). |
| `experiment.completed` | 1 | `ExperimentCompleted` | `experiment_id`, `summary` | An experiment or evaluation run finished. |
| `knowledge.updated` | 1 | `KnowledgeUpdated` | `entity_id`, `entity_type`, `entity_version` | An entity of the knowledge base was added or changed (as a new version). |
| `model.trained` | 1 | `ModelTrained` | `model_version_id` | A new model version was trained. |
| `agent.started` | 1 | `AgentStarted` | `agent_id`, `agent_version`, `execution_id`, `task_id`?, `workflow_step`?, `parent_task_id`?, `role`?, `goal`?, `model`?, `inference`?, `tool_grants`? | An agent execution started. |
| `agent.result.reported` | 1 | `AgentResultReported` | `message`, `downgraded_parts`? | An agent reported a result (ARCH §6.3; F-07.02). |
| `agent.status.changed` | 1 | `AgentStatusChanged` | `agent_id`, `execution_id`, `status`, `reason`? | An agent execution changed its technical status (F-07.03). |
| `agent.tool.called` | 1 | `AgentToolCalled` | `agent_id`, `execution_id`, `call_id`, `tool`, `parameters`? | An agent passed the permission check for a tool and called it (F-18.02). |
| `agent.tool.finished` | 1 | `AgentToolFinished` | `agent_id`, `execution_id`, `call_id`, `tool`, `ok`, `tokens_used`? | A tool call of ``agent.tool.called`` returned; ``ok`` is false if it raised (F-18.02). |
| `reference_solution.denied` | 1 | `ReferenceSolutionDenied` | `agent_id`, `execution_id`, `mode` | An agent asked for the reference solution in a mode that hides it (F-11.02). |
| `resource.used` | 1 | `ResourceUsed` | `agent_id`, `execution_id`, `kind`, `reference` | An agent used an external resource, e.g. a known lemma or a search hit (F-11.02). |
| `usage.recorded` | 1 | `UsageRecorded` | `agent_id`, `execution_id`, `operation`, `model`?, `input_tokens`?, `output_tokens`?, `cost`?, `cpu_seconds`?, `gpu_seconds`?, `peak_memory_bytes`? | Resources and cost of one call of an agent, e.g. a model call (F-23.05; ARCH §9.2). |
| `quota.exceeded` | 1 | `QuotaExceeded` | `scope`, `resource`, `limit`, `used`, `agent_id`?, `execution_id`? | A quota was reached; the orchestrator stops the run or the agent (F-24.06; ARCH §21). |
| `budget.updated` | 1 | `BudgetUpdated` | `model_calls_used`, `tokens_used`?, `runtime_seconds_used`, `branch_id`?, `limits`?, `reason`? | Consumed budget so far (ADR-0003), or a change of the limits (F-08.04). |
| `branch.prioritized` | 1 | `BranchPrioritized` | `branch_id`, `old_priority`, `new_priority`, `old_budget`, `new_budget`, `reason`? | The priority of a search branch changed and its budget was shared anew (F-20.03). |
| `branch.investigation.requested` | 1 | `BranchInvestigationRequested` | `branch_id`, `parent_branch_id`, `proof_node_id`?, `task_id`, `agent_id`, `strategy`, `max_runtime_seconds`, `model_profile`, `reason`? | A person asked for a new linked attempt on a search branch (UI §10.3, §16.3; F-20.04). |
| `agent.follow_up.requested` | 1 | `AgentFollowUpRequested` | `origin_execution_id`, `origin_agent_id`, `origin_task_id`, `task_id`, `agent_id`, `model_profile`?, `instruction`?, `instruction_version`?, `strategy`?, `max_runtime_seconds`?, `reason`? | A person asked for a new agent run linked to an earlier one (UI §5.3, §10.1; F-20.06). |
| `hint.added` | 1 | `HintAdded` | `hint_id`, `version`, `artifact`, `proof_node_id`?, `agent_id`?, `author`, `command_id`, `epistemic_level`? | A person gave a mathematical hint to a subgoal or an agent (UI §5.3, §10.1; F-20.05). |
| `lemma.recheck.requested` | 1 | `LemmaRecheckRequested` | `lemma_id`, `origin_execution_id`, `origin_verification_result_id`, `task_id`, `agent_id`, `reason`? | A person asked for a new verification run of a lemma (UI §10.1; F-20.07). |
| `experiment.version.requested` | 1 | `ExperimentVersionRequested` | `origin_simulation_run_id`, `origin_execution_id`, `version`, `changes`, `task_id`, `agent_id`, `reason`? | A person changed the settings of a simulation and so asked for a new version (UI §10.1; |
| `human.escalation.requested` | 1 | `HumanEscalationRequested` | `escalation_id`, `proof_node_id`, `agent_id`, `execution_id`, `reason_code`, `reason` | An agent asks a person to decide, e.g. on an ambiguous formalization (F-20.11). |
| `human.escalation.resolved` | 1 | `HumanEscalationResolved` | `escalation_id`, `proof_node_id`, `resolution` | A person answered an escalation; its branch is searched again (F-20.11). |
| `run.created` | 1 | `RunCreated` | `problem_id`, `title`, `mode`, `max_model_calls`, `max_tokens`?, `max_runtime_seconds`, `natural_statement`?, `statement_id`?, `statement_hash`?, `lean_code`?, `latex`?, `profile`?, `forked_from`?, `max_cost`?, `max_cpu_seconds`?, `max_gpu_seconds`?, `agent_quota`?, `started_by`?, `project`?, `post_processes`? | First event of a run: what it works on and under which limits (F-14.18). |
| `run.paused` | 1 | `RunPaused` | `reason`? | The run was paused. |
| `run.resumed` | 1 | `RunResumed` |  | A paused run continues (F-07.03). |
| `run.completed` | 1 | `RunCompleted` | `final_status`, `stop_reason`? | The run ended in a terminal status; ``stop_reason`` says why (F-08.04). |
| `run.postprocessed` | 1 | `RunPostprocessed` | `final_status`, `metrics`, `alternatives`, `knowledge_entry_ids`, `knowledge_skipped`, `knowledge_failed`?, `negative_evidence`, `replay_marked`, `report`? | Workflow D ran after the end of the run (ARCH §7.4; F-09.06). |
| `run.postprocessing.recorded` | 1 | `RunPostprocessingRecorded` | `source_run_id`, `result` | A step of a Workflow D run finished its work on ``source_run_id`` (ARCH §7.4; F-22.11). |
| `run.knowledge.ingested` | 1 | `RunKnowledgeIngested` | `knowledge_entry_ids`, `knowledge_skipped` | A later start repeated the knowledge ingestion of a run successfully (F-10.20). |
| `report.created` | 1 | `ReportCreated` | `report_id`, `version`, `artifact`, `previous_report_id`?, `covered_sequence`, `verification_result_ids`, `complete` | A new version of the proof report was stored (UI §13.4; F-13.04). |
| `explanation.created` | 1 | `ExplanationCreated` | `explanation_id`, `verification_result_id`, `depth`, `version`, `previous_explanation_id`?, `artifact`, `model_version`, `prompt_version` | A natural language explanation of a checked proof (ARCH §14.3 steps 3, 4; F-13.02). |
| `command.accepted` | 1 | `CommandAccepted` | `command`, `run_status`, `sender`?, `sender_role`? | The server executed a command; audit event of the Control API (F-14.04). |
| `command.rejected` | 1 | `CommandRejected` | `command`, `error`, `reason`, `sender`?, `sender_role`? | The server refused a command and did not execute it (F-14.04). |
| `workflow.run.started` | 1 | `WorkflowRunStarted` | `workflow`, `environment_fingerprint`, `seed`, `mode` | A run began to execute a workflow version; enough to repeat it. |
| `workflow.step.started` | 1 | `WorkflowStepStarted` | `step`, `visit`, `seed` | A step of the workflow was entered. |
| `workflow.step.finished` | 1 | `WorkflowStepFinished` | `step`, `visit`, `result`, `failure`?, `next_step`?, `model_calls`? | A step ended; ``next_step`` is the decision taken from its result. |
| `workflow.run.finished` | 1 | `WorkflowRunFinished` | `reason`, `outcome`?, `step` | The execution stopped; ``outcome`` is set only if an end step was reached. |
