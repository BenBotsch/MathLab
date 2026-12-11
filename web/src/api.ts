// Client of the versioned MathLab API (F-14.01). Types mirror docs/reference/openapi-v1.json;
// api.test.ts checks them against that document, so a schema change cannot pass unnoticed.

import type { NodeStatus } from "./theme/tokens";

export const API_PREFIX = "/api/v1";

export type RunStatus =
  | "RUNNING"
  | "PAUSED"
  | "COMPLETED"
  | "FAILED"
  | "CANCELLED";

export interface RunSummary {
  run_id: string;
  status: RunStatus;
  last_sequence: number;
  pause_reason?: string | null;
}

export interface RunList {
  runs: RunSummary[];
}

/** Error body of the API (`ApiError`); `error` is the error type, e.g. `UNAVAILABLE`. */
export class ApiRequestError extends Error {
  constructor(
    readonly status: number,
    readonly error: string,
    message: string,
  ) {
    super(message);
  }
}

export type OperatingMode =
  | "BLIND_REDISCOVERY"
  | "ASSISTED_REDISCOVERY"
  | "ALTERNATIVE_PROOF"
  | "CONJECTURE_RESEARCH"
  | "MATHEMATICAL_EXPLORATION";

/** Payload of `run.created` (F-14.18): problem, mode, limits and formal target of a run. */
export interface RunCreated {
  problem_id: string;
  title: string;
  mode: OperatingMode;
  max_model_calls: number;
  max_tokens?: number | null;
  max_runtime_seconds: number;
  natural_statement?: string | null;
  statement_id: string;
  statement_hash: string;
  lean_code: string;
  /** Source of a fork or re-run (F-19.08); missing or `null` for a new run. */
  forked_from?: RunFork | null;
}

/** Provenance of a forked run: source run and last source event; `null` for a re-run. */
export interface RunFork {
  run_id: string;
  sequence: number | null;
}

/** Answer of `POST /runs` and `POST /runs/{id}/fork`. */
export interface StartedRun {
  run_id: string;
  problem_id: string;
  statement_id: string;
  golden_task_id: string;
}

/** Current limits after budget changes (`RunLimits`, F-20.12). */
export interface RunLimits {
  model_calls: number;
  tokens?: number | null;
  runtime_seconds: number;
}

export interface RemainingBudget {
  model_calls: number;
  tokens?: number | null;
  runtime_seconds: number;
}

/** Event counts and budget usage of a run (`MetricsView`). */
export interface MetricsView {
  model_calls_used: number;
  tokens_used?: number | null;
  runtime_seconds_used: number;
}

/** UI §12.1 run metrics of F-09.05 (`RunMetrics`); only the fields the client shows. */
export interface RunMetrics {
  agents_active: number;
  agents_completed: number;
  proof_attempts: number;
  search_branches: number;
  verified_lemmas: number;
  verified_proofs: number;
  open_obligations: number;
  tokens_used: number;
  attempts_without_token_count: number;
  /** The fields below are read by the metrics dashboard (F-21.07); `null` means not measured. */
  cost?: number | null;
  peak_memory_bytes?: number | null;
  cpu_seconds?: number | null;
  gpu_seconds?: number | null;
  time_to_first_valid_lemma_seconds?: number | null;
  time_to_proof_seconds?: number | null;
  checks?: number;
  failed_checks?: number;
  failures_by_class?: Record<string, number>;
  retries?: number;
  estimated_solvability?: {
    kind: "ESTIMATE";
    value: number;
    source_attempt_id: string;
  } | null;
}

/** `GET /runs/{run_id}`; `created` and `remaining` are null for runs older than F-14.18. */
export interface RunDetail extends RunSummary {
  metrics: MetricsView;
  run_metrics: RunMetrics;
  created?: RunCreated | null;
  limits?: RunLimits | null;
  remaining?: RemainingBudget | null;
  state_version: number;
}

/** Outcome of the trusted proof checker (`VerificationStatus`); only the server sets it. */
export type VerificationStatus = "VERIFIED" | "OPEN" | "REJECTED";

/** One stored domain event (`EventEnvelope`, ARCH §6.3, UI §16.2). */
export interface EventEnvelope {
  event_id: string;
  sequence: number;
  timestamp: string;
  type: string;
  schema_version: number;
  run_id: string;
  trace_id: string;
  payload: Record<string, unknown>;
  problem_id?: string | null;
  agent_id?: string | null;
  proof_node_id?: string | null;
  parent_event_id?: string | null;
  verification_artifact_id?: string | null;
  privacy_classification?: string | null;
}

/** Status of a proof node (`ProofNodeStatus`, UI §4.3); only the server derives it. */
export type ProofNodeStatus = NodeStatus;

/** One goal of the server projection (`NodeView`). */
export interface ProofNodeView {
  goal: string;
  parent_node_id: string | null;
  status?: ProofNodeStatus;
}

/** One proof step of the server projection (`StepView`). */
export interface ProofStepView {
  attempt_id: string;
  tactic: string;
  proof_node_id: string | null;
  accepted?: boolean;
  verification?: VerificationStatus;
  verification_result_id?: string | null;
}

/** `GET /runs/{run_id}/proof-graph` (`ProofGraph`): node status and steps at `sequence`. */
export interface ProofGraphResponse {
  run_id: string;
  sequence: number;
  graph: {
    nodes?: Record<string, ProofNodeView>;
    steps?: Record<string, ProofStepView>;
  };
}

export function getProofGraph(
  runId: string,
  fetchFn: typeof fetch = fetch,
): Promise<ProofGraphResponse> {
  return call(fetchFn, "GET", `/runs/${encodeURIComponent(runId)}/proof-graph`);
}

/** Page size of `GET /runs/{run_id}/events`; the server caps `limit` at this value. */
export const EVENTS_PAGE = 1000;

export type CommandType =
  | "run.pause"
  | "run.resume"
  | "run.stop"
  | "run.budget"
  | "agent.stop"
  | "agent.follow_up"
  | "branch.prioritize"
  | "branch.investigate"
  | "hint.add"
  | "lemma.recheck"
  | "experiment.change_parameters"
  | "escalation.resolve";

/** Target of a command that does not apply to the whole run (F-18.06). */
export interface CommandTarget {
  agent_id?: string;
  /** Search branch, a goal node's id (F-20.03, F-20.04). */
  branch_id?: string;
  proof_node_id?: string;
}

/** Acknowledgement of `POST /runs/{run_id}/commands` (F-14.04). */
export interface CommandAck {
  command_id: string;
  run_id: string;
  status: string;
  run_status: RunStatus;
  state_version: number;
  audit_event_id: string;
  duplicate: boolean;
}

async function call<T>(
  fetchFn: typeof fetch,
  method: "GET" | "POST" | "PUT",
  path: string,
  body?: unknown,
): Promise<T> {
  const init: RequestInit =
    body === undefined
      ? { method, headers: { Accept: "application/json" } }
      : {
          method,
          headers: {
            Accept: "application/json",
            "Content-Type": "application/json",
          },
          body: JSON.stringify(body),
        };
  const response = await fetchFn(`${API_PREFIX}${path}`, init);
  if (!response.ok) {
    let error = "HTTP_ERROR";
    let message = `${method} ${path} failed with ${response.status}`;
    try {
      const data = (await response.json()) as {
        error?: string;
        message?: string;
      };
      error = data.error ?? error;
      message = data.message ?? message;
    } catch {
      // The body is not JSON, e.g. a proxy error page; keep the generic message.
    }
    throw new ApiRequestError(response.status, error, message);
  }
  return (await response.json()) as T;
}

/**
 * Bytes of a stored artifact as text (`GET /artifacts/{ref}`, F-14.06). The server serves every
 * artifact as `application/octet-stream`; Lean sources and JSON reports are UTF-8.
 */
export async function getArtifactText(
  ref: string,
  fetchFn: typeof fetch = fetch,
): Promise<string> {
  const path = `/artifacts/${encodeURIComponent(ref)}`;
  const response = await fetchFn(`${API_PREFIX}${path}`, {
    method: "GET",
    headers: { Accept: "application/octet-stream" },
  });
  if (!response.ok)
    throw new ApiRequestError(
      response.status,
      "HTTP_ERROR",
      `GET ${path} failed with ${response.status}`,
    );
  return response.text();
}

export function listRuns(fetchFn: typeof fetch = fetch): Promise<RunList> {
  return call(fetchFn, "GET", "/runs");
}

/**
 * Start a new run from the state of `runId` after `sequence`, or re-run it with the same
 * configuration when `sequence` is `null` (F-19.08). The source run stays unchanged.
 */
export function forkRun(
  runId: string,
  sequence: number | null,
  fetchFn: typeof fetch = fetch,
): Promise<StartedRun> {
  return call(
    fetchFn,
    "POST",
    `/runs/${encodeURIComponent(runId)}/fork`,
    sequence === null ? {} : { sequence },
  );
}

export function getRun(
  runId: string,
  fetchFn: typeof fetch = fetch,
): Promise<RunDetail> {
  return call(fetchFn, "GET", `/runs/${encodeURIComponent(runId)}`);
}

/** One page of stored events with `sequence > after` (F-14.03). */
export function listEvents(
  runId: string,
  after = 0,
  fetchFn: typeof fetch = fetch,
  limit = EVENTS_PAGE,
): Promise<EventEnvelope[]> {
  return call(
    fetchFn,
    "GET",
    `/runs/${encodeURIComponent(runId)}/events?after=${after}&limit=${limit}`,
  );
}

/**
 * Send one run command. `expectedVersion` is the `state_version` the client last saw; the server
 * answers `CONFLICT` if another command came first (F-14.05). `requested_by` stays "user" until
 * the client knows its user (F-24.03).
 */
export function sendCommand(
  runId: string,
  type: CommandType,
  expectedVersion: number,
  parameters: Record<string, unknown> = {},
  fetchFn: typeof fetch = fetch,
  commandId: string = crypto.randomUUID(),
  target: CommandTarget = {},
): Promise<CommandAck> {
  return call(fetchFn, "POST", `/runs/${encodeURIComponent(runId)}/commands`, {
    command_id: commandId,
    type,
    run_id: runId,
    requested_by: "user",
    expected_state_version: expectedVersion,
    parameters,
    ...target,
  });
}

/**
 * Follow `GET /runs/{run_id}/stream` (F-14.03) and call `onEvent` with the sequence of each
 * event and, if the message carries one, its envelope. The stream uses named SSE events,
 * which `EventSource.onmessage` does not deliver, so it
 * is read with `fetch`. When the stream ends or fails, it reconnects after `retryMs` from the
 * last sequence seen; `from` is the first `after`. `signal` stops it.
 */
export async function watchRun(
  runId: string,
  onEvent: (sequence: number, event?: EventEnvelope) => void,
  signal: AbortSignal,
  fetchFn: typeof fetch = fetch,
  retryMs = 1000,
  from = 0,
): Promise<void> {
  let after = from;
  while (!signal.aborted) {
    try {
      const response = await fetchFn(
        `${API_PREFIX}/runs/${encodeURIComponent(runId)}/stream?after=${after}`,
        { headers: { Accept: "text/event-stream" }, signal },
      );
      if (!response.ok || !response.body) throw new Error("stream unavailable");
      const reader = response.body
        .pipeThrough(new TextDecoderStream())
        .getReader();
      let buffer = "";
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += value;
        const blocks = buffer.split("\n\n");
        buffer = blocks.pop() ?? "";
        for (const block of blocks) {
          const id = /^id: (\d+)$/m.exec(block)?.[1];
          if (id !== undefined) {
            after = Number(id);
            onEvent(after, parseData(block));
          }
        }
      }
    } catch {
      // Network error or abort; the loop condition decides whether to retry.
    }
    if (signal.aborted) return;
    await new Promise((resolve) => setTimeout(resolve, retryMs));
  }
}

/** The `data:` lines of one SSE message as an envelope; `undefined` if absent or not JSON. */
function parseData(block: string): EventEnvelope | undefined {
  const lines = block
    .split("\n")
    .filter((line) => line.startsWith("data:"))
    .map((line) => line.slice(5).trimStart());
  if (lines.length === 0) return undefined;
  try {
    const value = JSON.parse(lines.join("\n")) as unknown;
    return typeof value === "object" && value !== null && "sequence" in value
      ? (value as EventEnvelope)
      : undefined;
  } catch {
    return undefined;
  }
}

/** Operational edge kind of the agent execution graph (`AgentEdgeKind`, F-18.03). */
export type AgentEdgeKind =
  | "ASSIGNMENT"
  | "RESULT"
  | "DATA_FLOW"
  | "DEPENDENCY";

/** One agent execution of `GET /runs/{run_id}/agent-graph` (`AgentExecutionNode`). */
export interface AgentExecutionNode {
  execution_id: string;
  agent_id: string;
  task_id?: string | null;
  parent_task_id?: string | null;
  workflow_step?: string | null;
}

/** `GET /runs/{run_id}/agent-graph` (`AgentGraph`); only the fields the graph view shows. */
export interface AgentGraphResponse {
  run_id: string;
  sequence: number;
  executions?: AgentExecutionNode[];
  edges?: { kind: AgentEdgeKind; source: string; target: string }[];
}

export function getAgentGraph(
  runId: string,
  fetchFn: typeof fetch = fetch,
): Promise<AgentGraphResponse> {
  return call(fetchFn, "GET", `/runs/${encodeURIComponent(runId)}/agent-graph`);
}

/** One archived OpenTelemetry span (`ArchivedSpan`, F-23.04). */
export interface ArchivedSpan {
  name: string;
  otel_trace_id: string;
  span_id: string;
  parent_span_id: string | null;
  start: string;
  end: string;
  /** `UNSET`, `OK` or `ERROR`. */
  status: string;
  attributes: Record<string, string | number | boolean>;
}

/** Events and spans of one trace id in a run (`GET /runs/{run_id}/traces/{trace_id}`). */
export interface TraceView {
  run_id: string;
  trace_id: string;
  events: EventEnvelope[];
  spans: ArchivedSpan[];
}

export function getTrace(
  runId: string,
  traceId: string,
  fetchFn: typeof fetch = fetch,
): Promise<TraceView> {
  return call(
    fetchFn,
    "GET",
    `/runs/${encodeURIComponent(runId)}/traces/${encodeURIComponent(traceId)}`,
  );
}

/** Object class of the knowledge graph (`ObjectClass`, ARCH §11.1, F-10.01). */
export type KnowledgeObjectClass = string;

/** One stored knowledge object of `GET /knowledge-graph` (`KnowledgeObject`). */
export interface KnowledgeObject {
  object_id: string;
  object_class: KnowledgeObjectClass;
  name: string;
  content: Record<string, unknown>;
  /** Run the object comes from; with `object_id` it leads back to the proof node. */
  source_id: string;
  proof_artifact_id: string | null;
  verification_status: VerificationStatus;
  created_at: string;
  /** Server-derived trust level (F-10.04): `VERIFIED` for verified objects, else `PLAUSIBLE`. */
  trust_level: TrustLevel;
  /** True for every object below `VERIFIED`; set by the server, never by the client. */
  quarantined: boolean;
}

/** The three trust levels of a knowledge entry (`TrustLevel`, ARCH §11.2, F-10.04). */
export type TrustLevel = "VERIFIED" | "PLAUSIBLE" | "SIMILAR";

/** One typed relation (`KnowledgeEdge`, ARCH §11.2, F-10.02); only the fields the view shows. */
export interface KnowledgeEdge {
  edge_id: string;
  relation: string;
  from_object_id: string;
  to_object_id: string;
  source_id: string;
  proof_artifact_id: string | null;
  verification_status: VerificationStatus;
  provenance: { epistemic_level: string };
  confidence?: number | null;
  created_at: string;
  /** `SIMILAR` for `SIMILAR_TO`, else `VERIFIED` or `PLAUSIBLE` by status; set by the server. */
  trust_level: TrustLevel;
  /** True for every edge below `VERIFIED`, including every `SIMILAR_TO` edge. */
  quarantined: boolean;
}

/** `GET /knowledge-graph` (`KnowledgeGraph`, F-21.01). */
export interface KnowledgeGraphResponse {
  objects: KnowledgeObject[];
  edges: KnowledgeEdge[];
}

export function getKnowledgeGraph(
  fetchFn: typeof fetch = fetch,
): Promise<KnowledgeGraphResponse> {
  return call(fetchFn, "GET", "/knowledge-graph");
}

/** Status of a problem in the Research Overview (`ProblemStatus`, F-15.11). */
export type ProblemStatus = "PROVED" | "IN_PROGRESS" | "OPEN" | "NOT_STARTED";

/** Latest checker-confirmed result of a problem (`Insight`). */
export interface Insight {
  kind: "PROOF" | "LEMMA" | "COUNTEREXAMPLE";
  label: string;
  run_id: string;
  at: string;
}

/** Summed usage of all runs of a problem; `null` means not measured, not free (ADR-0003). */
export interface OverviewCost {
  model_calls: number;
  tokens: number | null;
  cost: number | null;
}

export interface BenchmarkRef {
  list: string;
  task_id: string;
}

/** Recommended action; always a deterministic rule, never a model output. */
export interface Recommendation {
  kind: "RULE";
  code: string;
  reason: string;
}

/** One row of UI §13.1 (`ProblemRow`). */
export interface ProblemRow {
  problem_id: string;
  title: string;
  status: ProblemStatus;
  last_activity: string | null;
  runs: number;
  active_runs: number;
  agents_active: number;
  last_insight: Insight | null;
  cost: OverviewCost;
  benchmark: BenchmarkRef | null;
  recommendation: Recommendation;
}

export interface ActiveRun {
  run_id: string;
  problem_id: string;
  title: string;
  status: RunStatus;
  agents_active: number;
  last_activity: string;
}

export interface OverviewWarning {
  code: "RUN_FAILED" | "RUN_PAUSED" | "BUDGET_EXHAUSTED";
  run_id: string;
  problem_id: string;
  message: string;
}

export interface SuccessMetrics {
  problems: number;
  problems_proved: number;
  runs: number;
  runs_with_proof: number;
  verified_lemmas: number;
  checked_counterexamples: number;
}

/** `GET /overview` (`Overview`, UI §2.1 and §13.1, F-15.11). */
export interface OverviewResponse {
  problems: ProblemRow[];
  active_runs: ActiveRun[];
  warnings: OverviewWarning[];
  success: SuccessMetrics;
}

export function getOverview(
  fetchFn: typeof fetch = fetch,
): Promise<OverviewResponse> {
  return call(fetchFn, "GET", "/overview");
}

/** Body of `POST /problems` (`ImportProblemRequest`, F-03.01). */
export interface ImportProblemRequest {
  format: "TEXT" | "LATEX" | "LEAN";
  content: string;
  title: string;
  informal_statement?: string | null;
  source?: string | null;
}

/** `ImportedProblem`: the problem gets no confirmed target until its fidelity is checked. */
export interface ImportedProblem {
  problem_id: string;
  stream_id: string;
  event_id: string;
  original: string;
}

export function importProblem(
  body: ImportProblemRequest,
  fetchFn: typeof fetch = fetch,
): Promise<ImportedProblem> {
  return call(fetchFn, "POST", "/problems", body);
}

/** Content of one profile version (F-07.15); secrets are never part of it (F-15.12). */
export interface AgentProfile {
  provider: string;
  model: string;
  model_version: string;
  parameters?: Record<string, unknown>;
  prompt_version?: string | null;
  methods?: string[];
  budget?: Record<string, unknown> | null;
  permissions?: string[];
}

export interface ProfileVersion {
  ref: { name: string; version: number; content_hash: string };
  profile: AgentProfile;
  created_at: string;
}

export interface ProfileSummary {
  name: string;
  latest: ProfileVersion;
  applies_to: "NEW_RUNS";
}

export interface SavedProfile {
  version: ProfileVersion;
  created: boolean;
  applies_to: "NEW_RUNS";
}

export function listProfiles(
  fetchFn: typeof fetch = fetch,
): Promise<ProfileSummary[]> {
  return call(fetchFn, "GET", "/profiles");
}

export function listProfileVersions(
  name: string,
  fetchFn: typeof fetch = fetch,
): Promise<ProfileVersion[]> {
  return call(fetchFn, "GET", `/profiles/${encodeURIComponent(name)}/versions`);
}

/** Saves a new version; running runs keep the version they started with (F-15.12). */
export function saveProfile(
  name: string,
  profile: AgentProfile,
  fetchFn: typeof fetch = fetch,
): Promise<SavedProfile> {
  return call(fetchFn, "PUT", `/profiles/${encodeURIComponent(name)}`, profile);
}
