/**
 * Types of the MathLab API, generated from docs/reference/openapi-v1.json by
 * scripts/api-types.mjs (`pnpm api:generate`). Do not edit by hand.
 */

export interface paths {
    "/api/v1/artifacts/{ref}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Artifact */
        get: operations["get_artifact_api_v1_artifacts__ref__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/golden-suite/runs": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Start Golden Suite */
        post: operations["start_golden_suite_api_v1_golden_suite_runs_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/health": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Health */
        get: operations["health_api_v1_health_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/intake-runs": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Start Intake Run
         * @description Start a run that turns an imported text into a formal candidate (F-22.10).
         *
         *     It waits for a person wherever the text has several readings.
         */
        post: operations["start_intake_run_api_v1_intake_runs_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/knowledge-graph": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Knowledge Graph */
        get: operations["get_knowledge_graph_api_v1_knowledge_graph_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/knowledge-graph/{object_id}/premises": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Possible Premises */
        get: operations["get_possible_premises_api_v1_knowledge_graph__object_id__premises_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/knowledge-graph/{object_id}/reuse": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Object Reuse */
        get: operations["get_object_reuse_api_v1_knowledge_graph__object_id__reuse_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/knowledge/search": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Search */
        get: operations["search_api_v1_knowledge_search_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/laboratory/comparison": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get Comparison
         * @description ``a`` against ``b``; ``409`` if the two were not measured under equal conditions.
         */
        get: operations["get_comparison_api_v1_laboratory_comparison_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/laboratory/configurations": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * List Configurations
         * @description Every measured configuration, also those without repeated seeds.
         */
        get: operations["list_configurations_api_v1_laboratory_configurations_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/methods/experience": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Method Experience */
        get: operations["get_method_experience_api_v1_methods_experience_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/overview": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Overview */
        get: operations["get_overview_api_v1_overview_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/problems": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Import Problem Endpoint
         * @description Import a problem; it gets no confirmed target until a person checks its fidelity.
         */
        post: operations["import_problem_endpoint_api_v1_problems_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/problems/{problem_id}/fidelity-reviews": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Review Problem Endpoint
         * @description Record a person's fidelity check; an approval confirms the statement as target.
         */
        post: operations["review_problem_endpoint_api_v1_problems__problem_id__fidelity_reviews_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/profiles": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * List Profiles
         * @description All configured profiles with their latest version (F-15.12).
         */
        get: operations["list_profiles_api_v1_profiles_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/profiles/{name}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        /**
         * Save Profile Endpoint
         * @description Save a new version of a profile; running runs keep the version they started with.
         */
        put: operations["save_profile_endpoint_api_v1_profiles__name__put"];
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/profiles/{name}/versions": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * List Profile Versions
         * @description All versions of a profile, oldest first.
         */
        get: operations["list_profile_versions_api_v1_profiles__name__versions_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/runs": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Runs */
        get: operations["list_runs_api_v1_runs_get"];
        put?: never;
        /** Start Run */
        post: operations["start_run_api_v1_runs_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/runs/{run_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Run */
        get: operations["get_run_api_v1_runs__run_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/runs/{run_id}/agent-graph": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Agent Graph */
        get: operations["get_agent_graph_api_v1_runs__run_id__agent_graph_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/runs/{run_id}/attempts/{attempt_id}/spans": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get Attempt Spans
         * @description Spans of one proof attempt in export order; ``404`` if the run has no such attempt.
         */
        get: operations["get_attempt_spans_api_v1_runs__run_id__attempts__attempt_id__spans_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/runs/{run_id}/commands": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /** Post Command */
        post: operations["post_command_api_v1_runs__run_id__commands_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/runs/{run_id}/counterexamples/{counterexample_id}/export": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get Counterexample Export
         * @description A counterexample with its conditions as a file; ``409`` if they were not recorded.
         */
        get: operations["get_counterexample_export_api_v1_runs__run_id__counterexamples__counterexample_id__export_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/runs/{run_id}/events": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** List Events */
        get: operations["list_events_api_v1_runs__run_id__events_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/runs/{run_id}/fork": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Fork Run
         * @description Fork a new run from a historical state of ``run_id``, or re-run it (F-19.08).
         */
        post: operations["fork_run_api_v1_runs__run_id__fork_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/runs/{run_id}/proof-graph": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Proof Graph */
        get: operations["get_proof_graph_api_v1_runs__run_id__proof_graph_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/runs/{run_id}/proof-nodes/{node_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Proof Node */
        get: operations["get_proof_node_api_v1_runs__run_id__proof_nodes__node_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/runs/{run_id}/proposals": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Propose
         * @description Check a proof proposal of an outside agent against the run's target.
         */
        post: operations["propose_api_v1_runs__run_id__proposals_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/runs/{run_id}/reports": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Reports */
        get: operations["get_reports_api_v1_runs__run_id__reports_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/runs/{run_id}/reports/{version}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Report */
        get: operations["get_report_api_v1_runs__run_id__reports__version__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/runs/{run_id}/reports/{version}/export": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Report Export */
        get: operations["get_report_export_api_v1_runs__run_id__reports__version__export_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/runs/{run_id}/reports/{version}/preview": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Report Preview */
        get: operations["get_report_preview_api_v1_runs__run_id__reports__version__preview_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/runs/{run_id}/reports/{version}/proofs/{verification_result_id}/steps/{index}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Step Justification */
        get: operations["get_step_justification_api_v1_runs__run_id__reports__version__proofs__verification_result_id__steps__index__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/runs/{run_id}/snapshot": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Get Snapshot */
        get: operations["get_snapshot_api_v1_runs__run_id__snapshot_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/runs/{run_id}/stream": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /** Stream */
        get: operations["stream_api_v1_runs__run_id__stream_get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/runs/{run_id}/traces/{trace_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Get Trace
         * @description Events of ``run_id`` with ``trace_id`` and the spans of that trace id in the run.
         */
        get: operations["get_trace_api_v1_runs__run_id__traces__trace_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/sources": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Import Source Endpoint
         * @description Archive a paper, dataset or simulation model; nothing in it is a claim.
         */
        post: operations["import_source_endpoint_api_v1_sources_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/sources/{source_id}": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        /**
         * Read Source
         * @description Kind, title, origin and, for a paper, its sections.
         */
        get: operations["read_source_api_v1_sources__source_id__get"];
        put?: never;
        post?: never;
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/sources/{source_id}/problems": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Import Section Endpoint
         * @description Make one section of a paper a problem; it gets no confirmed target until a fidelity check.
         */
        post: operations["import_section_endpoint_api_v1_sources__source_id__problems_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/workflow-runs": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Start Workflow Run
         * @description Start a run that executes a stored workflow version (F-22.09).
         */
        post: operations["start_workflow_run_api_v1_workflow_runs_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
    "/api/v1/workflow-standards": {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        get?: never;
        put?: never;
        /**
         * Promote Workflow
         * @description Compare a workflow version on the golden cases and set it as standard (F-22.05).
         */
        post: operations["promote_workflow_api_v1_workflow_standards_post"];
        delete?: never;
        options?: never;
        head?: never;
        patch?: never;
        trace?: never;
    };
}
export type webhooks = Record<string, never>;
export interface components {
    schemas: {
        /** ActiveRun */
        ActiveRun: {
            /** Agents Active */
            agents_active: number;
            /**
             * Last Activity
             * Format: date-time
             */
            last_activity: string;
            /**
             * Problem Id
             * Format: uuid
             */
            problem_id: string;
            /**
             * Run Id
             * Format: uuid
             */
            run_id: string;
            status: components["schemas"]["RunStatus"];
            /** Title */
            title: string;
        };
        /**
         * AgentActivity
         * @description The last event an agent wrote, apart from its status changes.
         */
        AgentActivity: {
            /** Sequence */
            sequence: number;
            /**
             * Timestamp
             * Format: date-time
             */
            timestamp: string;
            /** Type */
            type: string;
        };
        /** AgentEdge */
        AgentEdge: {
            kind: components["schemas"]["AgentEdgeKind"];
            /**
             * Source
             * Format: uuid
             */
            source: string;
            /**
             * Target
             * Format: uuid
             */
            target: string;
        };
        /**
         * AgentEdgeKind
         * @description Operational relation between two agent executions (UI §5.1).
         * @enum {string}
         */
        AgentEdgeKind: "ASSIGNMENT" | "RESULT" | "DATA_FLOW" | "DEPENDENCY";
        /** AgentExecutionNode */
        AgentExecutionNode: {
            /** Agent Id */
            agent_id: string;
            /**
             * Execution Id
             * Format: uuid
             */
            execution_id: string;
            /** Parent Task Id */
            parent_task_id?: string | null;
            /** Task Id */
            task_id?: string | null;
            workflow_step?: components["schemas"]["WorkflowStep"] | null;
        };
        /** AgentGraph */
        AgentGraph: {
            /** Agents */
            agents: {
                [key: string]: components["schemas"]["AgentView"];
            };
            /**
             * Edges
             * @description Operational edges; none states a mathematical dependency.
             * @default []
             */
            edges: components["schemas"]["AgentEdge"][];
            /**
             * Executions
             * @default []
             */
            executions: components["schemas"]["AgentExecutionNode"][];
            /**
             * Run Id
             * Format: uuid
             */
            run_id: string;
            /** Sequence */
            sequence: number;
        };
        /**
         * AgentProfile
         * @description The content of one profile version; the name and version live in the store.
         */
        AgentProfile: {
            budget?: components["schemas"]["RunBudget"] | null;
            /**
             * Methods
             * @default []
             */
            methods: string[];
            /** Model */
            model: string;
            /** Model Version */
            model_version: string;
            /** Parameters */
            parameters?: {
                [key: string]: components["schemas"]["JsonValue"];
            };
            /**
             * Permissions
             * @default []
             */
            permissions: string[];
            /** Prompt Version */
            prompt_version?: string | null;
            /** Provider */
            provider: string;
        };
        /**
         * AgentQuota
         * @description Limits of each agent execution of a run (F-24.06); ``None`` means unlimited.
         */
        AgentQuota: {
            /** Max Cost */
            max_cost?: number | null;
            /** Max Model Calls */
            max_model_calls?: number | null;
            /** Max Tokens */
            max_tokens?: number | null;
        };
        /**
         * AgentStatus
         * @description Technical process state of an agent or task. Says nothing about mathematical validity.
         * @enum {string}
         */
        AgentStatus: "RUNNING" | "FINISHED" | "FAILED" | "PAUSED" | "CANCELLED";
        /** AgentView */
        AgentView: {
            /** Agent Version */
            agent_version: string;
            /**
             * Execution Id
             * Format: uuid
             */
            execution_id: string;
            last_activity?: components["schemas"]["AgentActivity"] | null;
            /** Reason */
            reason?: string | null;
            status: components["schemas"]["AgentStatus"];
        };
        /**
         * ArchivedSpan
         * @description One finished span as the archive stores and the API returns it.
         */
        ArchivedSpan: {
            /** Attributes */
            attributes: {
                [key: string]: string | boolean | number;
            };
            /**
             * End
             * Format: date-time
             */
            end: string;
            /** Name */
            name: string;
            /** Otel Trace Id */
            otel_trace_id: string;
            /** Parent Span Id */
            parent_span_id: string | null;
            /** Span Id */
            span_id: string;
            /**
             * Start
             * Format: date-time
             */
            start: string;
            /** Status */
            status: string;
        };
        /**
         * AttemptAlternative
         * @description One attempt of a run as compared by Workflow D (ARCH §7.4 step 2; F-09.06).
         *
         *     The dimensions stay separate: correctness (checker status and step counts), length (steps),
         *     compute cost (model calls, tokens, duration) and method. There is no total score.
         */
        AttemptAlternative: {
            /**
             * Attempt Id
             * Format: uuid
             */
            attempt_id: string;
            /** Duration Ms */
            duration_ms?: number | null;
            /** Invalid Steps */
            invalid_steps: number;
            /** Method */
            method: string | null;
            /** Model Calls */
            model_calls?: number | null;
            /** Steps */
            steps: number;
            /** Tokens */
            tokens?: number | null;
            /** Valid Steps */
            valid_steps: number;
            verification_status: components["schemas"]["VerificationStatus"];
        };
        /**
         * AttemptBudget
         * @description Limits per ADR-0003: model calls, tokens (``None``: not limited) and runtime.
         */
        AttemptBudget: {
            /** Model Calls */
            model_calls: number;
            /** Runtime Seconds */
            runtime_seconds: number;
            /** Tokens */
            tokens: number | null;
        };
        /**
         * AttemptSection
         * @description One attempt with its origin, result and run time.
         */
        AttemptSection: {
            /** Agent Id */
            agent_id: string;
            /** Agent Version */
            agent_version: string | null;
            comparison: components["schemas"]["AttemptAlternative"];
            /** Failure Code */
            failure_code: string | null;
            /** Model Name */
            model_name: string | null;
            /** Model Version */
            model_version: string | null;
            /** Parent Attempt Id */
            parent_attempt_id: string | null;
            /** Stop Reason */
            stop_reason: string | null;
        };
        /** AttemptView */
        AttemptView: {
            /** Failure Code */
            failure_code?: string | null;
            /** @default OPEN */
            verification: components["schemas"]["VerificationStatus"];
            /** Verification Result Id */
            verification_result_id?: string | null;
            /**
             * Verified By
             * @default []
             */
            verified_by: string[];
        };
        /**
         * AxiomReport
         * @description Axioms of one checked theorem, classified against an ``AxiomPolicy``.
         */
        AxiomReport: {
            /** Axioms */
            axioms: string[];
            /** Custom */
            custom: string[];
            /** Extra Trust */
            extra_trust: string[];
            /** Rejected */
            rejected: string[];
            /** Sorry */
            sorry: string[];
            /** Theorem */
            theorem: string;
        };
        /** BenchmarkRef */
        BenchmarkRef: {
            /** List */
            list: string;
            /** Task Id */
            task_id: string;
        };
        /** BenchmarkReport */
        BenchmarkReport: {
            budget: components["schemas"]["AttemptBudget"];
            /** Censored Runtimes Seconds */
            censored_runtimes_seconds: number[];
            cost_per_proof: components["schemas"]["Cost"] | null;
            /** Failures By Class */
            failures_by_class: {
                [key: string]: number;
            };
            /** Pass At K */
            pass_at_k: {
                [key: string]: number;
            };
            /** Problems */
            problems: number;
            /** Samples */
            samples: number;
            /** Solved Problems */
            solved_problems: number;
            /** Times To Proof Seconds */
            times_to_proof_seconds: number[];
            total_cost: components["schemas"]["Cost"];
        };
        /**
         * Block
         * @description One part of the exported document.
         */
        Block: {
            /**
             * Kind
             * @enum {string}
             */
            kind: "title" | "section" | "subsection" | "text" | "item" | "code";
            /** Text */
            text: string;
        };
        /**
         * CalculationStudy
         * @description CAS ``operations`` applied in order to ``expression``, as evidence about the run's target.
         */
        CalculationStudy: {
            /** Expression */
            expression: string;
            /** Operations */
            operations: ("simplify" | "expand" | "factor" | "solve" | "evaluate")[];
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            study: "calculation";
        };
        /**
         * CaseResult
         * @description What one version did on one golden case.
         */
        CaseResult: {
            /** Case Id */
            case_id: string;
            /** Expects Success */
            expects_success: boolean;
            /** Model Calls */
            model_calls: number;
            /** Passed */
            passed: boolean;
        };
        /**
         * CommandAck
         * @description Server acknowledgement of an executed command.
         */
        CommandAck: {
            /**
             * Audit Event Id
             * Format: uuid
             */
            audit_event_id: string;
            /** Command Id */
            command_id: string;
            /**
             * Duplicate
             * @description True if this repeats the answer to an earlier send.
             */
            duplicate: boolean;
            /**
             * Run Id
             * Format: uuid
             */
            run_id: string;
            run_status: components["schemas"]["RunStatus"];
            /**
             * State Version
             * @description Sequence of the audit event; the new state version.
             */
            state_version: number;
            /**
             * Status
             * @default accepted
             * @constant
             */
            status: "accepted";
        };
        /**
         * CommandRequest
         * @description Body of ``POST /runs/{run_id}/commands`` (UI §16.3).
         */
        CommandRequest: {
            /** Agent Id */
            agent_id?: string | null;
            /** Branch Id */
            branch_id?: string | null;
            /** Command Id */
            command_id: string;
            /** Expected State Version */
            expected_state_version: number;
            /**
             * Parameters
             * @default {}
             */
            parameters: {
                [key: string]: components["schemas"]["JsonValue"];
            };
            /** Proof Node Id */
            proof_node_id?: string | null;
            /** Requested By */
            requested_by: string;
            /**
             * Run Id
             * Format: uuid
             */
            run_id: string;
            /** Type */
            type: string;
        };
        /**
         * ComparisonReport
         * @description Configuration ``a`` against ``b`` on one metric, with seeds and intervals.
         */
        ComparisonReport: {
            a: components["schemas"]["MetricSummary"];
            b: components["schemas"]["MetricSummary"];
            /** Confidence */
            confidence: number;
            /** Difference Ci High */
            difference_ci_high: number;
            /** Difference Ci Low */
            difference_ci_low: number;
            /** Difference Mean */
            difference_mean: number;
            /** Metric */
            metric: string;
        };
        /** Concept */
        Concept: {
            /** Doc */
            doc: string | null;
            /** In Statement */
            in_statement: boolean;
            /** Module */
            module: string | null;
            /** Name */
            name: string;
            object_class: components["schemas"]["ObjectClass"];
            /** Type */
            type: string;
        };
        /**
         * Configuration
         * @description One measured configuration.
         */
        Configuration: {
            /**
             * Active
             * @default false
             */
            active: boolean;
            /** Benchmark */
            benchmark: string;
            budget: components["schemas"]["AttemptBudget"];
            /** Code Commit */
            code_commit: string | null;
            cost_per_run: components["schemas"]["Cost"] | null;
            /** Description */
            description: string | null;
            /** Group */
            group: string | null;
            /** Id */
            id: string;
            kind: components["schemas"]["ConfigurationKind"];
            /** Name */
            name: string;
            /** Runs */
            runs: components["schemas"]["MeasuredRun"][];
            /** Settings */
            settings: {
                [key: string]: string;
            };
            /** Source */
            source: string;
            spread: components["schemas"]["MetricSummary"] | null;
        };
        /**
         * ConfigurationKind
         * @enum {string}
         */
        ConfigurationKind: "MODEL" | "STRATEGY" | "ABLATION" | "TRAINING";
        /** ConfigurationList */
        ConfigurationList: {
            /** Configurations */
            configurations: components["schemas"]["Configuration"][];
        };
        /**
         * Cost
         * @description Compute per ADR-0003; ``tokens`` is ``None`` if not measured. Averages are fractional.
         */
        Cost: {
            /** Model Calls */
            model_calls: number;
            /** Runtime Seconds */
            runtime_seconds: number;
            /** Tokens */
            tokens: number | null;
        };
        /**
         * Count
         * @description A key with its number of occurrences.
         */
        Count: {
            /** Count */
            count: number;
            /** Key */
            key: string;
        };
        /**
         * CounterexampleConditions
         * @description The statement an assignment violates: it meets every hypothesis and falsifies the claim.
         *
         *     Relations are written in the conjecture language of ``mathlab.refutation``, e.g. ``x > 0``.
         *     The variables are a list, because their order is the one of the quantifiers.
         */
        CounterexampleConditions: {
            /** Claim */
            claim: string;
            /**
             * Hypotheses
             * @default []
             */
            hypotheses: string[];
            /** Variables */
            variables: components["schemas"]["VariableDomain"][];
        };
        /** CounterexampleExport */
        CounterexampleExport: {
            /** Assignment */
            assignment: {
                [key: string]: components["schemas"]["JsonValue"];
            };
            check: components["schemas"]["RecordedCheck"];
            conditions: components["schemas"]["CounterexampleConditions"];
            /**
             * Counterexample Id
             * Format: uuid
             */
            counterexample_id: string;
            /** Description */
            description: string;
            /**
             * Formal Statement Id
             * Format: uuid
             */
            formal_statement_id: string;
            /**
             * Format
             * @default mathlab.counterexample/1
             * @constant
             */
            format: "mathlab.counterexample/1";
            /**
             * Found At
             * Format: date-time
             */
            found_at: string;
            /** Hypothesis Id */
            hypothesis_id: string | null;
            lean: components["schemas"]["LeanWitness"];
            /**
             * Run Id
             * Format: uuid
             */
            run_id: string;
            simulation: components["schemas"]["SimulationRunCompleted"] | null;
            source: components["schemas"]["SourceRef"] | null;
            /** Statement */
            statement: string;
        };
        /**
         * DependencyStatus
         * @enum {string}
         */
        DependencyStatus: "VERIFIED" | "ASSUMPTION" | "INTRODUCED" | "AXIOM" | "NOT_VERIFIED";
        /**
         * DocumentKind
         * @description What an imported document is.
         * @enum {string}
         */
        DocumentKind: "PAPER" | "DATASET" | "SIMULATION_MODEL";
        /**
         * EpistemicLevel
         * @description The seven epistemic levels of ARCH §1.2.
         * @enum {string}
         */
        EpistemicLevel: "CONJECTURED" | "NUMERICALLY_SUPPORTED" | "SYMBOLICALLY_DERIVED" | "PARTIALLY_PROVEN" | "FORMALLY_VERIFIED" | "REFUTED" | "UNRESOLVED";
        /**
         * ErrorResponse
         * @description Body of every error response.
         */
        ErrorResponse: {
            /** Details */
            details?: {
                [key: string]: unknown;
            }[] | null;
            error: components["schemas"]["ErrorType"];
            failure_code?: components["schemas"]["FailureCode"] | null;
            /** Message */
            message: string;
            /**
             * Trace Id
             * Format: uuid
             */
            trace_id: string;
        };
        /**
         * ErrorType
         * @enum {string}
         */
        ErrorType: "VALIDATION_ERROR" | "NOT_FOUND" | "METHOD_NOT_ALLOWED" | "FORBIDDEN" | "CONFLICT" | "PAYLOAD_TOO_LARGE" | "DOMAIN_FAILURE" | "TIMEOUT" | "CANCELLED" | "UNAVAILABLE" | "INTERNAL_ERROR";
        /**
         * Estimate
         * @description A model estimate, labelled as such; ``source_attempt_id`` reported it.
         */
        Estimate: {
            /**
             * Kind
             * @default ESTIMATE
             * @constant
             */
            kind: "ESTIMATE";
            /**
             * Source Attempt Id
             * Format: uuid
             */
            source_attempt_id: string;
            /** Value */
            value: number;
        };
        /**
         * EvaluationRun
         * @description A benchmark evaluation over a fixed benchmark version.
         */
        EvaluationRun: {
            /**
             * Attempt Ids
             * @default []
             */
            attempt_ids: string[];
            /** Benchmark Id */
            benchmark_id: string;
            /** Benchmark Version */
            benchmark_version: string;
            /** Configuration */
            configuration?: {
                [key: string]: components["schemas"]["JsonValue"];
            };
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Metrics */
            metrics?: {
                [key: string]: components["schemas"]["JsonValue"];
            };
            /** Version */
            version: number;
        };
        /**
         * EventEnvelope
         * @description Envelope of a single domain event.
         */
        EventEnvelope: {
            /** Agent Id */
            agent_id?: string | null;
            /**
             * Event Id
             * Format: uuid
             */
            event_id: string;
            /** Parent Event Id */
            parent_event_id?: string | null;
            /** Payload */
            payload: {
                [key: string]: components["schemas"]["JsonValue"];
            };
            /** Privacy Classification */
            privacy_classification?: string | null;
            /** Problem Id */
            problem_id?: string | null;
            /** Proof Node Id */
            proof_node_id?: string | null;
            /**
             * Run Id
             * Format: uuid
             */
            run_id: string;
            /** Schema Version */
            schema_version: number;
            /** Sequence */
            sequence: number;
            /**
             * Timestamp
             * Format: date-time
             */
            timestamp: string;
            /**
             * Trace Id
             * Format: uuid
             */
            trace_id: string;
            /** Type */
            type: string;
            /** Verification Artifact Id */
            verification_artifact_id?: string | null;
        };
        /**
         * Explanation
         * @description One immutable version of the explanation of one proof at one depth.
         */
        Explanation: {
            /**
             * Checked
             * @default false
             * @constant
             */
            checked: false;
            /**
             * Depth
             * @enum {string}
             */
            depth: "BEGINNER" | "EXPERT";
            /**
             * Explanation Id
             * Format: uuid
             */
            explanation_id: string;
            /** Model Version */
            model_version: string;
            /** Paragraphs */
            paragraphs: components["schemas"]["Paragraph"][];
            /** Previous Explanation Id */
            previous_explanation_id: string | null;
            /** Prompt Sha256 */
            prompt_sha256: string;
            /** Prompt Version */
            prompt_version: string;
            /** Statement Hash */
            statement_hash: string;
            /** Text */
            text: string;
            /**
             * Verification Result Id
             * Format: uuid
             */
            verification_result_id: string;
            /** Version */
            version: number;
        };
        /** @enum {string} */
        ExportFormat: "markdown" | "latex" | "pdf" | "lean";
        /**
         * FailureClass
         * @description ARCH §9.3 classes plus ``UNCLASSIFIED`` (backlog addition).
         * @enum {string}
         */
        FailureClass: "SYNTAX_ERROR" | "TYPE_ERROR" | "MISSING_LEMMA" | "INVALID_INFERENCE" | "COUNTEREXAMPLE_FOUND" | "SEARCH_EXHAUSTED" | "CIRCULAR_DEPENDENCY" | "SEMANTIC_MISMATCH" | "RESOURCE_EXHAUSTION" | "UNCLASSIFIED";
        /**
         * FailureCode
         * @description The failure catalogue of ARCH §9.3.
         * @enum {string}
         */
        FailureCode: "SYNTAX_ERROR" | "TYPE_ERROR" | "MISSING_LEMMA" | "INVALID_INFERENCE" | "COUNTEREXAMPLE_FOUND" | "SEARCH_EXHAUSTED" | "CIRCULAR_DEPENDENCY" | "SEMANTIC_MISMATCH" | "RESOURCE_EXHAUSTION";
        /**
         * FidelityItem
         * @description One question of the review checklist, derived from the canonical form (F-03.02).
         * @enum {string}
         */
        FidelityItem: "VARIABLES_AND_TYPES" | "QUANTIFIERS" | "HYPOTHESES" | "GOAL" | "DOMAIN" | "EXCEPTIONS" | "NOT_TRIVIAL";
        /**
         * FidelityReviewRequest
         * @description Body of ``POST /problems/{id}/fidelity-reviews``: a person's answers, never a statement.
         */
        FidelityReviewRequest: {
            /**
             * Checklist
             * @description Answer to every checklist item; only all true approves the statement.
             */
            checklist: {
                [key: string]: boolean;
            };
            /**
             * Exceptions
             * @description Excluded cases; same rules as scope.
             */
            exceptions?: string[] | null;
            /**
             * Notes
             * @description Required for a rejection.
             */
            notes?: string | null;
            /**
             * Scope
             * @description Restrictions of the domain beyond the statement; only with an approval. Omitted keeps the recorded ones, [] removes them.
             */
            scope?: string[] | null;
        };
        /**
         * ForkRunRequest
         * @description Body of ``POST /runs/{id}/fork``; without a value the source run's limit applies.
         */
        ForkRunRequest: {
            /** Model Calls */
            model_calls?: number | null;
            /** Runtime Seconds */
            runtime_seconds?: number | null;
            /**
             * Sequence
             * @description Last source event of the fork; empty for a re-run.
             */
            sequence?: number | null;
        };
        /** Goal */
        Goal: {
            /** Hypotheses */
            hypotheses: components["schemas"]["Hypothesis"][];
            /** Target */
            target: string;
        };
        /**
         * GoldenSuiteRequest
         * @description Body of ``POST /golden-suite/runs``; without ``task_ids`` every task runs.
         */
        GoldenSuiteRequest: {
            /**
             * Ks
             * @description The k of Pass@k, each at least 1.
             * @default [
             *       1
             *     ]
             */
            ks: number[];
            /**
             * Model Calls
             * @default 4
             */
            model_calls: number;
            /**
             * Runtime Seconds
             * @default 300
             */
            runtime_seconds: number;
            /**
             * Samples
             * @default 1
             */
            samples: number;
            /** Task Ids */
            task_ids?: string[] | null;
        };
        /** Health */
        Health: {
            /** Api Version */
            api_version: string;
            /**
             * Status
             * @constant
             */
            status: "ok";
        };
        /** Hypothesis */
        Hypothesis: {
            /** Name */
            name: string;
            /** Type */
            type: string;
        };
        /** HypothesisDependency */
        HypothesisDependency: {
            /** Introduced By */
            introduced_by: number | null;
            /** Name */
            name: string;
            status: components["schemas"]["DependencyStatus"];
            /** Type */
            type: string;
        };
        /**
         * ImportProblemRequest
         * @description Body of ``POST /problems``: the input only, never a confirmed target or a status.
         */
        ImportProblemRequest: {
            /**
             * Content
             * @description Kept byte for byte.
             */
            content: string;
            /**
             * Format
             * @enum {string}
             */
            format: "TEXT" | "LATEX" | "LEAN";
            /**
             * Informal Statement
             * @description Required for LEAN.
             */
            informal_statement?: string | null;
            /** Source */
            source?: string | null;
            /** Title */
            title: string;
        };
        /**
         * ImportSectionRequest
         * @description Body of ``POST /sources/{id}/problems``.
         */
        ImportSectionRequest: {
            /**
             * Section
             * @description Index of the section from ``GET /sources/{id}``.
             */
            section: number;
        };
        /**
         * ImportSourceRequest
         * @description Body of ``POST /sources``: the document and what it is, never a claim about its content.
         */
        ImportSourceRequest: {
            /**
             * Content
             * @description The document, at most 33554432 bytes once decoded.
             */
            content: string;
            /**
             * Content Encoding
             * @description Use base64 for a document that is not UTF-8 text.
             * @default utf-8
             * @enum {string}
             */
            content_encoding: "utf-8" | "base64";
            kind: components["schemas"]["DocumentKind"];
            /**
             * Media Type
             * @description A paper must be text or LaTeX, e.g. text/markdown or application/x-latex.
             */
            media_type: string;
            /**
             * Origin
             * @description Where it came from.
             */
            origin?: string | null;
            /** Title */
            title: string;
        };
        /** ImportedDocument */
        ImportedDocument: {
            /** Document */
            document: string;
            /**
             * Event Id
             * Format: uuid
             */
            event_id: string;
            /**
             * Source Id
             * Format: uuid
             */
            source_id: string;
            /**
             * Stream Id
             * Format: uuid
             */
            stream_id: string;
        };
        /** ImportedProblem */
        ImportedProblem: {
            /**
             * Event Id
             * Format: uuid
             */
            event_id: string;
            /** Original */
            original: string;
            /**
             * Problem Id
             * Format: uuid
             */
            problem_id: string;
            /**
             * Stream Id
             * Format: uuid
             */
            stream_id: string;
        };
        /** ImportedSection */
        ImportedSection: {
            /**
             * Event Id
             * Format: uuid
             */
            event_id: string;
            /** Original */
            original: string;
            /**
             * Problem Id
             * Format: uuid
             */
            problem_id: string;
            /** Source */
            source: string;
            /**
             * Stream Id
             * Format: uuid
             */
            stream_id: string;
        };
        /**
         * IndependentCheckReport
         * @description Result of the external kernel check of one theorem (F-04.13).
         */
        IndependentCheckReport: {
            /** Cpu Seconds */
            cpu_seconds?: number | null;
            /** Exit Code */
            exit_code: number | null;
            /** Output */
            output: string;
            /** Passed */
            passed: boolean;
            /** Theorem */
            theorem: string;
            /** Timed Out */
            timed_out: boolean;
            /**
             * Tool
             * @default nanoda
             */
            tool: string;
        };
        /**
         * Insight
         * @description A result the checker confirmed.
         */
        Insight: {
            /**
             * At
             * Format: date-time
             */
            at: string;
            /**
             * Kind
             * @enum {string}
             */
            kind: "PROOF" | "LEMMA" | "COUNTEREXAMPLE";
            /** Label */
            label: string;
            /**
             * Run Id
             * Format: uuid
             */
            run_id: string;
        };
        JsonValue: unknown;
        /**
         * KnowledgeEdge
         * @description One typed, directed relation of the knowledge graph.
         */
        KnowledgeEdge: {
            /** Confidence */
            confidence?: number | null;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /**
             * Edge Id
             * Format: uuid
             */
            edge_id: string;
            /**
             * From Object Id
             * Format: uuid
             */
            from_object_id: string;
            /** Proof Artifact Id */
            proof_artifact_id: string | null;
            provenance: components["schemas"]["Provenance"];
            /**
             * Quarantined
             * @description True for every edge below ``VERIFIED``, including every ``SIMILAR_TO`` edge.
             */
            readonly quarantined: boolean;
            relation: components["schemas"]["Relation"];
            /**
             * Source Id
             * Format: uuid
             */
            source_id: string;
            /**
             * To Object Id
             * Format: uuid
             */
            to_object_id: string;
            /** @description ``SIMILAR`` for ``SIMILAR_TO``, else ``VERIFIED`` or ``PLAUSIBLE`` by status. */
            readonly trust_level: components["schemas"]["TrustLevel"];
            verification_status: components["schemas"]["VerificationStatus"];
        };
        /** KnowledgeGraph */
        KnowledgeGraph: {
            /**
             * Domains
             * @description Object ID to the domain of the problem it comes from. An object whose source run has no classification is absent: its domain is not recorded.
             */
            domains: {
                [key: string]: string;
            };
            /**
             * Edges
             * @description Typed relations; each keeps its own verification status and provenance.
             */
            edges: components["schemas"]["KnowledgeEdge"][];
            /** Objects */
            objects: components["schemas"]["KnowledgeObject"][];
        };
        /**
         * KnowledgeHit
         * @description One theorem or lemma the search found.
         */
        KnowledgeHit: {
            /**
             * Duplicates
             * @description Further usable entries with the same statement and domain.
             */
            duplicates: string[];
            /** @description The stored object; trust_level and quarantined mark an unverified one. */
            entry: components["schemas"]["KnowledgeObject"];
            /**
             * Reason
             * @description Why validation rejected the hit; empty for a usable one.
             */
            reason: string;
            /** Score */
            score: number;
            /**
             * Stages
             * @description Retrieval stages that found the hit.
             */
            stages: components["schemas"]["Stage"][];
            /**
             * Statement
             * @description Formal statement; null if none is stored.
             */
            statement: string | null;
            /** @description Domain of the statement beyond its types. */
            validity: components["schemas"]["ValidityScope"];
        };
        /**
         * KnowledgeObject
         * @description One node of the knowledge graph.
         */
        KnowledgeObject: {
            /** Content */
            content?: {
                [key: string]: components["schemas"]["JsonValue"];
            };
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /** Name */
            name: string;
            object_class: components["schemas"]["ObjectClass"];
            /**
             * Object Id
             * Format: uuid
             */
            object_id: string;
            /** Proof Artifact Id */
            proof_artifact_id: string | null;
            /**
             * Quarantined
             * @description True for every object below ``VERIFIED``.
             */
            readonly quarantined: boolean;
            /**
             * Source Id
             * Format: uuid
             */
            source_id: string;
            /** @description ``VERIFIED`` for a verified object, ``PLAUSIBLE`` otherwise. */
            readonly trust_level: components["schemas"]["TrustLevel"];
            verification_status: components["schemas"]["VerificationStatus"];
        };
        /** KnowledgeSearchResult */
        KnowledgeSearchResult: {
            /**
             * Rejected
             * @description Best first; unverified or unsuitable for the goal, see reason.
             */
            rejected: components["schemas"]["KnowledgeHit"][];
            /**
             * Rejected Total
             * @description Number of rejected hits before the limit.
             */
            rejected_total: number;
            /**
             * Stages
             * @description Stages that ran; without SEMANTIC if no embedding model answered.
             */
            stages: components["schemas"]["Stage"][];
            /**
             * Usable
             * @description Best first; only verified entries.
             */
            usable: components["schemas"]["KnowledgeHit"][];
        };
        /**
         * LaboratoryComparison
         * @description Configuration ``a`` against ``b``.
         */
        LaboratoryComparison: {
            a: components["schemas"]["Configuration"];
            b: components["schemas"]["Configuration"];
            budget: components["schemas"]["AttemptBudget"];
            report: components["schemas"]["ComparisonReport"];
            /** Significant */
            significant: boolean;
        };
        /**
         * LeanWitness
         * @description The existence statement with the assignment as witness, as a complete Lean file.
         */
        LeanWitness: {
            /** Source */
            source: string;
            /** Toolchain */
            toolchain: string;
        };
        /** LemmaSection */
        LemmaSection: {
            /** Archive */
            archive?: string | null;
            /**
             * Lemma Id
             * Format: uuid
             */
            lemma_id: string;
            /** Name */
            name: string;
            /** Proof Code */
            proof_code?: string | null;
            /** Statement */
            statement?: string | null;
            status: components["schemas"]["VerificationStatus"];
            /** Verification Result Id */
            verification_result_id?: string | null;
        };
        /**
         * LibraryReference
         * @description Exact reference to a theorem in a versioned library (ARCH §21: no hallucinated lemmas).
         */
        LibraryReference: {
            /**
             * Library
             * @description e.g. Mathlib
             */
            library: string;
            /**
             * Library Version
             * @description commit or release tag
             */
            library_version: string;
            /**
             * Name
             * @description fully qualified name, e.g. Nat.add_comm
             */
            name: string;
        };
        /**
         * MeasuredRun
         * @description One repetition.
         */
        MeasuredRun: {
            /** Problems */
            problems: number;
            /** Seed */
            seed: number | null;
            /** Solved */
            solved: number;
            /** Success Rate */
            success_rate: number;
        };
        /**
         * MethodExperienceList
         * @description Experience per proof method, from checker results only.
         */
        MethodExperienceList: {
            /**
             * Methods
             * @description By method ID; a method without attempt has zero counts.
             */
            methods: components["schemas"]["MethodStats"][];
            /**
             * Problem Class
             * @description The requested class; null for all classes.
             */
            problem_class: string | null;
            /**
             * Problem Classes
             * @description Every class with at least one attempt.
             */
            problem_classes: string[];
        };
        /**
         * MethodStats
         * @description The ARCH §5.2 experience fields of one method, for one problem class or all.
         */
        MethodStats: {
            /** Attempts */
            attempts: number;
            /** Common Failures */
            common_failures: components["schemas"]["Count"][];
            /** Finished */
            finished: number;
            /** Helpful Combinations */
            helpful_combinations: components["schemas"]["Count"][];
            /** Mean Duration Ms */
            mean_duration_ms: number | null;
            /** Mean Model Calls */
            mean_model_calls: number | null;
            /** Method */
            method: string;
            /** Observed Valid Classes */
            observed_valid_classes: string[];
            /** Preferred Models */
            preferred_models: components["schemas"]["ModelPreference"][];
            /** Problem Class */
            problem_class: string | null;
            /** Problems */
            problems: number;
            /** Success By Class */
            success_by_class: {
                [key: string]: number | null;
            };
            /** Success Rate */
            success_rate: number | null;
            /** Verified */
            verified: number;
        };
        /**
         * MetricSummary
         * @description Spread and confidence interval of one metric over ``seeds`` repetitions.
         */
        MetricSummary: {
            /** Ci High */
            ci_high: number;
            /** Ci Low */
            ci_low: number;
            /** Mean */
            mean: number;
            /** Seeds */
            seeds: number;
            /** Std */
            std: number;
        };
        /** MetricsView */
        MetricsView: {
            /**
             * Events By Type
             * @default {}
             */
            events_by_type: {
                [key: string]: number;
            };
            /**
             * Failures By Code
             * @default {}
             */
            failures_by_code: {
                [key: string]: number;
            };
            /**
             * Model Calls Used
             * @default 0
             */
            model_calls_used: number;
            /**
             * Runtime Seconds Used
             * @default 0
             */
            runtime_seconds_used: number;
            /**
             * Steps Proposed
             * @default 0
             */
            steps_proposed: number;
            /**
             * Steps Rejected
             * @default 0
             */
            steps_rejected: number;
            /**
             * Steps Verified
             * @default 0
             */
            steps_verified: number;
            /** Tokens Used */
            tokens_used?: number | null;
        };
        /** ModelPreference */
        ModelPreference: {
            /** Attempts */
            attempts: number;
            /** Configuration */
            configuration: string;
            /** Verified */
            verified: number;
        };
        /** NodeView */
        NodeView: {
            /** Goal */
            goal: string;
            /** Parent Node Id */
            parent_node_id: string | null;
            /** @default WAITING */
            status: components["schemas"]["ProofNodeStatus"];
        };
        /**
         * ObjectClass
         * @description The 15 object classes of ARCH §11.1; they include the node types of UI §6.1.
         * @enum {string}
         */
        ObjectClass: "Problem" | "FormalStatement" | "Definition" | "Theorem" | "Lemma" | "Equation" | "Expression" | "Proof" | "ProofMethod" | "Concept" | "Counterexample" | "Experiment" | "Model" | "Publication" | "AgentRun";
        /**
         * ObjectReuse
         * @description Real reuse of an object: only steps the checker verified count.
         */
        ObjectReuse: {
            /**
             * Object Id
             * Format: uuid
             */
            object_id: string;
            /**
             * Problems
             * @description Problems other than the object's origin, earliest reuse first.
             */
            problems: components["schemas"]["ReusingProblem"][];
        };
        /**
         * OperatingMode
         * @description The five operating modes of a run (ARCH §3.3).
         * @enum {string}
         */
        OperatingMode: "BLIND_REDISCOVERY" | "ASSISTED_REDISCOVERY" | "ALTERNATIVE_PROOF" | "CONJECTURE_RESEARCH" | "MATHEMATICAL_EXPLORATION";
        /** Overview */
        Overview: {
            /** Active Runs */
            active_runs: components["schemas"]["ActiveRun"][];
            /** Problems */
            problems: components["schemas"]["ProblemRow"][];
            success: components["schemas"]["SuccessMetrics"];
            /** Warnings */
            warnings: components["schemas"]["OverviewWarning"][];
        };
        /** OverviewCost */
        OverviewCost: {
            /** Cost */
            cost?: number | null;
            /**
             * Model Calls
             * @default 0
             */
            model_calls: number;
            /** Tokens */
            tokens?: number | null;
        };
        /** OverviewWarning */
        OverviewWarning: {
            /**
             * Code
             * @enum {string}
             */
            code: "RUN_FAILED" | "RUN_PAUSED" | "BUDGET_EXHAUSTED";
            /** Message */
            message: string;
            /**
             * Problem Id
             * Format: uuid
             */
            problem_id: string;
            /**
             * Run Id
             * Format: uuid
             */
            run_id: string;
        };
        /**
         * Paragraph
         * @description One paragraph of an explanation; without ``references`` it is not proven.
         */
        Paragraph: {
            /**
             * References
             * @default []
             */
            references: components["schemas"]["Reference"][];
            /** Text */
            text: string;
        };
        /**
         * PossiblePremises
         * @description Premises that could serve the object's statement; none of them counts as used.
         */
        PossiblePremises: {
            availability: components["schemas"]["PremiseAvailability"];
            /**
             * Object Id
             * Format: uuid
             */
            object_id: string;
            /**
             * Premises
             * @description Best first; empty unless availability is AVAILABLE.
             * @default []
             */
            premises: components["schemas"]["PremiseSuggestion"][];
        };
        /**
         * Premise
         * @description A theorem or axiom a step relies on.
         */
        Premise: {
            /** Cited */
            cited: boolean;
            /** Kind */
            kind: string;
            /** Module */
            module: string | null;
            /** Name */
            name: string;
            /** Type */
            type: string;
        };
        /**
         * PremiseAvailability
         * @enum {string}
         */
        PremiseAvailability: "AVAILABLE" | "NOT_CONFIGURED" | "NOT_READY" | "NO_STATEMENT";
        /** PremiseDependency */
        PremiseDependency: {
            /** Cited */
            cited: boolean;
            /** Module */
            module: string | null;
            /** Name */
            name: string;
            status: components["schemas"]["DependencyStatus"];
            /** Type */
            type: string;
        };
        /** PremiseSuggestion */
        PremiseSuggestion: {
            /** Name */
            name: string;
            /**
             * Reference
             * @description Exact library reference: Mathlib@<rev>/<module>:<name>.
             */
            reference: string;
            /** Type */
            type: string;
        };
        /** ProblemRow */
        ProblemRow: {
            /** Active Runs */
            active_runs: number;
            /** Agents Active */
            agents_active: number;
            benchmark: components["schemas"]["BenchmarkRef"] | null;
            cost: components["schemas"]["OverviewCost"];
            /** Last Activity */
            last_activity: string | null;
            last_insight: components["schemas"]["Insight"] | null;
            /** Latest Run Id */
            latest_run_id: string | null;
            /**
             * Problem Id
             * Format: uuid
             */
            problem_id: string;
            /** Projects */
            projects: string[];
            recommendation: components["schemas"]["Recommendation"];
            /** Runs */
            runs: number;
            status: components["schemas"]["ProblemStatus"];
            /** Title */
            title: string;
        };
        /**
         * ProblemSection
         * @description The problem as submitted.
         */
        ProblemSection: {
            /** Informal Statement */
            informal_statement?: string | null;
            /** Input Format */
            input_format?: string | null;
            /** Mode */
            mode: string | null;
            /** Original */
            original?: string | null;
            /** Original Text */
            original_text?: string | null;
            /** Problem Id */
            problem_id: string | null;
            /** Title */
            title: string | null;
        };
        /**
         * ProblemStatus
         * @enum {string}
         */
        ProblemStatus: "PROVED" | "IN_PROGRESS" | "OPEN" | "NOT_STARTED";
        /**
         * ProfileRef
         * @description The profile version a run used.
         */
        ProfileRef: {
            /** Content Hash */
            content_hash: string;
            /** Name */
            name: string;
            /** Version */
            version: number;
        };
        /**
         * ProfileSummary
         * @description A configured profile with its latest version.
         */
        ProfileSummary: {
            /**
             * Applies To
             * @default NEW_RUNS
             * @constant
             */
            applies_to: "NEW_RUNS";
            latest: components["schemas"]["ProfileVersion"];
            /** Name */
            name: string;
        };
        /**
         * ProfileVersion
         * @description One stored version of a profile.
         */
        ProfileVersion: {
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            profile: components["schemas"]["AgentProfile"];
            ref: components["schemas"]["ProfileRef"];
        };
        /**
         * PromoteWorkflowRequest
         * @description Body of ``POST /workflow-standards``.
         */
        PromoteWorkflowRequest: {
            /**
             * Version
             * @description Empty means the latest version.
             */
            version?: number | null;
            /**
             * Workflow
             * @description Name of a stored workflow.
             */
            workflow: string;
        };
        /** ProofGraph */
        ProofGraph: {
            graph: components["schemas"]["ProofGraphView"];
            /**
             * Run Id
             * Format: uuid
             */
            run_id: string;
            /** Sequence */
            sequence: number;
        };
        /** ProofGraphView */
        ProofGraphView: {
            /**
             * Attempts
             * @default {}
             */
            attempts: {
                [key: string]: components["schemas"]["AttemptView"];
            };
            /**
             * Nodes
             * @default {}
             */
            nodes: {
                [key: string]: components["schemas"]["NodeView"];
            };
            /**
             * Steps
             * @default {}
             */
            steps: {
                [key: string]: components["schemas"]["StepView"];
            };
        };
        /** ProofNodeDetail */
        ProofNodeDetail: {
            node: components["schemas"]["NodeView"];
            /**
             * Node Id
             * Format: uuid
             */
            node_id: string;
            /**
             * Run Id
             * Format: uuid
             */
            run_id: string;
            /** Sequence */
            sequence: number;
            /**
             * Steps
             * @description Steps proposed for this node.
             */
            steps: {
                [key: string]: components["schemas"]["StepView"];
            };
        };
        /**
         * ProofNodeStatus
         * @description Status of a node in the proof search graph (UI §4.3).
         * @enum {string}
         */
        ProofNodeStatus: "VERIFIED" | "RUNNING" | "WAITING" | "FAILED" | "CONJECTURED" | "ABANDONED" | "REFUTED";
        /**
         * ProofReport
         * @description One immutable version of the report of a run.
         */
        ProofReport: {
            content: components["schemas"]["ReportContent"];
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /** Previous Report Id */
            previous_report_id: string | null;
            /**
             * Report Id
             * Format: uuid
             */
            report_id: string;
            /**
             * Run Id
             * Format: uuid
             */
            run_id: string;
            /**
             * Scheme
             * @default 1
             */
            scheme: number;
            /** Sequence */
            sequence: number;
            /** Version */
            version: number;
        };
        /**
         * ProofSection
         * @description One checked proof of the target.
         */
        ProofSection: {
            /**
             * Attempt Id
             * Format: uuid
             */
            attempt_id: string;
            derivation?: components["schemas"]["ProofSteps"] | null;
            /**
             * Explanations
             * @default []
             */
            explanations: components["schemas"]["Explanation"][];
            /** Proof Code */
            proof_code?: string | null;
            verification: components["schemas"]["VerificationSection"];
            /**
             * Verification Result Id
             * Format: uuid
             */
            verification_result_id: string;
        };
        /** ProofStep */
        ProofStep: {
            /** Declaration */
            declaration: string;
            /** Goals After */
            goals_after: components["schemas"]["Goal"][];
            /** Goals Before */
            goals_before: components["schemas"]["Goal"][];
            /** Hypotheses */
            hypotheses: components["schemas"]["UsedHypothesis"][];
            /** Index */
            index: number;
            /** Line */
            line: number;
            /** Opened By */
            opened_by: number[];
            /** Parent */
            parent: number | null;
            /** Premises */
            premises: components["schemas"]["Premise"][];
            /** Proved By */
            proved_by: number[];
            /** Tactic */
            tactic: string;
            /** Text */
            text: string;
        };
        /**
         * ProofSteps
         * @description Accepted steps and concepts of one archived proof.
         */
        ProofSteps: {
            /** Concepts */
            concepts: components["schemas"]["Concept"][];
            /**
             * Formal Statement Id
             * Format: uuid
             */
            formal_statement_id: string;
            /** Premises */
            premises: components["schemas"]["Premise"][];
            /** Statement */
            statement: string;
            /** Statement Hash */
            statement_hash: string;
            /** Steps */
            steps: components["schemas"]["ProofStep"][];
            /** Theorem */
            theorem: string;
            /**
             * Verification Result Id
             * Format: uuid
             */
            verification_result_id: string;
        };
        /**
         * ProposalRequest
         * @description Body of ``POST /runs/{id}/proposals``: only the proof, never a target or a status.
         */
        ProposalRequest: {
            /**
             * Proof
             * @description Lean proof, e.g. `by simp`.
             */
            proof: string;
        };
        /** ProposalResult */
        ProposalResult: {
            /** Event Type */
            event_type: string;
            status: components["schemas"]["VerificationStatus"];
            /**
             * Step Id
             * Format: uuid
             */
            step_id: string;
        };
        /**
         * Provenance
         * @description Source, conditions, check status, artifact and version context of one claim.
         */
        Provenance: {
            /** Artifact */
            artifact?: string | null;
            /**
             * Conditions
             * @default []
             */
            conditions: string[];
            epistemic_level: components["schemas"]["EpistemicLevel"];
            /**
             * Library References
             * @default []
             */
            library_references: components["schemas"]["LibraryReference"][];
            source: components["schemas"]["SourceRef"];
            /** Verification Result Id */
            verification_result_id?: string | null;
            version_context: components["schemas"]["VersionContext"];
        };
        /**
         * RecheckReport
         * @description Result of the independent recheck of one source (F-04.06).
         */
        RecheckReport: {
            /** Cpu Seconds */
            cpu_seconds?: number | null;
            /** Exit Code */
            exit_code: number | null;
            /** Fresh */
            fresh: boolean;
            /** Output */
            output: string;
            /** Passed */
            passed: boolean;
            /** Timed Out */
            timed_out: boolean;
            /**
             * Tool
             * @default leanchecker
             */
            tool: string;
        };
        /** Recommendation */
        Recommendation: {
            /** Code */
            code: string;
            /**
             * Kind
             * @default RULE
             * @constant
             */
            kind: "RULE";
            /** Reason */
            reason: string;
        };
        /**
         * RecordedCheck
         * @description What the run recorded about the formal check; ``OPEN`` means that there was none.
         */
        RecordedCheck: {
            /** Artifact */
            artifact?: string | null;
            status: components["schemas"]["VerificationStatus"];
            /** Verification Result Id */
            verification_result_id?: string | null;
        };
        /**
         * Reference
         * @description One part of the checked proof that a paragraph names.
         */
        Reference: {
            /**
             * Kind
             * @enum {string}
             */
            kind: "STATEMENT" | "STEP" | "LEMMA";
            /** Value */
            value?: string | null;
        };
        /**
         * Relation
         * @description The twelve typed relations of ARCH §11.2 and UI §6.2.
         * @enum {string}
         */
        Relation: "USES_THEOREM" | "DEPENDS_ON" | "IS_EQUIVALENT_TO" | "IMPLIES" | "GENERALIZES" | "IS_SPECIAL_CASE_OF" | "USES_PROOF_METHOD" | "HAS_COUNTEREXAMPLE" | "PROVEN_BY" | "SIMILAR_TO" | "DERIVED_FROM" | "REQUIRES_ASSUMPTION";
        /**
         * RemainingBudget
         * @description Budget left after the usage in ``metrics``; never below zero (F-14.18).
         */
        RemainingBudget: {
            /** Model Calls */
            model_calls: number;
            /** Runtime Seconds */
            runtime_seconds: number;
            /** Tokens */
            tokens?: number | null;
        };
        /**
         * ReplayedState
         * @description Replay result with its origin.
         */
        ReplayedState: {
            /**
             * Sequence
             * @description Last event contained in the state.
             */
            sequence: number;
            /**
             * Snapshot Sequence
             * @description Sequence of the snapshot used, if any.
             */
            snapshot_sequence: number | null;
            /**
             * Snapshot Version
             * @description Format of the snapshot used, if any.
             */
            snapshot_version: number | null;
            state: components["schemas"]["ResearchState"];
        };
        /**
         * ReportContent
         * @description Everything a report says; two versions differ only if this differs.
         */
        ReportContent: {
            /** Attempts */
            attempts: components["schemas"]["AttemptSection"][];
            /**
             * Comparison Note
             * @default Correctness, length, cost and method are separate dimensions without a total score. Length is no criterion of truth.
             */
            comparison_note: string;
            /** Final Status */
            final_status: string | null;
            /** Lemmas */
            lemmas: components["schemas"]["LemmaSection"][];
            /** Library References */
            library_references: components["schemas"]["LibraryReference"][];
            /** Methods */
            methods: components["schemas"]["StrategySelected"][];
            metrics: components["schemas"]["RunMetrics"];
            /**
             * Notes
             * @default []
             */
            notes: string[];
            /**
             * Pending
             * @default [
             *       "EXPLANATIONS",
             *       "DIAGRAMS"
             *     ]
             */
            pending: ("EXPLANATIONS" | "DIAGRAMS")[];
            problem: components["schemas"]["ProblemSection"];
            /** Proofs */
            proofs: components["schemas"]["ProofSection"][];
            /** Simulations */
            simulations: components["schemas"]["SimulationRunCompleted"][];
            /** Sources */
            sources: components["schemas"]["SourceRef"][];
            /** Symbolic Results */
            symbolic_results: components["schemas"]["SymbolicCalculationCompleted"][];
            target: components["schemas"]["TargetSection"] | null;
        };
        /** ReportList */
        ReportList: {
            /**
             * Reports
             * @description Oldest first; empty without a proof.
             */
            reports: components["schemas"]["ReportVersion"][];
            /**
             * Run Id
             * Format: uuid
             */
            run_id: string;
        };
        /**
         * ReportPreview
         * @description The contents of one report version as the exports show them (F-21.08).
         */
        ReportPreview: {
            /** Blocks */
            blocks: components["schemas"]["Block"][];
        };
        /**
         * ReportVersion
         * @description One ``report.created`` with its time.
         */
        ReportVersion: {
            /** Artifact */
            artifact: string;
            /** Complete */
            complete: boolean;
            /** Covered Sequence */
            covered_sequence: number;
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /** Previous Report Id */
            previous_report_id?: string | null;
            /**
             * Report Id
             * Format: uuid
             */
            report_id: string;
            /** Verification Result Ids */
            verification_result_ids: string[];
            /** Version */
            version: number;
        };
        /** ResearchState */
        ResearchState: {
            /** Agents */
            agents: {
                [key: string]: {
                    [key: string]: components["schemas"]["AgentView"];
                };
            };
            /** Metrics */
            metrics: {
                [key: string]: components["schemas"]["MetricsView"];
            };
            /** Proof Graphs */
            proof_graphs: {
                [key: string]: components["schemas"]["ProofGraphView"];
            };
            /** Runs */
            runs: {
                [key: string]: components["schemas"]["RunView"];
            };
        };
        /**
         * ReusingProblem
         * @description A problem with a verified step that cites the object.
         */
        ReusingProblem: {
            /**
             * Problem Id
             * Format: uuid
             */
            problem_id: string;
            /** Run Ids */
            run_ids: string[];
            /** Title */
            title: string;
        };
        /** ReviewedStatement */
        ReviewedStatement: {
            /** Approved */
            approved: boolean;
            /**
             * Fidelity Review Id
             * Format: uuid
             */
            fidelity_review_id: string;
            /** Lean Code */
            lean_code: string;
            /**
             * Problem Id
             * Format: uuid
             */
            problem_id: string;
            /** Statement Hash */
            statement_hash: string;
        };
        /**
         * RootCountStudy
         * @description Where does the number of real roots change as ``parameter`` runs from ``low`` to ``high``?
         */
        RootCountStudy: {
            /**
             * Coefficients
             * @description Coefficients from the highest power down; they may depend on the parameter.
             */
            coefficients: string[];
            /** High */
            high: number;
            /** Low */
            low: number;
            /** Parameter */
            parameter: string;
            /** Polynomial */
            polynomial: string;
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            study: "root_count";
        };
        /**
         * RunBudget
         * @description Hard limits of a run (ADR-0003): model calls, tokens and wall-clock time.
         *
         *     F-24.06 adds optional quotas for reported costs, CPU and GPU seconds and per agent. ADR-0003
         *     sets no USD budget, so ``max_cost`` is ``None`` by default; it only acts on costs a
         *     provider actually reports, never on unmeasured calls.
         */
        RunBudget: {
            agent?: components["schemas"]["AgentQuota"] | null;
            /** Max Cost */
            max_cost?: number | null;
            /** Max Cpu Seconds */
            max_cpu_seconds?: number | null;
            /** Max Gpu Seconds */
            max_gpu_seconds?: number | null;
            /** Max Model Calls */
            max_model_calls: number;
            /** Max Runtime Seconds */
            max_runtime_seconds: number;
            /** Max Tokens */
            max_tokens?: number | null;
        };
        /**
         * RunCreated
         * @description First event of a run: what it works on and under which limits (F-14.18).
         *
         *     ``title`` names the problem for people, e.g. the golden task id. The statement fields are
         *     those of the confirmed formal target, so the run header needs no other source. They are
         *     ``None`` together for a run that takes a problem in (Workflow A, F-22.10): it looks for the
         *     formal statement, so there is no confirmed one yet.
         */
        RunCreated: {
            agent_quota?: components["schemas"]["AgentQuota"] | null;
            forked_from?: components["schemas"]["RunFork"] | null;
            /** Latex */
            latex?: string | null;
            /** Lean Code */
            lean_code?: string | null;
            /** Max Cost */
            max_cost?: number | null;
            /** Max Cpu Seconds */
            max_cpu_seconds?: number | null;
            /** Max Gpu Seconds */
            max_gpu_seconds?: number | null;
            /** Max Model Calls */
            max_model_calls: number;
            /** Max Runtime Seconds */
            max_runtime_seconds: number;
            /** Max Tokens */
            max_tokens?: number | null;
            mode: components["schemas"]["OperatingMode"];
            /** Natural Statement */
            natural_statement?: string | null;
            /** Post Processes */
            post_processes?: string | null;
            /**
             * Problem Id
             * Format: uuid
             */
            problem_id: string;
            profile?: components["schemas"]["ProfileRef"] | null;
            /** Project */
            project?: string | null;
            /** Started By */
            started_by?: string | null;
            /** Statement Hash */
            statement_hash?: string | null;
            /** Statement Id */
            statement_id?: string | null;
            /** Title */
            title: string;
        };
        /** RunDetail */
        RunDetail: {
            /** @description Problem, mode, limits and target; null for older runs and problem intakes. */
            created?: components["schemas"]["TargetedRunCreated"] | null;
            /** @description Problem, mode and limits of a problem intake, which has no target (F-22.10); null for every other run. */
            intake?: components["schemas"]["RunCreated"] | null;
            /** Last Sequence */
            last_sequence: number;
            /** @description Current limits after budget changes; null for older runs. */
            limits?: components["schemas"]["RunLimits"] | null;
            metrics: components["schemas"]["MetricsView"];
            /** Pause Reason */
            pause_reason?: string | null;
            remaining?: components["schemas"]["RemainingBudget"] | null;
            /**
             * Run Id
             * Format: uuid
             */
            run_id: string;
            /** @description UI §12.1 run metrics (F-09.05). */
            run_metrics: components["schemas"]["RunMetrics"];
            /** Started At */
            started_at?: string | null;
            /**
             * State Version
             * @description Sequence of the last accepted command; ``expected_state_version`` of the next command (F-14.05).
             */
            state_version: number;
            status: components["schemas"]["RunStatus"];
            /** Title */
            title?: string | null;
        };
        /**
         * RunFork
         * @description Provenance of a run forked from a historical state of another run (UI §9.3; F-19.08).
         *
         *     ``sequence`` is the last event of ``run_id`` the fork starts from; ``None`` marks a re-run
         *     with the same configuration from the start. The source run stays as it is.
         */
        RunFork: {
            /**
             * Run Id
             * Format: uuid
             */
            run_id: string;
            /** Sequence */
            sequence?: number | null;
        };
        /**
         * RunLimits
         * @description Current limits of a run: ``run.created`` with every budget change applied (F-20.12).
         */
        RunLimits: {
            /** Model Calls */
            model_calls: number;
            /** Runtime Seconds */
            runtime_seconds: number;
            /** Tokens */
            tokens?: number | null;
        };
        /** RunList */
        RunList: {
            /** Runs */
            runs: components["schemas"]["RunSummary"][];
        };
        /**
         * RunMetrics
         * @description UI §12.1 metrics of one run.
         */
        RunMetrics: {
            /**
             * Agents Active
             * @default 0
             */
            agents_active: number;
            /**
             * Agents Completed
             * @default 0
             */
            agents_completed: number;
            /**
             * Attempts Without Token Count
             * @default 0
             */
            attempts_without_token_count: number;
            /**
             * Calls Without Token Count
             * @default 0
             */
            calls_without_token_count: number;
            /**
             * Checks
             * @default 0
             */
            checks: number;
            /** Cost */
            cost?: number | null;
            /** Cpu Seconds */
            cpu_seconds?: number | null;
            estimated_solvability?: components["schemas"]["Estimate"] | null;
            /**
             * Failed Checks
             * @default 0
             */
            failed_checks: number;
            /**
             * Failures By Class
             * @default {}
             */
            failures_by_class: {
                [key: string]: number;
            };
            /** Gpu Seconds */
            gpu_seconds?: number | null;
            /**
             * Open Obligations
             * @default 0
             */
            open_obligations: number;
            /** Peak Memory Bytes */
            peak_memory_bytes?: number | null;
            /**
             * Proof Attempts
             * @default 0
             */
            proof_attempts: number;
            /**
             * Retries
             * @default 0
             */
            retries: number;
            /**
             * Search Branches
             * @default 0
             */
            search_branches: number;
            /** Time To First Valid Lemma Seconds */
            time_to_first_valid_lemma_seconds?: number | null;
            /** Time To Proof Seconds */
            time_to_proof_seconds?: number | null;
            /**
             * Tokens Used
             * @default 0
             */
            tokens_used: number;
            /**
             * Usage By Agent
             * @default {}
             */
            usage_by_agent: {
                [key: string]: components["schemas"]["Usage"];
            };
            /**
             * Verified Lemmas
             * @default 0
             */
            verified_lemmas: number;
            /**
             * Verified Progress
             * @default 0
             */
            verified_progress: number;
            /**
             * Verified Proofs
             * @default 0
             */
            verified_proofs: number;
        };
        /**
         * RunStatus
         * @description Lifecycle status of a run (UI §3.2). Unrelated to agent or verification status.
         * @enum {string}
         */
        RunStatus: "RUNNING" | "PAUSED" | "COMPLETED" | "FAILED" | "CANCELLED";
        /** RunSummary */
        RunSummary: {
            /** Last Sequence */
            last_sequence: number;
            /** Pause Reason */
            pause_reason?: string | null;
            /**
             * Run Id
             * Format: uuid
             */
            run_id: string;
            /** Started At */
            started_at?: string | null;
            status: components["schemas"]["RunStatus"];
            /** Title */
            title?: string | null;
        };
        /** RunView */
        RunView: {
            created?: components["schemas"]["RunCreated"] | null;
            /** Last Sequence */
            last_sequence: number;
            /** Pause Reason */
            pause_reason?: string | null;
            /** Started At */
            started_at?: string | null;
            /**
             * State Version
             * @default 0
             */
            state_version: number;
            status: components["schemas"]["RunStatus"];
        };
        /**
         * Sample
         * @description One attempt on one problem under ``budget``.
         */
        Sample: {
            budget: components["schemas"]["AttemptBudget"];
            cost: components["schemas"]["Cost"];
            failure_class?: components["schemas"]["FailureClass"] | null;
            outcome: components["schemas"]["SampleOutcome"];
            /**
             * Problem Id
             * Format: uuid
             */
            problem_id: string;
            /** Runtime Seconds */
            runtime_seconds: number;
        };
        /**
         * SampleOutcome
         * @enum {string}
         */
        SampleOutcome: "SOLVED" | "FAILED" | "CENSORED";
        /**
         * SavedProfile
         * @description Result of saving a configuration.
         */
        SavedProfile: {
            /**
             * Applies To
             * @default NEW_RUNS
             * @constant
             */
            applies_to: "NEW_RUNS";
            /** Created */
            created: boolean;
            version: components["schemas"]["ProfileVersion"];
        };
        /** SectionInfo */
        SectionInfo: {
            /** End */
            end: number;
            /** Heading */
            heading: string;
            /** Index */
            index: number;
            /** Level */
            level: number;
            /** Start */
            start: number;
        };
        /**
         * SignChangeStudy
         * @description Where does ``expression`` change its sign as ``variable`` runs from ``low`` to ``high``?
         */
        SignChangeStudy: {
            /** Expression */
            expression: string;
            /** High */
            high: number;
            /** Low */
            low: number;
            /**
             * @description discriminator enum property added by openapi-typescript
             * @enum {string}
             */
            study: "sign_changes";
            /** Variable */
            variable: string;
        };
        /**
         * SimulationRunCompleted
         * @description A simulation finished: its settings and findings (UI §11.2; F-21.04). Evidence only.
         *
         *     The settings suffice to repeat the run. ``findings`` is the summary without the samples, which
         *     follow as ``simulation.sample.received``. ``result_class`` is fixed: symbolic derivations and
         *     formal checks have their own events.
         */
        SimulationRunCompleted: {
            /** Derived From */
            derived_from?: string | null;
            /** Experiment */
            experiment: string;
            /** Findings */
            findings?: {
                [key: string]: components["schemas"]["JsonValue"];
            };
            /** Model Version */
            model_version?: string | null;
            /** Parameters */
            parameters: {
                [key: string]: components["schemas"]["JsonValue"];
            };
            /** Precision */
            precision: string;
            /** Result Artifact */
            result_artifact?: string | null;
            /**
             * Result Class
             * @default EXPERIMENTAL
             * @constant
             */
            result_class: "EXPERIMENTAL";
            /** Seed */
            seed: number;
            /**
             * Simulation Run Id
             * Format: uuid
             */
            simulation_run_id: string;
            /** Tolerance */
            tolerance?: number | null;
            /** Tool Version */
            tool_version: string;
            /**
             * Version
             * @default 1
             */
            version: number;
        };
        /** SourceDetail */
        SourceDetail: {
            /** Document */
            document: string;
            kind: components["schemas"]["DocumentKind"];
            /** Media Type */
            media_type: string;
            /** Origin */
            origin: string | null;
            /** Sections */
            sections: components["schemas"]["SectionInfo"][] | null;
            /**
             * Source Id
             * Format: uuid
             */
            source_id: string;
            /** Title */
            title: string;
        };
        /**
         * SourceKind
         * @description Where a claim comes from.
         * @enum {string}
         */
        SourceKind: "AGENT" | "VERIFIER" | "LIBRARY" | "PUBLICATION" | "HUMAN" | "SIMULATION" | "SYMBOLIC_ENGINE";
        /**
         * SourceRef
         * @description The origin of a claim: a kind plus an identifier within that kind.
         */
        SourceRef: {
            /**
             * Identifier
             * @description e.g. agent id, entity UUID, Mathlib name
             */
            identifier: string;
            kind: components["schemas"]["SourceKind"];
        };
        /**
         * Stage
         * @enum {string}
         */
        Stage: "EXACT" | "SEMANTIC" | "GRAPH" | "RERANK" | "VALIDATE";
        /**
         * StartIntakeRunRequest
         * @description Body of ``POST /intake-runs``: which imported text a problem intake reads (F-22.10).
         */
        StartIntakeRunRequest: {
            /**
             * Problem Id
             * Format: uuid
             * @description Problem imported as text or LaTeX.
             */
            problem_id: string;
            /**
             * Project
             * @description Research project the run belongs to (ADR-0014); names are compared exactly.
             */
            project?: string | null;
            /**
             * Seed
             * @default 0
             */
            seed: number;
            /**
             * Version
             * @description Empty means the standard, or the latest if none is set.
             */
            version?: number | null;
            /**
             * Workflow
             * @description Name of a stored workflow that takes a problem in.
             * @default problem_intake
             */
            workflow: string;
        };
        /**
         * StartRunRequest
         * @description Body of ``POST /runs``: exactly one of ``golden_task_id`` and ``problem_id``.
         */
        StartRunRequest: {
            /** @description Quota of every agent execution. */
            agent?: components["schemas"]["AgentQuota"] | null;
            /**
             * Golden Task Id
             * @description Task id of the golden list.
             */
            golden_task_id?: string | null;
            /**
             * Max Cost
             * @description Limit of reported costs (F-24.06); empty is unlimited.
             */
            max_cost?: number | null;
            /** Max Cpu Seconds */
            max_cpu_seconds?: number | null;
            /** Max Gpu Seconds */
            max_gpu_seconds?: number | null;
            /**
             * Max Tokens
             * @description Token limit of the run.
             */
            max_tokens?: number | null;
            /**
             * Model Calls
             * @default 4
             */
            model_calls: number;
            /**
             * Problem Id
             * @description Imported Lean problem whose statement a person confirmed.
             */
            problem_id?: string | null;
            /**
             * Project
             * @description Research project the run belongs to (ADR-0014); names are compared exactly.
             */
            project?: string | null;
            /**
             * Proposals Only
             * @description Only check proposals from outside; needs no model and ignores model_calls.
             * @default false
             */
            proposals_only: boolean;
            /**
             * Runtime Seconds
             * @default 300
             */
            runtime_seconds: number;
            /**
             * Studies
             * @description Parameter studies and symbolic calculations the run carries out next to its search (F-07.21). They are evidence about the run's own target and need the engine images.
             * @default []
             */
            studies: (components["schemas"]["RootCountStudy"] | components["schemas"]["SignChangeStudy"] | components["schemas"]["CalculationStudy"])[];
        };
        /**
         * StartWorkflowRunRequest
         * @description Body of ``POST /workflow-runs``: exactly one of ``golden_task_id``, ``problem_id``
         *     and ``source_run_id``.
         *
         *     The budget comes from the workflow version, the target from the confirmed statement.
         */
        StartWorkflowRunRequest: {
            /**
             * Golden Task Id
             * @description Task id of the golden list.
             */
            golden_task_id?: string | null;
            /**
             * Problem Id
             * @description Imported Lean problem whose statement a person confirmed.
             */
            problem_id?: string | null;
            /**
             * Project
             * @description Research project the run belongs to (ADR-0014); names are compared exactly.
             */
            project?: string | null;
            /**
             * Proof
             * @description Lean proof the workflow checks; empty for a workflow that searches one.
             */
            proof?: string | null;
            /**
             * Seed
             * @default 0
             */
            seed: number;
            /**
             * Source Run Id
             * @description Ended run that a post-processing workflow works on.
             */
            source_run_id?: string | null;
            /**
             * Version
             * @description Empty means the standard, or the latest if none is set.
             */
            version?: number | null;
            /**
             * Workflow
             * @description Name of a stored workflow.
             */
            workflow: string;
        };
        /**
         * StartedIntakeRun
         * @description A started problem intake. It has no statement: finding a candidate is its purpose.
         */
        StartedIntakeRun: {
            /**
             * Problem Id
             * Format: uuid
             */
            problem_id: string;
            /**
             * Run Id
             * Format: uuid
             */
            run_id: string;
            workflow: components["schemas"]["WorkflowRef"];
        };
        /** StartedRun */
        StartedRun: {
            /** Golden Task Id */
            golden_task_id: string;
            /**
             * Problem Id
             * Format: uuid
             */
            problem_id: string;
            /**
             * Run Id
             * Format: uuid
             */
            run_id: string;
            /**
             * Statement Id
             * Format: uuid
             */
            statement_id: string;
        };
        /** StartedWorkflowRun */
        StartedWorkflowRun: {
            /** Golden Task Id */
            golden_task_id: string;
            /**
             * Problem Id
             * Format: uuid
             */
            problem_id: string;
            /**
             * Run Id
             * Format: uuid
             */
            run_id: string;
            /**
             * Statement Id
             * Format: uuid
             */
            statement_id: string;
            workflow: components["schemas"]["WorkflowRef"];
        };
        /**
         * StatementFidelityReviewed
         * @description A person approved or rejected a formal statement against the original (F-03.12).
         *
         *     Mirrors ``mathlab.core.fidelity.FidelityReview``; ``approved`` must agree with the
         *     checklist, so an event cannot claim an approval the checklist does not support.
         */
        StatementFidelityReviewed: {
            /** Approved */
            approved: boolean;
            /** Checklist */
            checklist: {
                [key: string]: boolean;
            };
            /**
             * Fidelity Review Id
             * Format: uuid
             */
            fidelity_review_id: string;
            /**
             * Formal Statement Id
             * Format: uuid
             */
            formal_statement_id: string;
            /** Notes */
            notes?: string | null;
            /** Reviewer */
            reviewer: string;
            /** Statement Hash */
            statement_hash: string;
        };
        /** StepDependency */
        StepDependency: {
            /** Index */
            index: number;
            status: components["schemas"]["DependencyStatus"];
            /** Tactic */
            tactic: string;
            /** Text */
            text: string;
        };
        /** StepJustification */
        StepJustification: {
            /** Builds On */
            builds_on: components["schemas"]["StepDependency"][];
            /** Closed By */
            closed_by: components["schemas"]["StepDependency"][];
            /** Definitions */
            definitions: components["schemas"]["Concept"][];
            /** Goals */
            goals: string[];
            /** Hypotheses */
            hypotheses: components["schemas"]["HypothesisDependency"][];
            /** Index */
            index: number;
            /** Premises */
            premises: components["schemas"]["PremiseDependency"][];
            status: components["schemas"]["DependencyStatus"];
            /** Tactic */
            tactic: string;
            /** Text */
            text: string;
            /**
             * Verification Result Id
             * Format: uuid
             */
            verification_result_id: string;
        };
        /** StepView */
        StepView: {
            /**
             * Accepted
             * @default false
             */
            accepted: boolean;
            /**
             * Attempt Id
             * Format: uuid
             */
            attempt_id: string;
            /** Proof Node Id */
            proof_node_id: string | null;
            /** Tactic */
            tactic: string;
            /** @default OPEN */
            verification: components["schemas"]["VerificationStatus"];
            /** Verification Result Id */
            verification_result_id?: string | null;
            /**
             * Verified By
             * @default []
             */
            verified_by: string[];
        };
        /**
         * StrategyAlternative
         * @description A method the policy considered but did not choose, with the reason (F-06.06).
         */
        StrategyAlternative: {
            /** Method */
            method: string;
            /** Reason */
            reason: string;
        };
        /**
         * StrategySelected
         * @description A proof method was chosen.
         *
         *     F-06.06 adds the method version, the problem, the reason and the alternatives considered,
         *     plus the policy that decided. They are optional so earlier payloads stay valid; a policy
         *     always fills them, and a payload naming a policy must give a reason.
         */
        StrategySelected: {
            /**
             * Alternatives
             * @default []
             */
            alternatives: components["schemas"]["StrategyAlternative"][];
            /** Attempt Id */
            attempt_id?: string | null;
            /** Method */
            method: string;
            /** Method Version */
            method_version?: string | null;
            /** Policy */
            policy?: string | null;
            /** Policy Version */
            policy_version?: string | null;
            /** Problem Id */
            problem_id?: string | null;
            /** Reason */
            reason?: string | null;
        };
        /** SuccessMetrics */
        SuccessMetrics: {
            /** Checked Counterexamples */
            checked_counterexamples: number;
            /** Problems */
            problems: number;
            /** Problems Proved */
            problems_proved: number;
            /** Runs */
            runs: number;
            /** Runs With Proof */
            runs_with_proof: number;
            /** Verified Lemmas */
            verified_lemmas: number;
        };
        /** SuiteResult */
        SuiteResult: {
            evaluation_run: components["schemas"]["EvaluationRun"];
            report: components["schemas"]["BenchmarkReport"];
            /** Samples */
            samples: components["schemas"]["Sample"][];
        };
        /**
         * SymbolicAssumption
         * @description Type, domain or precondition of one variable, e.g. ``n`` in ``integer, n >= 1``.
         */
        SymbolicAssumption: {
            /** Condition */
            condition?: string | null;
            /** Domain */
            domain: string;
            /** Symbol */
            symbol: string;
        };
        /**
         * SymbolicCalculationCompleted
         * @description A symbolic computation finished. Evidence only, never a proof (ARCH §13.2).
         *
         *     F-05.02 adds intermediate steps, transformation source and version, assumptions, the
         *     statement and evidence it belongs to, and the fixed level ``SYMBOLICALLY_DERIVED``. All
         *     additions have defaults, so earlier payloads stay valid. F-05.10 adds the optional LaTeX
         *     forms of expression and result, produced by the engine, for display only.
         */
        SymbolicCalculationCompleted: {
            /**
             * Assumptions
             * @default []
             */
            assumptions: components["schemas"]["SymbolicAssumption"][];
            /**
             * Epistemic Level
             * @default SYMBOLICALLY_DERIVED
             * @constant
             */
            epistemic_level: "SYMBOLICALLY_DERIVED";
            /** Evidence Id */
            evidence_id?: string | null;
            /** Expression */
            expression: string;
            /** Expression Latex */
            expression_latex?: string | null;
            /** Formal Statement Id */
            formal_statement_id?: string | null;
            /** Operation */
            operation: string;
            /** Result */
            result: string;
            /** Result Latex */
            result_latex?: string | null;
            /** Source */
            source?: string | null;
            /** Source Version */
            source_version?: string | null;
            /**
             * Steps
             * @default []
             */
            steps: components["schemas"]["SymbolicStep"][];
        };
        /**
         * SymbolicStep
         * @description One intermediate result of a symbolic pipeline.
         *
         *     F-05.10 adds the optional LaTeX forms of input and output for display.
         */
        SymbolicStep: {
            /** Input */
            input: string;
            /** Input Latex */
            input_latex?: string | null;
            /** Operation */
            operation: string;
            /** Output */
            output: string;
            /** Output Latex */
            output_latex?: string | null;
        };
        /**
         * TargetSection
         * @description The confirmed formal target the run worked on.
         */
        TargetSection: {
            /**
             * Fidelity Reviews
             * @default []
             */
            fidelity_reviews: components["schemas"]["StatementFidelityReviewed"][];
            /** Latex */
            latex?: string | null;
            /** Lean Code */
            lean_code: string;
            /** Statement Hash */
            statement_hash: string;
            /**
             * Statement Id
             * Format: uuid
             */
            statement_id: string;
        };
        /**
         * TargetedRunCreated
         * @description ``run.created`` of a run with a confirmed target. API v1 promises the three fields.
         */
        TargetedRunCreated: {
            agent_quota?: components["schemas"]["AgentQuota"] | null;
            forked_from?: components["schemas"]["RunFork"] | null;
            /** Latex */
            latex?: string | null;
            /** Lean Code */
            lean_code: string;
            /** Max Cost */
            max_cost?: number | null;
            /** Max Cpu Seconds */
            max_cpu_seconds?: number | null;
            /** Max Gpu Seconds */
            max_gpu_seconds?: number | null;
            /** Max Model Calls */
            max_model_calls: number;
            /** Max Runtime Seconds */
            max_runtime_seconds: number;
            /** Max Tokens */
            max_tokens?: number | null;
            mode: components["schemas"]["OperatingMode"];
            /** Natural Statement */
            natural_statement?: string | null;
            /** Post Processes */
            post_processes?: string | null;
            /**
             * Problem Id
             * Format: uuid
             */
            problem_id: string;
            profile?: components["schemas"]["ProfileRef"] | null;
            /** Project */
            project?: string | null;
            /** Started By */
            started_by?: string | null;
            /** Statement Hash */
            statement_hash: string;
            /**
             * Statement Id
             * Format: uuid
             */
            statement_id: string;
            /** Title */
            title: string;
        };
        /** TraceView */
        TraceView: {
            /** Events */
            events: components["schemas"]["EventEnvelope"][];
            /**
             * Run Id
             * Format: uuid
             */
            run_id: string;
            /** Spans */
            spans: components["schemas"]["ArchivedSpan"][];
            /**
             * Trace Id
             * Format: uuid
             */
            trace_id: string;
        };
        /**
         * TrustLevel
         * @description The three trust levels of a knowledge entry (ARCH §11.2; F-10.04).
         * @enum {string}
         */
        TrustLevel: "VERIFIED" | "PLAUSIBLE" | "SIMILAR";
        /**
         * Usage
         * @description Summed resources and cost of the calls of one agent or one run (F-23.05).
         */
        Usage: {
            /**
             * Calls
             * @default 0
             */
            calls: number;
            /**
             * Calls Without Token Count
             * @default 0
             */
            calls_without_token_count: number;
            /** Cost */
            cost?: number | null;
            /** Cpu Seconds */
            cpu_seconds?: number | null;
            /** Gpu Seconds */
            gpu_seconds?: number | null;
            /**
             * Model Calls
             * @default 0
             */
            model_calls: number;
            /** Peak Memory Bytes */
            peak_memory_bytes?: number | null;
            /**
             * Tokens
             * @default 0
             */
            tokens: number;
        };
        /** UsedHypothesis */
        UsedHypothesis: {
            /** Introduced By */
            introduced_by: number | null;
            /** Name */
            name: string;
            /** Type */
            type: string;
        };
        /**
         * ValidityScope
         * @description The domain a statement holds on beyond its variable types (``CanonicalContent``).
         *
         *     Both sets are kept sorted and without duplicates; empty means unrestricted.
         */
        ValidityScope: {
            /**
             * Exceptions
             * @default []
             */
            exceptions: string[];
            /**
             * Scope
             * @default []
             */
            scope: string[];
        };
        /**
         * VariableDomain
         * @description One universally quantified variable and the domain it ranges over.
         */
        VariableDomain: {
            /**
             * Domain
             * @enum {string}
             */
            domain: "real" | "rational" | "integer";
            /** Symbol */
            symbol: string;
        };
        /**
         * VerificationSection
         * @description The archived check of one proof.
         */
        VerificationSection: {
            /** Archive */
            archive: string | null;
            /** Archive Confirms */
            archive_confirms: boolean | null;
            axioms?: components["schemas"]["AxiomReport"] | null;
            /** Checker */
            checker?: string | null;
            /** Checker Version */
            checker_version?: string | null;
            /** Environment Fingerprint */
            environment_fingerprint?: string | null;
            independent_check?: components["schemas"]["IndependentCheckReport"] | null;
            recheck?: components["schemas"]["RecheckReport"] | null;
            status: components["schemas"]["VerificationStatus"];
            /** Toolchain */
            toolchain?: string | null;
        };
        /**
         * VerificationStatus
         * @description Outcome of a trusted proof checker for one artifact (UI §1.3).
         * @enum {string}
         */
        VerificationStatus: "VERIFIED" | "OPEN" | "REJECTED";
        /**
         * VersionContext
         * @description Versions under which a claim was produced or checked (ARCH §9.2).
         */
        VersionContext: {
            /** Git Commit */
            git_commit?: string | null;
            /** Library Versions */
            library_versions?: {
                [key: string]: string;
            };
            /** Toolchain */
            toolchain: string;
        };
        /**
         * WorkflowComparison
         * @description Candidate and standard of a workflow on the same golden cases.
         */
        WorkflowComparison: {
            baseline: components["schemas"]["WorkflowRef"] | null;
            /** Baseline Results */
            baseline_results: components["schemas"]["CaseResult"][];
            candidate: components["schemas"]["WorkflowRef"];
            /** Candidate Results */
            candidate_results: components["schemas"]["CaseResult"][];
            /**
             * Created At
             * Format: date-time
             */
            created_at: string;
            /** Environment Fingerprint */
            environment_fingerprint: string;
            /**
             * Id
             * Format: uuid
             */
            id: string;
            /** Model */
            model: string;
            /** Suite Hash */
            suite_hash: string;
        };
        /**
         * WorkflowPromotion
         * @description A golden comparison and what it led to (F-22.05).
         */
        WorkflowPromotion: {
            comparison: components["schemas"]["WorkflowComparison"];
            /** Promoted */
            promoted: boolean;
            /** Refusal */
            refusal: string | null;
        };
        /**
         * WorkflowRef
         * @description One workflow version, e.g. the one a run executes.
         */
        WorkflowRef: {
            /** Content Hash */
            content_hash: string;
            /** Name */
            name: string;
            /** Version */
            version: number;
        };
        /**
         * WorkflowStep
         * @description The six steps of workflow B, proof of a formalised statement (ARCH §7.2; F-07.03).
         * @enum {string}
         */
        WorkflowStep: "FETCH_METHODS" | "FIND_LEMMAS" | "RUN_STRATEGIES" | "RECORD_PROGRESS" | "REPAIR" | "CHECK_REUSE";
    };
    responses: never;
    parameters: never;
    requestBodies: never;
    headers: never;
    pathItems: never;
}
export type $defs = Record<string, never>;
export interface operations {
    get_artifact_api_v1_artifacts__ref__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                ref: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/octet-stream": unknown;
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Server error */
            "5XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    start_golden_suite_api_v1_golden_suite_runs_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["GoldenSuiteRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SuiteResult"];
                };
            };
            /** @description Request body larger than 1048576 bytes */
            413: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Server error */
            "5XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    health_api_v1_health_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Health"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Server error */
            "5XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    start_intake_run_api_v1_intake_runs_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["StartIntakeRunRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            202: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["StartedIntakeRun"];
                };
            };
            /** @description Request body larger than 1048576 bytes */
            413: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Server error */
            "5XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    get_knowledge_graph_api_v1_knowledge_graph_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["KnowledgeGraph"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Server error */
            "5XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    get_possible_premises_api_v1_knowledge_graph__object_id__premises_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                object_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["PossiblePremises"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Server error */
            "5XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    get_object_reuse_api_v1_knowledge_graph__object_id__reuse_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                object_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ObjectReuse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Server error */
            "5XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    search_api_v1_knowledge_search_get: {
        parameters: {
            query: {
                /** @description Lean statement to prove. */
                goal: string;
                /** @description Available hypotheses, as Lean statements. */
                hypothesis?: string[] | null;
                /** @description Premise names to prefer, with or without namespace. */
                name?: string[] | null;
                /** @description Hits per list. */
                limit?: number;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["KnowledgeSearchResult"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Server error */
            "5XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    get_comparison_api_v1_laboratory_comparison_get: {
        parameters: {
            query: {
                a: string;
                b: string;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["LaboratoryComparison"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Server error */
            "5XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    list_configurations_api_v1_laboratory_configurations_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ConfigurationList"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Server error */
            "5XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    get_method_experience_api_v1_methods_experience_get: {
        parameters: {
            query?: {
                problem_class?: string | null;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["MethodExperienceList"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Server error */
            "5XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    get_overview_api_v1_overview_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["Overview"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Server error */
            "5XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    import_problem_endpoint_api_v1_problems_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ImportProblemRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ImportedProblem"];
                };
            };
            /** @description Request body larger than 4194304 bytes */
            413: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Server error */
            "5XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    review_problem_endpoint_api_v1_problems__problem_id__fidelity_reviews_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                problem_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["FidelityReviewRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ReviewedStatement"];
                };
            };
            /** @description Request body larger than 1048576 bytes */
            413: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Server error */
            "5XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    list_profiles_api_v1_profiles_get: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProfileSummary"][];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Server error */
            "5XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    save_profile_endpoint_api_v1_profiles__name__put: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                name: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["AgentProfile"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SavedProfile"];
                };
            };
            /** @description Request body larger than 1048576 bytes */
            413: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Server error */
            "5XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    list_profile_versions_api_v1_profiles__name__versions_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                name: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProfileVersion"][];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Server error */
            "5XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    list_runs_api_v1_runs_get: {
        parameters: {
            query?: {
                status?: components["schemas"]["RunStatus"] | null;
            };
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["RunList"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Server error */
            "5XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    start_run_api_v1_runs_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["StartRunRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            202: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["StartedRun"];
                };
            };
            /** @description Request body larger than 1048576 bytes */
            413: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Server error */
            "5XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    get_run_api_v1_runs__run_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                run_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["RunDetail"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Server error */
            "5XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    get_agent_graph_api_v1_runs__run_id__agent_graph_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                run_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["AgentGraph"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Server error */
            "5XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    get_attempt_spans_api_v1_runs__run_id__attempts__attempt_id__spans_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                run_id: string;
                attempt_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ArchivedSpan"][];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Server error */
            "5XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    post_command_api_v1_runs__run_id__commands_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                run_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["CommandRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["CommandAck"];
                };
            };
            /** @description Request body larger than 1048576 bytes */
            413: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Server error */
            "5XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    get_counterexample_export_api_v1_runs__run_id__counterexamples__counterexample_id__export_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                run_id: string;
                counterexample_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["CounterexampleExport"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Server error */
            "5XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    list_events_api_v1_runs__run_id__events_get: {
        parameters: {
            query?: {
                after?: number;
                limit?: number;
            };
            header?: never;
            path: {
                run_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["EventEnvelope"][];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Server error */
            "5XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    fork_run_api_v1_runs__run_id__fork_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                run_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ForkRunRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            202: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["StartedRun"];
                };
            };
            /** @description Request body larger than 1048576 bytes */
            413: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Server error */
            "5XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    get_proof_graph_api_v1_runs__run_id__proof_graph_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                run_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProofGraph"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Server error */
            "5XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    get_proof_node_api_v1_runs__run_id__proof_nodes__node_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                run_id: string;
                node_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProofNodeDetail"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Server error */
            "5XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    propose_api_v1_runs__run_id__proposals_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                run_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ProposalRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProposalResult"];
                };
            };
            /** @description Request body larger than 4194304 bytes */
            413: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Server error */
            "5XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    get_reports_api_v1_runs__run_id__reports_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                run_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ReportList"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Server error */
            "5XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    get_report_api_v1_runs__run_id__reports__version__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                run_id: string;
                version: number;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ProofReport"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Server error */
            "5XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    get_report_export_api_v1_runs__run_id__reports__version__export_get: {
        parameters: {
            query: {
                format: components["schemas"]["ExportFormat"];
            };
            header?: never;
            path: {
                run_id: string;
                version: number;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description The report version as a file */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/pdf": unknown;
                    "application/x-tex": unknown;
                    "text/markdown": unknown;
                    "text/x-lean": unknown;
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Server error */
            "5XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    get_report_preview_api_v1_runs__run_id__reports__version__preview_get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                run_id: string;
                version: number;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ReportPreview"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Server error */
            "5XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    get_step_justification_api_v1_runs__run_id__reports__version__proofs__verification_result_id__steps__index__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                run_id: string;
                version: number;
                verification_result_id: string;
                index: number;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["StepJustification"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Server error */
            "5XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    get_snapshot_api_v1_runs__run_id__snapshot_get: {
        parameters: {
            query?: {
                /** @description Last event to include. */
                at?: number | null;
            };
            header?: never;
            path: {
                run_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ReplayedState"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Server error */
            "5XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    stream_api_v1_runs__run_id__stream_get: {
        parameters: {
            query?: {
                after?: number;
            };
            header?: {
                "last-event-id"?: string | null;
            };
            path: {
                run_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "text/event-stream": unknown;
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Server error */
            "5XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    get_trace_api_v1_runs__run_id__traces__trace_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                run_id: string;
                trace_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["TraceView"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Server error */
            "5XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    import_source_endpoint_api_v1_sources_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ImportSourceRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ImportedDocument"];
                };
            };
            /** @description Request body larger than 101711872 bytes */
            413: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Server error */
            "5XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    read_source_api_v1_sources__source_id__get: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                source_id: string;
            };
            cookie?: never;
        };
        requestBody?: never;
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["SourceDetail"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Server error */
            "5XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    import_section_endpoint_api_v1_sources__source_id__problems_post: {
        parameters: {
            query?: never;
            header?: never;
            path: {
                source_id: string;
            };
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["ImportSectionRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            201: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ImportedSection"];
                };
            };
            /** @description Request body larger than 1048576 bytes */
            413: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Server error */
            "5XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    start_workflow_run_api_v1_workflow_runs_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["StartWorkflowRunRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            202: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["StartedWorkflowRun"];
                };
            };
            /** @description Request body larger than 4194304 bytes */
            413: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Server error */
            "5XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
    promote_workflow_api_v1_workflow_standards_post: {
        parameters: {
            query?: never;
            header?: never;
            path?: never;
            cookie?: never;
        };
        requestBody: {
            content: {
                "application/json": components["schemas"]["PromoteWorkflowRequest"];
            };
        };
        responses: {
            /** @description Successful Response */
            200: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["WorkflowPromotion"];
                };
            };
            /** @description Request body larger than 1048576 bytes */
            413: {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Client error */
            "4XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
            /** @description Server error */
            "5XX": {
                headers: {
                    [name: string]: unknown;
                };
                content: {
                    "application/json": components["schemas"]["ErrorResponse"];
                };
            };
        };
    };
}
