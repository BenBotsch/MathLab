// Client of the versioned MathLab API (F-14.01). The types of requests and responses are generated
// from docs/reference/openapi-v1.json (`pnpm api:generate`, F-26.12), so a schema change shows up
// in the type check; only the aliases below carry the names the client uses.

import { ApiRequestError, type FieldError } from "./apiError";
import { errorSummary } from "./errorText";
import { publishNotice } from "./notices";

export { ApiRequestError };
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
export type ReportList = Schemas["ReportList"];
export type ReportPreview = Schemas["ReportPreview"];
export type ProofReport = Schemas["ProofReport"];
export type StepJustification = Schemas["StepJustification"];
export type ExportFormat = "markdown" | "latex" | "pdf" | "lean";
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
export type LabConfiguration = Schemas["Configuration"];
export type LabConfigurationKind = Schemas["ConfigurationKind"];
export type LabConfigurationList = Schemas["ConfigurationList"];
export type LabComparison = Schemas["LaboratoryComparison"];

export const API_PREFIX = "/api/v1";

/** Error body of the API (`ApiError`); `error` is the error type, e.g. `UNAVAILABLE`. */

export function getProofGraph(
  runId: string,
  fetchFn: typeof fetch = fetch,
): Promise<ProofGraphResponse> {
  return call(fetchFn, `/runs/${encodeURIComponent(runId)}/proof-graph`);
}

const reportPath = (runId: string, version: number) =>
  `/runs/${encodeURIComponent(runId)}/reports/${version}`;

/** Versions of the proof report of a run, oldest first (F-13.04). */
export function getReports(
  runId: string,
  fetchFn: typeof fetch = fetch,
): Promise<ReportList> {
  return call(fetchFn, `/runs/${encodeURIComponent(runId)}/reports`);
}

export function getReportPreview(
  runId: string,
  version: number,
  fetchFn: typeof fetch = fetch,
): Promise<ReportPreview> {
  return call(fetchFn, `${reportPath(runId, version)}/preview`);
}

export function getReport(
  runId: string,
  version: number,
  fetchFn: typeof fetch = fetch,
): Promise<ProofReport> {
  return call(fetchFn, reportPath(runId, version));
}

/** What one step of a proof in a report version relies on (F-13.06). */
export function getStepJustification(
  runId: string,
  version: number,
  resultId: string,
  index: number,
  fetchFn: typeof fetch = fetch,
): Promise<StepJustification> {
  return call(
    fetchFn,
    `${reportPath(runId, version)}/proofs/${encodeURIComponent(resultId)}/steps/${index}`,
  );
}

/** One report version as a file (F-13.05). Creating a PDF may take a while. */
export function downloadReport(
  runId: string,
  version: number,
  format: ExportFormat,
  fetchFn: typeof fetch = fetch,
): Promise<Blob> {
  return request(
    fetchFn,
    `${reportPath(runId, version)}/export?format=${format}`,
    { method: "GET" },
    WRITE_TIMEOUT_MS,
    (response) => response.blob(),
  );
}

/** A counterexample with the conditions needed to reproduce it, as a file (F-21.10). */
export function downloadCounterexample(
  runId: string,
  counterexampleId: string,
  fetchFn: typeof fetch = fetch,
): Promise<Blob> {
  return request(
    fetchFn,
    `/runs/${encodeURIComponent(runId)}/counterexamples/${encodeURIComponent(counterexampleId)}/export`,
    { method: "GET" },
    WRITE_TIMEOUT_MS,
    (response) => response.blob(),
  );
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

const COMMAND_DONE: Readonly<Record<CommandType, string>> = {
  "run.pause": "Run pausiert.",
  "run.resume": "Run fortgesetzt.",
  "run.stop": "Run gestoppt.",
  "run.budget": "Budget geändert.",
  "agent.stop": "Agent gestoppt.",
  "agent.follow_up": "Auftrag an den Agenten angenommen.",
  "branch.prioritize": "Priorität geändert.",
  "branch.investigate": "Neuer Versuch angenommen.",
  "hint.add": "Hinweis gespeichert.",
  "lemma.recheck": "Erneute Prüfung angenommen.",
  "experiment.change_parameters": "Parameteränderung angenommen.",
  "escalation.resolve": "Antwort angenommen.",
};

/** Target of a command that does not apply to the whole run (F-18.06). */
export interface CommandTarget {
  agent_id?: string;
  /** Search branch, a goal node's id (F-20.03, F-20.04). */
  branch_id?: string;
  proof_node_id?: string;
}

/** A request without answer ends after this time; a write may compile Lean and takes longer. */
export const READ_TIMEOUT_MS = 30_000;
export const WRITE_TIMEOUT_MS = 120_000;

/** Send one request and read its answer, both within `timeoutMs` (F-15.29). */
async function request<T>(
  fetchFn: typeof fetch,
  path: string,
  init: RequestInit,
  timeoutMs: number,
  read: (response: Response) => Promise<T>,
): Promise<T> {
  const controller = new AbortController();
  let timer: ReturnType<typeof setTimeout> | undefined;
  // Sent along so that a request without answer can still be found in the server log. Outside
  // a secure context there is no `randomUUID`; then the server picks the ID.
  const traceId = globalThis.crypto.randomUUID?.() ?? null;
  const headers = new Headers(init.headers);
  if (traceId) headers.set("X-Trace-Id", traceId);
  const timeout = new Promise<never>((_resolve, reject) => {
    timer = setTimeout(() => {
      reject(
        new ApiRequestError(
          0,
          "TIMEOUT",
          init.method === "GET"
            ? "Der Server hat nicht rechtzeitig geantwortet."
            : "Keine Antwort. Ob die Aktion ausgeführt wurde, ist offen; prüfe den Stand, bevor du sie wiederholst.",
          traceId,
        ),
      );
      controller.abort();
    }, timeoutMs);
  });
  const answer = async () => {
    const response = await fetchFn(`${API_PREFIX}${path}`, {
      ...init,
      headers,
      signal: controller.signal,
    });
    if (!response.ok) throw await failureOf(response, init.method, path);
    return read(response);
  };
  try {
    return await Promise.race([answer(), timeout]);
  } finally {
    clearTimeout(timer);
  }
}

async function failureOf(
  response: Response,
  method: string | undefined,
  path: string,
): Promise<ApiRequestError> {
  let error = "HTTP_ERROR";
  let message = `${method} ${path} failed with ${response.status}`;
  let traceId = response.headers.get("X-Trace-Id");
  let fields: readonly FieldError[] = [];
  try {
    const data = (await response.json()) as {
      error?: string;
      message?: string;
      trace_id?: string;
      details?: unknown;
    };
    fields = fieldErrors(data.details);
    error = data.error ?? error;
    message = data.message ?? message;
    traceId = data.trace_id ?? traceId;
  } catch {
    // The body is not JSON, e.g. a proxy error page; keep the generic message.
  }
  return new ApiRequestError(response.status, error, message, traceId, fields);
}

/** The well-formed entries of `details`; anything else is dropped. */
function fieldErrors(details: unknown): FieldError[] {
  if (!Array.isArray(details)) return [];
  return details.flatMap((entry: unknown) => {
    const { loc, msg, type } = (entry ?? {}) as {
      loc?: unknown;
      msg?: unknown;
      type?: unknown;
    };
    return Array.isArray(loc) &&
      loc.every((p) => typeof p === "string" || typeof p === "number") &&
      typeof msg === "string"
      ? [{ loc, msg, ...(typeof type === "string" && { type }) }]
      : [];
  });
}

/** A read. Its failure is also announced, with the trace ID the views do not show. */
async function get<T>(
  fetchFn: typeof fetch,
  path: string,
  accept: string,
  read: (response: Response) => Promise<T>,
): Promise<T> {
  try {
    return await request(
      fetchFn,
      path,
      { method: "GET", headers: { Accept: accept } },
      READ_TIMEOUT_MS,
      read,
    );
  } catch (err) {
    // Without a span archive the trace view explains itself (F-23.02).
    const expected =
      path.endsWith("/spans") &&
      err instanceof ApiRequestError &&
      err.status === 503;
    if (!expected)
      publishNotice({
        kind: "error",
        text: errorSummary(err),
        traceId: err instanceof ApiRequestError ? err.traceId : null,
        retry: err instanceof ApiRequestError && err.error === "TIMEOUT",
      });
    throw err;
  }
}

function call<T>(fetchFn: typeof fetch, path: string): Promise<T> {
  return get(
    fetchFn,
    path,
    "application/json",
    async (response) => (await response.json()) as T,
  );
}

/**
 * A write. Success is announced as `done`. A failure is announced too: the sender shows it next
 * to its control, which may be gone by the time the answer arrives.
 */
async function write<T>(
  fetchFn: typeof fetch,
  method: "POST" | "PUT",
  path: string,
  body: unknown,
  done: string,
): Promise<T> {
  let result: T;
  try {
    result = await request(
      fetchFn,
      path,
      {
        method,
        headers: {
          Accept: "application/json",
          "Content-Type": "application/json",
        },
        body: JSON.stringify(body),
      },
      WRITE_TIMEOUT_MS,
      async (response) => (await response.json()) as T,
    );
  } catch (err) {
    publishNotice({
      kind: "error",
      text: errorSummary(err),
      traceId: err instanceof ApiRequestError ? err.traceId : null,
    });
    throw err;
  }
  publishNotice({ kind: "success", text: done });
  return result;
}

/**
 * Bytes of a stored artifact as text (`GET /artifacts/{ref}`, F-14.06). The server serves every
 * artifact as `application/octet-stream`; Lean sources and JSON reports are UTF-8.
 */
export function getArtifactText(
  ref: string,
  fetchFn: typeof fetch = fetch,
): Promise<string> {
  return get(
    fetchFn,
    `/artifacts/${encodeURIComponent(ref)}`,
    "application/octet-stream",
    (response) => response.text(),
  );
}

export function listRuns(fetchFn: typeof fetch = fetch): Promise<RunList> {
  return call(fetchFn, "/runs");
}

/** Start a run on a confirmed problem or a golden task (F-14.12, F-14.27). */
export function startRun(
  body: StartRunRequest,
  fetchFn: typeof fetch = fetch,
): Promise<StartedRun> {
  return write(fetchFn, "POST", "/runs", body, "Run gestartet.");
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
  return write(
    fetchFn,
    "POST",
    `/runs/${encodeURIComponent(runId)}/fork`,
    sequence === null ? {} : { sequence },
    "Neuer Run gestartet.",
  );
}

export function getRun(
  runId: string,
  fetchFn: typeof fetch = fetch,
): Promise<RunDetail> {
  return call(fetchFn, `/runs/${encodeURIComponent(runId)}`);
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
  return write(
    fetchFn,
    "POST",
    `/runs/${encodeURIComponent(runId)}/commands`,
    {
      command_id: commandId,
      type,
      run_id: runId,
      requested_by: "user",
      expected_state_version: expectedVersion,
      parameters,
      ...target,
    },
    COMMAND_DONE[type],
  );
}

/** The server sends a keep-alive every 15 seconds. */
export const STREAM_IDLE_MS = 45_000;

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
  onConnection: (connected: boolean) => void = () => {},
): Promise<void> {
  let after = from;
  while (!signal.aborted) {
    // A connection that stays silent longer than several keep-alives is dead.
    const connection = new AbortController();
    const stop = () => connection.abort();
    signal.addEventListener("abort", stop, { once: true });
    let idle: ReturnType<typeof setTimeout> | undefined;
    let reader: ReadableStreamDefaultReader<string> | undefined;
    const alive = () => {
      clearTimeout(idle);
      idle = setTimeout(() => {
        stop();
        void reader?.cancel().catch(() => {});
      }, STREAM_IDLE_MS);
    };
    try {
      alive();
      const response = await fetchFn(
        `${API_PREFIX}/runs/${encodeURIComponent(runId)}/stream?after=${after}`,
        {
          headers: { Accept: "text/event-stream" },
          signal: connection.signal,
        },
      );
      if (!response.ok || !response.body) throw new Error("stream unavailable");
      reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
      onConnection(true);
      let buffer = "";
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        alive();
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
    } finally {
      clearTimeout(idle);
      signal.removeEventListener("abort", stop);
    }
    if (signal.aborted) return;
    onConnection(false);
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
  return call(fetchFn, `/runs/${encodeURIComponent(runId)}/agent-graph`);
}

export function getTrace(
  runId: string,
  traceId: string,
  fetchFn: typeof fetch = fetch,
): Promise<TraceView> {
  return call(
    fetchFn,
    `/runs/${encodeURIComponent(runId)}/traces/${encodeURIComponent(traceId)}`,
  );
}

export function getKnowledgeGraph(
  fetchFn: typeof fetch = fetch,
): Promise<KnowledgeGraphResponse> {
  return call(fetchFn, "/knowledge-graph");
}

export function getPossiblePremises(
  objectId: string,
  fetchFn: typeof fetch = fetch,
): Promise<PossiblePremisesResponse> {
  return call(
    fetchFn,
    `/knowledge-graph/${encodeURIComponent(objectId)}/premises`,
  );
}

export function getObjectReuse(
  objectId: string,
  fetchFn: typeof fetch = fetch,
): Promise<ObjectReuseResponse> {
  return call(
    fetchFn,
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
  return call(fetchFn, `/methods/experience${query}`);
}

export function getLabConfigurations(
  fetchFn: typeof fetch = fetch,
): Promise<LabConfigurationList> {
  return call(fetchFn, "/laboratory/configurations");
}

/** Configuration `a` against `b` over their seeds (F-21.06). */
export function getLabComparison(
  a: string,
  b: string,
  fetchFn: typeof fetch = fetch,
): Promise<LabComparison> {
  const query = new URLSearchParams({ a, b }).toString();
  return call(fetchFn, `/laboratory/comparison?${query}`);
}

export function getOverview(
  fetchFn: typeof fetch = fetch,
): Promise<OverviewResponse> {
  return call(fetchFn, "/overview");
}

export function importProblem(
  body: ImportProblemRequest,
  fetchFn: typeof fetch = fetch,
): Promise<ImportedProblem> {
  return write(fetchFn, "POST", "/problems", body, "Problem importiert.");
}

/** Record a person's fidelity check of an imported Lean problem (F-14.27). */
export function reviewProblem(
  problemId: string,
  body: FidelityReviewRequest,
  fetchFn: typeof fetch = fetch,
): Promise<ReviewedStatement> {
  return write(
    fetchFn,
    "POST",
    `/problems/${encodeURIComponent(problemId)}/fidelity-reviews`,
    body,
    "Prüfung gespeichert.",
  );
}

export function listProfiles(
  fetchFn: typeof fetch = fetch,
): Promise<ProfileSummary[]> {
  return call(fetchFn, "/profiles");
}

export function listProfileVersions(
  name: string,
  fetchFn: typeof fetch = fetch,
): Promise<ProfileVersion[]> {
  return call(fetchFn, `/profiles/${encodeURIComponent(name)}/versions`);
}

/** Saves a new version; running runs keep the version they started with (F-15.12). */
export function saveProfile(
  name: string,
  profile: AgentProfile,
  fetchFn: typeof fetch = fetch,
): Promise<SavedProfile> {
  return write(
    fetchFn,
    "PUT",
    `/profiles/${encodeURIComponent(name)}`,
    profile,
    "Profil gespeichert.",
  );
}
