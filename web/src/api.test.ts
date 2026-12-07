// @vitest-environment node
// Reads the committed OpenAPI document from disk, so it runs in Node instead of jsdom.
import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";
import {
  API_PREFIX,
  ApiRequestError,
  getRun,
  listRuns,
  sendCommand,
  watchRun,
  listEvents,
  getProofGraph,
  type EventEnvelope,
  type KnowledgeEdge,
  type KnowledgeObject,
  type ProofNodeStatus,
  type ProofNodeView,
  type ProofStepView,
  getOverview,
  type MetricsView,
  type OverviewCost,
  type OverviewResponse,
  type ProblemRow,
  type ProblemStatus,
  type RunMetrics,
  type RunStatus,
} from "./api";

const openapi = JSON.parse(
  readFileSync(
    new URL("../../docs/reference/openapi-v1.json", import.meta.url),
    "utf8",
  ),
) as {
  paths: Record<string, unknown>;
  components: {
    schemas: Record<
      string,
      { properties?: Record<string, unknown>; enum?: string[] }
    >;
  };
};

function response(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function json(body: unknown, status = 200): typeof fetch {
  return async () => response(body, status);
}

describe("contract with openapi-v1.json", () => {
  it("knows the knowledge graph path and the fields the view reads (F-21.01)", () => {
    expect(Object.keys(openapi.paths)).toContain(
      `${API_PREFIX}/knowledge-graph`,
    );
    const fields = (name: string) =>
      Object.keys(openapi.components.schemas[name]?.properties ?? {});
    expect(fields("KnowledgeGraph").sort()).toEqual(["edges", "objects"]);
    const object: (keyof KnowledgeObject)[] = [
      "object_id",
      "object_class",
      "name",
      "content",
      "source_id",
      "proof_artifact_id",
      "verification_status",
      "created_at",
      "trust_level",
      "quarantined",
    ];
    expect(fields("KnowledgeObject").sort()).toEqual([...object].sort());
    const edge: (keyof KnowledgeEdge)[] = [
      "edge_id",
      "relation",
      "from_object_id",
      "to_object_id",
      "source_id",
      "proof_artifact_id",
      "verification_status",
      "provenance",
      "confidence",
      "created_at",
      "trust_level",
      "quarantined",
    ];
    expect(fields("KnowledgeEdge").sort()).toEqual([...edge].sort());
    expect(fields("Provenance")).toContain("epistemic_level");
  });

  it("knows the run list path and fields", () => {
    expect(Object.keys(openapi.paths)).toContain(`${API_PREFIX}/runs`);
    const summary = openapi.components.schemas["RunSummary"]?.properties ?? {};
    expect(Object.keys(summary).sort()).toEqual(
      ["last_sequence", "pause_reason", "run_id", "status"].sort(),
    );
    const statuses: RunStatus[] = [
      "RUNNING",
      "PAUSED",
      "COMPLETED",
      "FAILED",
      "CANCELLED",
    ];
    expect(openapi.components.schemas["RunStatus"]?.enum?.sort()).toEqual(
      statuses.sort(),
    );
  });
});

describe("run detail and command contract", () => {
  const fields = (name: string) =>
    Object.keys(openapi.components.schemas[name]?.properties ?? {}).sort();

  it("knows the run detail and command paths", () => {
    expect(Object.keys(openapi.paths)).toContain(`${API_PREFIX}/runs/{run_id}`);
    expect(Object.keys(openapi.paths)).toContain(
      `${API_PREFIX}/runs/{run_id}/commands`,
    );
  });

  it("matches the run metrics fields the cards use", () => {
    expect(fields("RunDetail")).toEqual(
      expect.arrayContaining(["metrics", "run_metrics"]),
    );
    const metrics: (keyof RunMetrics)[] = [
      "agents_active",
      "agents_completed",
      "proof_attempts",
      "search_branches",
      "verified_lemmas",
      "verified_proofs",
      "open_obligations",
      "tokens_used",
      "attempts_without_token_count",
    ];
    expect(fields("RunMetrics")).toEqual(expect.arrayContaining(metrics));
    const view: (keyof MetricsView)[] = [
      "model_calls_used",
      "tokens_used",
      "runtime_seconds_used",
    ];
    expect(fields("MetricsView")).toEqual(expect.arrayContaining(view));
  });

  it("matches the RunDetail, counter, budget and ack fields", () => {
    expect(fields("RunDetail")).toEqual(
      expect.arrayContaining([
        "created",
        "remaining",
        "state_version",
        "status",
        "run_id",
      ]),
    );
    expect(fields("RunDetail")).not.toContain("counters");
    expect(fields("RemainingBudget")).toEqual(
      expect.arrayContaining(["model_calls", "runtime_seconds"]),
    );
    expect(fields("CommandAck")).toEqual(
      expect.arrayContaining(["run_status", "state_version", "command_id"]),
    );
  });
});

describe("getRun and sendCommand", () => {
  const fields = (name: string) =>
    Object.keys(openapi.components.schemas[name]?.properties ?? {});

  it("requests GET /api/v1/runs/{run_id}", async () => {
    let url = "";
    const fetchFn: typeof fetch = async (input) => {
      url = String(input);
      return response({ run_id: "r1" });
    };
    await getRun("r1", fetchFn);
    expect(url).toBe("/api/v1/runs/r1");
  });

  it("posts the command with the expected state version", async () => {
    let url = "";
    let init: RequestInit | undefined;
    const fetchFn: typeof fetch = async (input, i) => {
      url = String(input);
      init = i;
      return response({ run_status: "PAUSED" });
    };
    await sendCommand("r1", "run.stop", 4, { confirm: true }, fetchFn, "c1");
    expect(url).toBe("/api/v1/runs/r1/commands");
    expect(init?.method).toBe("POST");
    const body = JSON.parse(String(init?.body)) as Record<string, unknown>;
    expect(
      Object.keys(body).every((k) => fields("CommandRequest").includes(k)),
    ).toBe(true);
    expect(body).toEqual({
      command_id: "c1",
      run_id: "r1",
      type: "run.stop",
      expected_state_version: 4,
      parameters: { confirm: true },
      requested_by: "user",
    });
  });
});

describe("listRuns", () => {
  it("requests GET /api/v1/runs and returns the list", async () => {
    let url = "";
    const fetchFn: typeof fetch = async (input) => {
      url = String(input);
      return response({ runs: [] });
    };
    expect(await listRuns(fetchFn)).toEqual({ runs: [] });
    expect(url).toBe("/api/v1/runs");
  });

  it("turns an API error body into ApiRequestError", async () => {
    const error = await listRuns(
      json(
        { error: "UNAVAILABLE", message: "read backend not configured" },
        503,
      ),
    ).catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiRequestError);
    expect(error).toMatchObject({ status: 503, error: "UNAVAILABLE" });
  });

  it("keeps a generic message when the error body is not JSON", async () => {
    const fetchFn: typeof fetch = async () =>
      new Response("Bad Gateway", { status: 502 });
    await expect(listRuns(fetchFn)).rejects.toMatchObject({
      status: 502,
      error: "HTTP_ERROR",
    });
  });
});

describe("watchRun", () => {
  it("reports each event sequence and resumes after the last one", async () => {
    const urls: string[] = [];
    const seen: number[] = [];
    const controller = new AbortController();
    const fetchFn: typeof fetch = async (input) => {
      urls.push(String(input));
      if (urls.length > 1) controller.abort();
      return new Response(
        "id: 3\nevent: run.paused\ndata: {}\n\n: keep-alive\n\nid: 4\nevent: x\ndata: {}\n\n",
      );
    };
    await watchRun("r1", (s) => seen.push(s), controller.signal, fetchFn, 0);
    expect(seen.slice(0, 2)).toEqual([3, 4]);
    expect(urls[0]).toBe("/api/v1/runs/r1/stream?after=0");
    expect(urls[1]).toBe("/api/v1/runs/r1/stream?after=4");
    expect(Object.keys(openapi.paths)).toContain(
      `${API_PREFIX}/runs/{run_id}/stream`,
    );
  });
});

describe("proof graph", () => {
  const fields = (name: string) =>
    Object.keys(openapi.components.schemas[name]?.properties ?? {}).sort();

  it("requests the proof graph and matches its schema", async () => {
    let url = "";
    const fetchFn: typeof fetch = async (input) => {
      url = String(input);
      return response({ run_id: "r1", sequence: 0, graph: {} });
    };
    await getProofGraph("r1", fetchFn);
    expect(url).toBe("/api/v1/runs/r1/proof-graph");
    expect(fields("ProofGraph")).toEqual(["graph", "run_id", "sequence"]);
    const node: (keyof ProofNodeView)[] = ["goal", "parent_node_id", "status"];
    expect(fields("NodeView")).toEqual([...node].sort());
    const step: (keyof ProofStepView)[] = [
      "attempt_id",
      "tactic",
      "proof_node_id",
      "accepted",
      "verification",
      "verification_result_id",
    ];
    expect(fields("StepView")).toEqual([...step].sort());
    const statuses: ProofNodeStatus[] = [
      "VERIFIED",
      "RUNNING",
      "WAITING",
      "FAILED",
      "CONJECTURED",
      "ABANDONED",
      "REFUTED",
    ];
    expect(openapi.components.schemas["ProofNodeStatus"]?.enum?.sort()).toEqual(
      statuses.sort(),
    );
  });
});

describe("events", () => {
  it("reads a page after a sequence and keeps the envelope fields", async () => {
    const urls: string[] = [];
    const fetchFn: typeof fetch = async (input) => {
      urls.push(String(input));
      return response([]);
    };
    expect(await listEvents("r1", 4, fetchFn, 10)).toEqual([]);
    expect(urls).toEqual(["/api/v1/runs/r1/events?after=4&limit=10"]);
    const schema = openapi.components.schemas["EventEnvelope"]!;
    const fields: (keyof EventEnvelope)[] = [
      "event_id",
      "sequence",
      "timestamp",
      "type",
      "schema_version",
      "run_id",
      "trace_id",
      "payload",
      "problem_id",
      "agent_id",
      "proof_node_id",
      "parent_event_id",
      "verification_artifact_id",
      "privacy_classification",
    ];
    expect(Object.keys(schema.properties ?? {}).sort()).toEqual(
      [...fields].sort(),
    );
  });

  it("passes the stream envelope and starts after a given sequence", async () => {
    const urls: string[] = [];
    const seen: (EventEnvelope | undefined)[] = [];
    const controller = new AbortController();
    const fetchFn: typeof fetch = async (input) => {
      urls.push(String(input));
      controller.abort();
      return new Response(
        'id: 5\nevent: run.paused\ndata: {"sequence": 5, "type": "run.paused"}\n\nid: 6\nevent: x\ndata: not json\n\n',
      );
    };
    await watchRun(
      "r1",
      (_, e) => seen.push(e),
      controller.signal,
      fetchFn,
      0,
      4,
    );
    expect(urls[0]).toBe("/api/v1/runs/r1/stream?after=4");
    expect(seen).toEqual([{ sequence: 5, type: "run.paused" }, undefined]);
  });
});

describe("research overview", () => {
  const fields = (name: string) =>
    Object.keys(openapi.components.schemas[name]?.properties ?? {}).sort();

  it("requests the overview and matches its schema", async () => {
    let url = "";
    const fetchFn: typeof fetch = async (input) => {
      url = String(input);
      return response({});
    };
    await getOverview(fetchFn);
    expect(url).toBe("/api/v1/overview");
    expect(Object.keys(openapi.paths)).toContain(`${API_PREFIX}/overview`);
    const row: (keyof ProblemRow)[] = [
      "problem_id",
      "title",
      "status",
      "last_activity",
      "runs",
      "active_runs",
      "agents_active",
      "last_insight",
      "cost",
      "benchmark",
      "recommendation",
    ];
    expect(fields("ProblemRow")).toEqual([...row].sort());
    const overview: (keyof OverviewResponse)[] = [
      "problems",
      "active_runs",
      "warnings",
      "success",
    ];
    expect(fields("Overview")).toEqual([...overview].sort());
    const cost: (keyof OverviewCost)[] = ["model_calls", "tokens", "cost"];
    expect(fields("OverviewCost")).toEqual([...cost].sort());
    const statuses: ProblemStatus[] = [
      "PROVED",
      "IN_PROGRESS",
      "OPEN",
      "NOT_STARTED",
    ];
    expect(openapi.components.schemas["ProblemStatus"]?.enum?.sort()).toEqual(
      statuses.sort(),
    );
  });
});
