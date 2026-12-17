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
  getOverview,
} from "./api";

const openapi = JSON.parse(
  readFileSync(
    new URL("../../docs/reference/openapi-v1.json", import.meta.url),
    "utf8",
  ),
) as {
  paths: Record<string, unknown>;
  components: {
    schemas: Record<string, { properties?: Record<string, unknown> }>;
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

// The types come from openapi-v1.json (scripts/api-types.mjs), so only the paths that the
// hand-written request functions build remain to be checked against the schema.
describe("paths of openapi-v1.json", () => {
  it("contains every path the client requests", () => {
    const paths = Object.keys(openapi.paths);
    for (const path of [
      "/runs",
      "/runs/{run_id}",
      "/runs/{run_id}/commands",
      "/runs/{run_id}/events",
      "/runs/{run_id}/stream",
      "/runs/{run_id}/proof-graph",
      "/knowledge-graph",
      "/overview",
    ]) {
      expect(paths).toContain(`${API_PREFIX}${path}`);
    }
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
  it("requests the proof graph", async () => {
    let url = "";
    const fetchFn: typeof fetch = async (input) => {
      url = String(input);
      return response({ run_id: "r1", sequence: 0, graph: {} });
    };
    await getProofGraph("r1", fetchFn);
    expect(url).toBe("/api/v1/runs/r1/proof-graph");
  });
});

describe("events", () => {
  it("reads a page after a sequence", async () => {
    const urls: string[] = [];
    const fetchFn: typeof fetch = async (input) => {
      urls.push(String(input));
      return response([]);
    };
    expect(await listEvents("r1", 4, fetchFn, 10)).toEqual([]);
    expect(urls).toEqual(["/api/v1/runs/r1/events?after=4&limit=10"]);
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
  it("requests the overview", async () => {
    let url = "";
    const fetchFn: typeof fetch = async (input) => {
      url = String(input);
      return response({});
    };
    await getOverview(fetchFn);
    expect(url).toBe("/api/v1/overview");
  });
});
