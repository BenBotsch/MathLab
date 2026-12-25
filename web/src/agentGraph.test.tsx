import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import openapiDoc from "../../docs/reference/openapi-v1.json";
import type { AgentGraphResponse } from "./api";
import {
  AGENT_EDGE_KINDS,
  AGENT_EDGE_STYLE,
  LAYER_GAP,
  layoutAgentGraph,
} from "./agentGraph";
import { EDGE_STYLE } from "./proofGraph";
import {
  AgentExecutionGraph,
  AgentExecutionGraphView,
} from "./components/AgentExecutionGraph";

afterEach(cleanup);

const x = (id: string, task: string | null = null) => ({
  execution_id: id,
  agent_id: id,
  task_id: task,
});

/** The UI §5.1 reference example: orchestrator, planner, two provers, verifier, knowledge. */
const reference: AgentGraphResponse = {
  run_id: "r1",
  sequence: 12,
  agents: {},
  executions: [
    x("O", "t-root"),
    x("P", "t-plan"),
    x("I", "t-ind"),
    x("S"),
    x("V"),
    x("K"),
  ],
  edges: [
    { kind: "ASSIGNMENT", source: "O", target: "P" },
    { kind: "ASSIGNMENT", source: "P", target: "I" },
    { kind: "ASSIGNMENT", source: "P", target: "S" },
    { kind: "DEPENDENCY", source: "I", target: "V" },
    { kind: "DEPENDENCY", source: "S", target: "V" },
    { kind: "DEPENDENCY", source: "V", target: "K" },
    { kind: "RESULT", source: "I", target: "P" },
    { kind: "DATA_FLOW", source: "P", target: "S" },
  ],
};

describe("layoutAgentGraph", () => {
  it("layers the UI §5.1 example as in the source", () => {
    const depth = Object.fromEntries(
      layoutAgentGraph(reference).nodes.map((n) => [n.id, n.y / LAYER_GAP]),
    );
    expect(depth).toEqual({ O: 0, P: 1, I: 2, S: 2, V: 3, K: 4 });
  });

  it("drops edges to unknown executions", () => {
    const layout = layoutAgentGraph({
      ...reference,
      edges: [{ kind: "ASSIGNMENT", source: "O", target: "gone" }],
    });
    expect(layout.edges).toEqual([]);
  });
});

describe("edge kinds", () => {
  it("are the server's kinds, all labelled, none DEPENDS_ON", () => {
    const schemas = openapiDoc.components.schemas as Record<
      string,
      { enum?: string[] }
    >;
    expect([...(schemas["AgentEdgeKind"]?.enum ?? [])].sort()).toEqual(
      [...AGENT_EDGE_KINDS].sort(),
    );
    expect(AGENT_EDGE_KINDS).not.toContain("DEPENDS_ON");
    const labels = AGENT_EDGE_KINDS.map((k) => AGENT_EDGE_STYLE[k].label);
    expect(new Set(labels).size).toBe(AGENT_EDGE_KINDS.length);
    // Distinct from the proof graph: no shared label.
    const proofLabels = Object.values(EDGE_STYLE).map((s) => s.label);
    for (const label of labels) expect(proofLabels).not.toContain(label);
  });

  it("every drawn edge carries its label", () => {
    const { container } = render(<AgentExecutionGraphView graph={reference} />);
    const drawn = container.querySelectorAll(".agent-edge");
    expect(drawn).toHaveLength(reference.edges?.length ?? 0);
    for (const edge of drawn) {
      const kind = edge.getAttribute(
        "data-kind",
      ) as keyof typeof AGENT_EDGE_STYLE;
      expect(edge.querySelector(".agent-edge-label")?.textContent).toBe(
        AGENT_EDGE_STYLE[kind].label,
      );
    }
    expect(container.querySelectorAll(".agent-graph-node")).toHaveLength(6);
    expect(container.querySelector(".react-flow")).toBeNull();
  });
});

describe("AgentExecutionGraph", () => {
  it("loads GET /runs/{id}/agent-graph", async () => {
    let url = "";
    const fetchFn: typeof fetch = async (input) => {
      url = String(input);
      return new Response(JSON.stringify(reference));
    };
    render(<AgentExecutionGraph runId="r1" version={1} fetchFn={fetchFn} />);
    expect(
      await screen.findByRole("img", { name: "Agent Execution Graph" }),
    ).toBeDefined();
    expect(url).toBe("/api/v1/runs/r1/agent-graph");
  });

  it("reports a failed load", async () => {
    const fetchFn: typeof fetch = async () =>
      new Response("down", { status: 503 });
    render(<AgentExecutionGraph runId="r1" version={1} fetchFn={fetchFn} />);
    expect((await screen.findByRole("alert")).textContent).toBe(
      "Ausführungsgraph nicht ladbar",
    );
  });
});
