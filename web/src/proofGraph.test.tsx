import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, beforeAll, describe, expect, it } from "vitest";
import type { EventEnvelope } from "./api";
import {
  EdgeLegend,
  ProofGraph,
  ProofGraphView,
} from "./components/ProofGraph";
import { buildProofGraph, EDGE_KINDS, EDGE_STYLE, toFlow } from "./proofGraph";

const RUN = "run-1";
let sequence = 0;
function event(type: string, payload: Record<string, unknown>): EventEnvelope {
  sequence += 1;
  return {
    event_id: `e${sequence}`,
    sequence,
    timestamp: "2026-11-29T12:00:00Z",
    type,
    schema_version: 1,
    run_id: RUN,
    trace_id: "t",
    payload,
  };
}

/** The reference example of UI §4.1 with AND/OR structure and all three cross edges. */
function reference(): EventEnvelope[] {
  sequence = 0;
  return [
    event("run.created", {}),
    event("proof.goal.created", { proof_node_id: "P", goal: "Haupttheorem" }),
    event("proof.expansion.created", {
      expansion_id: "A",
      goal_node_id: "P",
      action_kind: "strategy",
      action: "Algebraischer Beweis",
    }),
    event("proof.expansion.created", {
      expansion_id: "B",
      goal_node_id: "P",
      action_kind: "strategy",
      action: "Induktionsbeweis",
    }),
    event("proof.goal.created", {
      proof_node_id: "D",
      goal: "Lemma: Summenformel",
      parent_node_id: "A",
    }),
    event("proof.goal.created", {
      proof_node_id: "E",
      goal: "Induktionsanfang",
      parent_node_id: "B",
    }),
    event("proof.goal.created", {
      proof_node_id: "F",
      goal: "Induktionsschritt",
      parent_node_id: "B",
    }),
    event("proof.relation.added", {
      relation: "DEPENDS_ON",
      source_id: "F",
      target_node_id: "D",
    }),
    event("proof.relation.added", {
      relation: "REUSES",
      source_id: "E",
      target_node_id: "D",
    }),
    event("proof.relation.added", {
      relation: "REFUTES",
      source_id: "X",
      target_node_id: "E",
    }),
  ];
}

afterEach(cleanup);

beforeAll(() => {
  // React Flow measures its container; jsdom has no layout engine.
  globalThis.ResizeObserver ??= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  } as unknown as typeof ResizeObserver;
});

describe("proof graph viewmodel", () => {
  it("maps goals to OR and expansions to AND edges", () => {
    const model = buildProofGraph(reference());
    expect(model.nodes.map((n) => [n.id, n.kind])).toEqual([
      ["P", "GOAL"],
      ["A", "EXPANSION"],
      ["B", "EXPANSION"],
      ["D", "GOAL"],
      ["E", "GOAL"],
      ["F", "GOAL"],
      ["X", "COUNTEREXAMPLE"],
    ]);
    expect(
      model.edges.map((e) => `${e.kind} ${e.source}->${e.target}`),
    ).toEqual([
      "OR P->A",
      "OR P->B",
      "AND A->D",
      "AND B->E",
      "AND B->F",
      "DEPENDS_ON F->D",
      "REUSES E->D",
      "REFUTES X->E",
    ]);
  });

  it("ignores events that refer to unknown nodes", () => {
    sequence = 100;
    const model = buildProofGraph([
      event("proof.goal.created", { proof_node_id: "P", goal: "T" }),
      event("proof.goal.created", {
        proof_node_id: "Q",
        goal: "x",
        parent_node_id: "nope",
      }),
      event("proof.expansion.created", {
        expansion_id: "Y",
        goal_node_id: "nope",
        action_kind: "tactic",
        action: "simp",
      }),
      event("proof.relation.added", {
        relation: "DEPENDS_ON",
        source_id: "nope",
        target_node_id: "P",
      }),
      event("proof.relation.added", {
        relation: "OTHER",
        source_id: "P",
        target_node_id: "P",
      }),
    ]);
    expect(model.nodes.map((n) => n.id)).toEqual(["P"]);
    expect(model.edges).toEqual([]);
  });

  it("carries no node status", () => {
    const { nodes } = toFlow(buildProofGraph(reference()));
    for (const node of nodes) {
      expect(Object.keys(node.data).sort()).toEqual(["kind", "label"]);
    }
  });
});

describe("edge kinds", () => {
  it("are all labelled and differ in line pattern, width or label", () => {
    const { edges } = toFlow(buildProofGraph(reference()));
    const byKind = new Map(
      edges.map((e) => [(e.data as { kind: string }).kind, e]),
    );
    expect([...byKind.keys()].sort()).toEqual([...EDGE_KINDS].sort());
    const looks = EDGE_KINDS.map((kind) => {
      const edge = byKind.get(kind)!;
      expect(edge.label).toBe(EDGE_STYLE[kind].label);
      expect(edge.ariaLabel).toContain(EDGE_STYLE[kind].label);
      expect(edge.className).toContain(`proof-edge-${kind.toLowerCase()}`);
      const style = edge.style!;
      // Without colour: pattern and width alone tell the kinds apart.
      return `${String(style.strokeDasharray ?? "solid")}/${String(style.strokeWidth)}`;
    });
    expect(new Set(looks).size).toBe(EDGE_KINDS.length);
    expect(new Set(EDGE_KINDS.map((k) => EDGE_STYLE[k].label)).size).toBe(5);
  });

  it("appear in the legend with a label", () => {
    render(<EdgeLegend />);
    const items = within(
      screen.getByRole("list", { name: "Kantenarten" }),
    ).getAllByRole("listitem");
    expect(items.map((li) => li.dataset["kind"])).toEqual([...EDGE_KINDS]);
    for (const kind of EDGE_KINDS) {
      expect(screen.getByText(EDGE_STYLE[kind].label)).toBeDefined();
      expect(screen.getByText(kind)).toBeDefined();
    }
  });
});

describe("ProofGraph", () => {
  it("renders the nodes of the run", () => {
    render(<ProofGraphView events={reference()} />);
    expect(screen.getByText("Haupttheorem")).toBeDefined();
    expect(screen.getByText("Induktionsbeweis")).toBeDefined();
    expect(screen.getByText("Gegenbeispiel")).toBeDefined();
  });

  it("says so when the graph is empty", () => {
    render(<ProofGraphView events={[]} />);
    expect(
      screen.getByText("Noch keine Knoten im Beweisgraphen."),
    ).toBeDefined();
  });

  it("loads the events from the server", async () => {
    const events = reference();
    const fetchFn: typeof fetch = async (input) => {
      const after = Number(
        new URL(String(input), "http://x").searchParams.get("after"),
      );
      return new Response(
        JSON.stringify(events.filter((e) => e.sequence > after)),
      );
    };
    render(<ProofGraph runId={RUN} fetchFn={fetchFn} />);
    expect(await screen.findByText("Haupttheorem")).toBeDefined();
  });

  it("reports a failed load", async () => {
    const fetchFn: typeof fetch = async () =>
      new Response("down", { status: 503 });
    render(<ProofGraph runId={RUN} fetchFn={fetchFn} />);
    expect((await screen.findByRole("alert")).textContent).toBe(
      "Beweisgraph nicht ladbar",
    );
  });
});
