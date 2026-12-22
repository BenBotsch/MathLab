// Client of the versioned MathLab API (F-14.01). The types of requests and responses are generated
// from docs/reference/openapi-v1.json (`pnpm api:generate`, F-26.12), so a schema change shows up
// in the type check; only the aliases below carry the names the client uses.

import type { components } from "./generated/api-schema";

type Schemas = components["schemas"];

export type RunStatus = Schemas["RunStatus"];
export type RunSummary = Schemas["RunSummary"];
export type RunList = Schemas["RunList"];
export type OperatingMode = Schemas["OperatingMode"];
export type RunCreated = Schemas["RunCreated"];
export type RunFork = Schemas["RunFork"];
export type StartedRun = Schemas["StartedRun"];
export type StartRunRequest = Schemas["StartRunRequest"];
export type FidelityItem = Schemas["FidelityItem"];
export type FidelityReviewRequest = Schemas["FidelityReviewRequest"];
export type ReviewedStatement = Schemas["ReviewedStatement"];
export type RunLimits = Schemas["RunLimits"];
export type RemainingBudget = Schemas["RemainingBudget"];
export type MetricsView = Schemas["MetricsView"];
export type RunMetrics = Schemas["RunMetrics"];
export type RunDetail = Schemas["RunDetail"];
export type VerificationStatus = Schemas["VerificationStatus"];
export type EventEnvelope = Schemas["EventEnvelope"];
export type ProofNodeStatus = Schemas["ProofNodeStatus"];
export type ProofNodeView = Schemas["NodeView"];
export type ProofStepView = Schemas["StepView"];
export type ProofGraphResponse = Schemas["ProofGraph"];
export type CommandAck = Schemas["CommandAck"];
export type AgentEdgeKind = Schemas["AgentEdgeKind"];
export type AgentExecutionNode = Schemas["AgentExecutionNode"];
export type AgentGraphResponse = Schemas["AgentGraph"];
export type ArchivedSpan = Schemas["ArchivedSpan"];
export type TraceView = Schemas["TraceView"];
export type KnowledgeObjectClass = Schemas["ObjectClass"];
export type KnowledgeObject = Schemas["KnowledgeObject"];
export type TrustLevel = Schemas["TrustLevel"];
export type KnowledgeEdge = Schemas["KnowledgeEdge"];
export type KnowledgeGraphResponse = Schemas["KnowledgeGraph"];
export type PossiblePremisesResponse = Schemas["PossiblePremises"];
export type ObjectReuseResponse = Schemas["ObjectReuse"];
export type MethodExperienceResponse = Schemas["MethodExperienceList"];
export type MethodStats = Schemas["MethodStats"];
export type ProblemStatus = Schemas["ProblemStatus"];
export type Insight = Schemas["Insight"];
export type OverviewCost = Schemas["OverviewCost"];
export type BenchmarkRef = Schemas["BenchmarkRef"];
export type Recommendation = Schemas["Recommendation"];
export type ProblemRow = Schemas["ProblemRow"];
export type ActiveRun = Schemas["ActiveRun"];
export type OverviewWarning = Schemas["OverviewWarning"];
export type SuccessMetrics = Schemas["SuccessMetrics"];
export type OverviewResponse = Schemas["Overview"];
export type ImportProblemRequest = Schemas["ImportProblemRequest"];
export type ImportedProblem = Schemas["ImportedProblem"];
export type AgentProfile = Schemas["AgentProfile"];
export type ProfileVersion = Schemas["ProfileVersion"];
export type ProfileSummary = Schemas["ProfileSummary"];
export type SavedProfile = Schemas["SavedProfile"];

export const API_PREFIX = "/api/v1";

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

/** Start a run on a confirmed problem or a golden task (F-14.12, F-14.27). */
export function startRun(
  body: StartRunRequest,
  fetchFn: typeof fetch = fetch,
): Promise<StartedRun> {
  return call(fetchFn, "POST", "/runs", body);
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

export function getAgentGraph(
  runId: string,
  fetchFn: typeof fetch = fetch,
): Promise<AgentGraphResponse> {
  return call(fetchFn, "GET", `/runs/${encodeURIComponent(runId)}/agent-graph`);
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

export function getKnowledgeGraph(
  fetchFn: typeof fetch = fetch,
): Promise<KnowledgeGraphResponse> {
  return call(fetchFn, "GET", "/knowledge-graph");
}

export function getPossiblePremises(
  objectId: string,
  fetchFn: typeof fetch = fetch,
): Promise<PossiblePremisesResponse> {
  return call(
    fetchFn,
    "GET",
    `/knowledge-graph/${encodeURIComponent(objectId)}/premises`,
  );
}

export function getObjectReuse(
  objectId: string,
  fetchFn: typeof fetch = fetch,
): Promise<ObjectReuseResponse> {
  return call(
    fetchFn,
    "GET",
    `/knowledge-graph/${encodeURIComponent(objectId)}/reuse`,
  );
}

export function getMethodExperience(
  problemClass: string | null,
  fetchFn: typeof fetch = fetch,
): Promise<MethodExperienceResponse> {
  const query =
    problemClass === null
      ? ""
      : `?problem_class=${encodeURIComponent(problemClass)}`;
  return call(fetchFn, "GET", `/methods/experience${query}`);
}

export function getOverview(
  fetchFn: typeof fetch = fetch,
): Promise<OverviewResponse> {
  return call(fetchFn, "GET", "/overview");
}

export function importProblem(
  body: ImportProblemRequest,
  fetchFn: typeof fetch = fetch,
): Promise<ImportedProblem> {
  return call(fetchFn, "POST", "/problems", body);
}

/** Record a person's fidelity check of an imported Lean problem (F-14.27). */
export function reviewProblem(
  problemId: string,
  body: FidelityReviewRequest,
  fetchFn: typeof fetch = fetch,
): Promise<ReviewedStatement> {
  return call(
    fetchFn,
    "POST",
    `/problems/${encodeURIComponent(problemId)}/fidelity-reviews`,
    body,
  );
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
