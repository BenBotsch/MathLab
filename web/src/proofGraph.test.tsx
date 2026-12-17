import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { Profiler } from "react";
import { afterEach, beforeAll, describe, expect, it } from "vitest";
import type { EventEnvelope, ProofGraphResponse, ProofNodeStatus } from "./api";
import {
  EdgeLegend,
  ProofGraph,
  ProofGraphView,
} from "./components/ProofGraph";
import { ProofNodeCard } from "./components/ProofNode";
import fixture from "./fixtures/proof-graph-deltas.json";
import {
  applyGraphDelta,
  buildProofGraph,
  EDGE_KINDS,
  EDGE_STYLE,
  COLUMN,
  goalStatus,
  hierarchicalLayout,
  LAYOUTS,
  layoutNodes,
  markSelected,
  NO_METHOD,
  ROW,
  passesFilter,
  toFlow,
  verificationGrades,
  waitingNodes,
  type FlowNodeData,
  type GraphNode,
  type ProofGraphModel,
} from "./proofGraph";

const RUN = "run-1";
/** Status text inside a node badge, not the filter options of the same name. */
const BADGE = { ignore: "option, script, style" };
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

  it("derives no node status from the events", () => {
    const { nodes } = toFlow(buildProofGraph(reference()));
    for (const node of nodes) expect(node.data.status).toBeNull();
  });

  it("keeps method, agent and the last change of each node", () => {
    const events = reference();
    const touched = event("proof.step.proposed", { step_id: "s" });
    touched.proof_node_id = "F";
    touched.timestamp = "2026-11-29T12:05:00Z";
    events[2]!.agent_id = "planner";
    const byId = new Map(
      buildProofGraph([...events, touched]).nodes.map((n) => [n.id, n]),
    );
    expect(byId.get("A")).toMatchObject({
      method: "strategy",
      agent: "planner",
    });
    expect(byId.get("D")?.method).toBe("strategy");
    expect(byId.get("P")?.method).toBeNull();
    expect(byId.get("F")?.updatedAt).toBe("2026-11-29T12:05:00Z");
    expect(byId.get("E")?.updatedAt).toBe("2026-11-29T12:00:00Z");
  });
});

function server(
  nodes: Record<string, ProofNodeStatus>,
  verified: Record<string, string | null> = {},
): ProofGraphResponse {
  return {
    run_id: RUN,
    sequence: 100,
    graph: {
      attempts: {},
      nodes: Object.fromEntries(
        Object.entries(nodes).map(([id, status]) => [
          id,
          { goal: id, parent_node_id: null, status },
        ]),
      ),
      steps: Object.fromEntries(
        Object.entries(verified).map(([node, result]) => [
          `step-${node}`,
          {
            accepted: false,
            attempt_id: "a",
            tactic: "simp",
            proof_node_id: node,
            verification: "VERIFIED" as const,
            verification_result_id: result,
          },
        ]),
      ),
    },
  };
}

describe("node status", () => {
  it("shows VERIFIED only with a verification result", () => {
    const shown = goalStatus(
      server(
        { P: "VERIFIED", D: "VERIFIED", E: "VERIFIED", F: "RUNNING" },
        { P: "vr-1", D: null },
      ),
    );
    expect(shown.get("P")).toEqual({ status: "VERIFIED", unproven: false });
    expect(shown.get("D")).toEqual({ status: "WAITING", unproven: true });
    expect(shown.get("E")).toEqual({ status: "WAITING", unproven: true });
    expect(shown.get("F")).toEqual({ status: "RUNNING", unproven: false });
    expect(goalStatus(null).size).toBe(0);
  });

  it("counts unverified direct subgoals of each goal", () => {
    const status = goalStatus(
      server(
        { D: "VERIFIED", E: "VERIFIED", F: "FAILED" },
        { D: "vr", E: "vr" },
      ),
    );
    const { nodes } = toFlow(buildProofGraph(reference()), status);
    const byId = new Map(nodes.map((n) => [n.id, n.data]));
    expect(byId.get("P")?.openSubgoals).toBe(1);
    expect(byId.get("B")?.openSubgoals).toBeNull();
    expect(byId.get("F")?.status?.status).toBe("FAILED");
    expect(byId.get("A")?.status).toBeNull();
  });

  const data = (over: Partial<FlowNodeData> = {}): FlowNodeData => ({
    label: "Lemma: Summenformel",
    kind: "GOAL",
    method: "strategy",
    agent: "prover",
    updatedAt: "2026-11-29T12:00:00Z",
    status: { status: "VERIFIED", unproven: false },
    openSubgoals: 2,
    priority: null,
    estimate: null,
    childCount: 0,
    hidden: null,
    ...over,
  });

  it("shows every node field with label and status icon", () => {
    render(
      <ProofNodeCard
        data={data({ priority: { level: "HIGH", reason: null } })}
        compact={false}
      />,
    );
    expect(screen.getByText("Lemma: Summenformel")).toBeDefined();
    expect(screen.getByText("Verifiziert", BADGE)).toBeDefined();
    expect(document.querySelector(".status-icon")).not.toBeNull();
    for (const term of ["Methode", "Offene Teilziele", "Priorität", "Agent"])
      expect(screen.getByText(term)).toBeDefined();
    expect(screen.getByText("Geändert")).toBeDefined();
    expect(screen.queryByText(/Schätzung/)).toBeNull();
  });

  const ESTIMATE = {
    value: 0.4,
    estimator: "fake-model",
    basis: "MODEL_ESTIMATE",
  } as const;

  it("marks the solvability as an estimate with its source", () => {
    render(
      <ProofNodeCard data={data({ estimate: ESTIMATE })} compact={false} />,
    );
    expect(screen.getByText("Lösbarkeit (Schätzung)")).toBeDefined();
    expect(screen.getByText(/ca\. 40 %/)).toBeDefined();
    expect(screen.getByText("(Modell: fake-model)")).toBeDefined();
  });

  it("takes priority and estimate from events into the graph", () => {
    const events = [
      ...reference(),
      event("branch.prioritized", {
        branch_id: "D",
        old_priority: "NORMAL",
        new_priority: "HIGH",
        reason: "promising",
      }),
      event("proof.node.assessed", {
        proof_node_id: "D",
        estimated_solvability: 0.2,
        estimator: "goal_size",
        basis: "HEURISTIC",
      }),
      event("proof.node.assessed", {
        proof_node_id: "D",
        estimated_solvability: 0.7,
        estimator: "fake-model",
        basis: "MODEL_ESTIMATE",
      }),
      // Ignored: unknown node, value out of range, missing estimator.
      event("proof.node.assessed", {
        proof_node_id: "nope",
        estimated_solvability: 0.5,
        estimator: "x",
        basis: "HEURISTIC",
      }),
      event("proof.node.assessed", {
        proof_node_id: "P",
        estimated_solvability: 1.5,
        estimator: "x",
        basis: "HEURISTIC",
      }),
      event("proof.node.assessed", {
        proof_node_id: "P",
        estimated_solvability: 0.5,
        basis: "HEURISTIC",
      }),
    ];
    const byId = new Map(
      toFlow(buildProofGraph(events), new Map()).nodes.map((n) => [
        n.id,
        n.data,
      ]),
    );
    expect(byId.get("D")?.priority).toEqual({
      level: "HIGH",
      reason: "promising",
    });
    expect(byId.get("D")?.estimate).toEqual({
      value: 0.7,
      estimator: "fake-model",
      basis: "MODEL_ESTIMATE",
    });
    expect(byId.get("P")?.priority).toBeNull();
    expect(byId.get("P")?.estimate).toBeNull();
    // The estimate changes no status.
    expect(byId.get("D")?.status).toBeNull();
    render(<ProofGraphView events={events} />);
    expect(screen.getByText("hoch")).toBeDefined();
    expect(screen.getByText("(Modell: fake-model)")).toBeDefined();
  });

  it("shows only title, kind and status when zoomed out", () => {
    render(<ProofNodeCard data={data({ estimate: ESTIMATE })} compact />);
    expect(screen.getByText("Ziel")).toBeDefined();
    expect(screen.getByText("Verifiziert", BADGE)).toBeDefined();
    expect(screen.queryByText("Methode")).toBeNull();
    expect(screen.queryByText(/Schätzung/)).toBeNull();
  });

  it("warns when the server reports VERIFIED without a result", () => {
    render(
      <ProofNodeCard
        data={data({ status: { status: "WAITING", unproven: true } })}
        compact={false}
      />,
    );
    expect(screen.queryByText("Verifiziert")).toBeNull();
    expect(screen.getByRole("note").textContent).toContain("ohne Prüfnachweis");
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
    expect(items.map((li) => li.dataset["kind"])).toEqual([
      ...EDGE_KINDS,
      "SUMMARY",
    ]);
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
    expect(screen.getAllByText("Gegenbeispiel").length).toBe(2);
  });

  it("says so when the graph is empty", () => {
    render(<ProofGraphView events={[]} />);
    expect(
      screen.getByText("Noch keine Knoten im Beweisgraphen."),
    ).toBeDefined();
  });

  it("loads the events and node status from the server", async () => {
    const events = reference();
    const fetchFn: typeof fetch = async (input) => {
      if (String(input).endsWith("/proof-graph"))
        return new Response(
          JSON.stringify(server({ P: "VERIFIED" }, { P: "vr-1" })),
        );
      const after = Number(
        new URL(String(input), "http://x").searchParams.get("after"),
      );
      return new Response(
        JSON.stringify(events.filter((e) => e.sequence > after)),
      );
    };
    render(<ProofGraph runId={RUN} fetchFn={fetchFn} />);
    expect(await screen.findByText("Haupttheorem")).toBeDefined();
    expect(screen.getByText("Verifiziert", BADGE)).toBeDefined();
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

describe("graph deltas", () => {
  const events = fixture.events as EventEnvelope[];
  const runId = events[0]!.run_id;
  const empty = (): ProofGraphResponse => ({
    run_id: runId,
    sequence: 0,
    graph: { attempts: {}, nodes: {}, steps: {} },
  });

  it("reach the graph of GET /runs/{id}/proof-graph", () => {
    // The fixture graph is what the server projection builds (tests/test_proof_graph_fixture.py).
    const graph = events.reduce(applyGraphDelta, empty());
    // Like the server test, compare nodes and steps: attempts come only from the snapshot.
    expect({ nodes: graph.graph.nodes, steps: graph.graph.steps }).toEqual(
      fixture.graph,
    );
    expect(graph.sequence).toBe(events.length);
  });

  it("ignore repeated events and events of other runs", () => {
    const graph = events.reduce(applyGraphDelta, empty());
    expect(applyGraphDelta(graph, events[3]!)).toBe(graph);
    expect(
      applyGraphDelta(graph, { ...events[3]!, run_id: "other", sequence: 99 }),
    ).toBe(graph);
  });

  function stream(...messages: EventEnvelope[]): Response {
    return new Response(
      messages
        .map(
          (e) =>
            `id: ${e.sequence}\nevent: ${e.type}\ndata: ${JSON.stringify(e)}\n\n`,
        )
        .join(""),
    );
  }

  function server(upTo: number, live: EventEnvelope[]) {
    const calls = { graph: 0, events: 0 };
    let streamed = false;
    const fetchFn: typeof fetch = async (input) => {
      const url = new URL(String(input), "http://x");
      if (url.pathname.endsWith("/proof-graph")) {
        calls.graph += 1;
        const known = calls.graph === 1 ? upTo : events.length;
        return new Response(
          JSON.stringify(
            events.slice(0, known).reduce(applyGraphDelta, empty()),
          ),
        );
      }
      if (url.pathname.endsWith("/stream")) {
        if (streamed) return new Promise<Response>(() => {});
        streamed = true;
        return stream(...live);
      }
      calls.events += 1;
      const after = Number(url.searchParams.get("after"));
      const known = calls.events === 1 ? upTo : events.length;
      return new Response(
        JSON.stringify(
          events.slice(0, known).filter((e) => e.sequence > after),
        ),
      );
    };
    return { fetchFn, calls };
  }

  it("update the node of a verified step without reloading", async () => {
    const verified = events.findIndex((e) => e.type === "proof.step.verified");
    const { fetchFn, calls } = server(verified, [events[verified]!]);
    render(<ProofGraph runId={runId} fetchFn={fetchFn} retryMs={60_000} />);
    expect(await screen.findByText("Verifiziert", BADGE)).toBeDefined();
    expect(screen.getByText("Induktionsanfang")).toBeDefined();
    expect(calls.graph).toBe(1);
  });

  it("reload after a skipped sequence", async () => {
    const verified = events.findIndex((e) => e.type === "proof.step.verified");
    const { fetchFn, calls } = server(verified - 1, [events[verified]!]);
    render(<ProofGraph runId={runId} fetchFn={fetchFn} retryMs={60_000} />);
    expect(await screen.findByText("Verifiziert", BADGE)).toBeDefined();
    expect(calls.graph).toBe(2);
  });
});

describe("high event rate (F-16.12)", () => {
  const TOTAL = 1000;
  const GOALS = 20;
  /** The first event creates the root; then 1000 events arrive, 20 of them add a goal. */
  function burst(): EventEnvelope[] {
    sequence = 0;
    const events = [
      event("proof.goal.created", { proof_node_id: "g0", goal: "Wurzel" }),
    ];
    for (let i = 1; i <= TOTAL; i += 1)
      events.push(
        i % (TOTAL / GOALS) === 0
          ? event("proof.goal.created", {
              proof_node_id: `g${i}`,
              goal: `Ziel ${i}`,
            })
          : event("agent.heartbeat", { n: i }),
      );
    return events;
  }

  /**
   * The server knows the root; the stream then delivers one event per macrotask, so the view can
   * draw between two events. That is faster than 1000 events a second (a timer would not do: on
   * Windows it ticks at about 15 ms).
   */
  function serve(events: readonly EventEnvelope[]) {
    const emptyGraph = (): ProofGraphResponse => ({
      run_id: RUN,
      sequence: 0,
      graph: { attempts: {}, nodes: {}, steps: {} },
    });
    const encoder = new TextEncoder();
    // The first load of the graph and of the events knows the root only; a reload knows all.
    const loads = { graph: 0, events: 0 };
    const fetchFn: typeof fetch = async (input) => {
      const url = new URL(String(input), "http://x");
      if (url.pathname.endsWith("/proof-graph")) {
        loads.graph += 1;
        const known = loads.graph === 1 ? 1 : events.length;
        return new Response(
          JSON.stringify(
            events.slice(0, known).reduce(applyGraphDelta, emptyGraph()),
          ),
        );
      }
      if (url.pathname.endsWith("/stream")) {
        let next = 1;
        return new Response(
          new ReadableStream<Uint8Array>({
            async pull(controller) {
              const e = events[next];
              if (e === undefined) return controller.close();
              next += 1;
              await new Promise((resolve) => setImmediate(resolve));
              controller.enqueue(
                encoder.encode(
                  `id: ${e.sequence}\nevent: ${e.type}\ndata: ${JSON.stringify(e)}\n\n`,
                ),
              );
            },
          }),
        );
      }
      loads.events += 1;
      const known = loads.events === 1 ? 1 : events.length;
      const after = Number(url.searchParams.get("after"));
      return new Response(
        JSON.stringify(
          events.slice(0, known).filter((e) => e.sequence > after),
        ),
      );
    };
    return fetchFn;
  }

  it("redraws a few times a second for 1000 events a second and keeps every event", async () => {
    const events = burst();
    let commits = 0;
    render(
      <Profiler
        id="graph"
        onRender={(_id, phase) => {
          if (phase === "update") commits += 1;
        }}
      >
        <ProofGraph runId={RUN} fetchFn={serve(events)} retryMs={60_000} />
      </Profiler>,
    );
    await screen.findByText("Wurzel");
    const start = performance.now();
    await screen.findByText(`Ziel ${TOTAL}`, {}, { timeout: 10_000 });
    const seconds = (performance.now() - start) / 1000;
    // No goal got lost on the way: the originals stay complete, only the drawing is aggregated.
    for (let i = 1; i < GOALS; i += 1)
      expect(screen.getByText(`Ziel ${i * (TOTAL / GOALS)}`)).toBeDefined();
    // At most four batches a second, the first one at once, and each may be followed by one
    // commit of the view measuring its nodes. Without batching this would be about 1000.
    const batches = 1 + Math.ceil(seconds * 4);
    expect(commits).toBeGreaterThan(0);
    expect(commits).toBeLessThanOrEqual(2 * batches + 2);
  });
});

describe("collapse, focus and layout", () => {
  const nodeOf = (title: string) =>
    screen.getByText(title).closest(".react-flow__node") as HTMLElement;

  it("lays out the tree without overlap, each node one row below its parent", () => {
    const model = buildProofGraph(reference());
    const placed = hierarchicalLayout(model.nodes);
    expect(placed.size).toBe(model.nodes.length);
    const cells = new Set([...placed.values()].map((p) => `${p.x}/${p.y}`));
    expect(cells.size).toBe(placed.size);
    for (const node of model.nodes) {
      if (node.parent === null) continue;
      expect(placed.get(node.id)!.y).toBe(placed.get(node.parent)!.y + ROW);
    }
    const sameRow = [...placed.values()].map((p) => p);
    for (const a of sameRow)
      for (const b of sameRow)
        if (a !== b && a.y === b.y)
          expect(Math.abs(a.x - b.x)).toBeGreaterThanOrEqual(COLUMN / 2);
  });

  it("hides a collapsed subtree with its edges and reports count and aggregated status", () => {
    const status = goalStatus(
      server(
        { P: "RUNNING", D: "VERIFIED", E: "VERIFIED", F: "FAILED" },
        {
          D: "vr",
          E: "vr",
        },
      ),
    );
    const model = buildProofGraph(reference());
    const { nodes, edges } = toFlow(model, status, {
      collapsed: new Set(["B"]),
    });
    const ids = nodes.map((n) => n.id);
    expect(ids).not.toContain("E");
    expect(ids).not.toContain("F");
    expect(edges.some((e) => [e.source, e.target].includes("F"))).toBe(false);
    const b = nodes.find((n) => n.id === "B")!.data.hidden;
    expect(b).toEqual({
      count: 2,
      status: "FAILED",
      byStatus: { VERIFIED: 1, FAILED: 1 },
    });
    const a = toFlow(model, status, { collapsed: new Set(["A"]) }).nodes.find(
      (n) => n.id === "A",
    )!.data.hidden;
    expect(a?.status).toBe("VERIFIED");
  });

  it("never aggregates an unproven VERIFIED as verified", () => {
    const status = goalStatus(server({ D: "VERIFIED" }));
    const { nodes } = toFlow(buildProofGraph(reference()), status, {
      collapsed: new Set(["A"]),
    });
    expect(nodes.find((n) => n.id === "A")!.data.hidden?.status).toBe(
      "WAITING",
    );
  });

  it("collapses and expands from the node", () => {
    render(<ProofGraphView events={reference()} />);
    const node = nodeOf("Induktionsbeweis");
    fireEvent.click(within(node).getByText("Einklappen"));
    expect(screen.queryByText("Induktionsschritt")).toBeNull();
    expect(
      within(nodeOf("Induktionsbeweis")).getByText("2 verborgen"),
    ).toBeDefined();
    fireEvent.click(within(nodeOf("Induktionsbeweis")).getByText("Ausklappen"));
    expect(screen.getByText("Induktionsschritt")).toBeDefined();
  });

  it("focuses the subgraph of a double-clicked node and returns to the whole graph", () => {
    render(<ProofGraphView events={reference()} />);
    fireEvent.doubleClick(nodeOf("Induktionsbeweis"));
    expect(screen.queryByText("Haupttheorem")).toBeNull();
    expect(screen.getByText("Induktionsanfang")).toBeDefined();
    fireEvent.click(
      screen.getByRole("button", { name: "Ganzen Graphen zeigen" }),
    );
    expect(screen.getByText("Haupttheorem")).toBeDefined();
  });
});

describe("selection", () => {
  it("marks the node selected in another view", () => {
    const { nodes } = toFlow(buildProofGraph(reference()), new Map(), {
      selected: "D",
    });
    expect(nodes.filter((n) => n.selected).map((n) => n.id)).toEqual(["D"]);
  });

  it("marks a laid-out flow like toFlow does, without laying it out again", () => {
    const model = buildProofGraph(reference());
    const flow = toFlow(model);
    const marked = markSelected(flow, "D");
    expect(marked).toEqual(toFlow(model, new Map(), { selected: "D" }));
    // Only the node whose mark changes is created anew; the others and the edges are reused.
    const changed = marked.nodes.filter((n, i) => n !== flow.nodes[i]);
    expect(changed.map((n) => n.id)).toEqual(["D"]);
    expect(marked.edges).toBe(flow.edges);
  });

  it("moves the mark to another node and clears it", () => {
    const flow = markSelected(toFlow(buildProofGraph(reference())), "D");
    const moved = markSelected(flow, "F");
    expect(moved.nodes.filter((n) => n.selected).map((n) => n.id)).toEqual([
      "F",
    ]);
    expect(
      markSelected(moved, null).nodes.filter((n) => n.selected),
    ).toHaveLength(0);
  });

  it("returns the same flow when the selection does not change", () => {
    const flow = markSelected(toFlow(buildProofGraph(reference())), "D");
    expect(markSelected(flow, "D")).toBe(flow);
    const unselected = toFlow(buildProofGraph(reference()));
    expect(markSelected(unselected, null)).toBe(unselected);
    // A node that is not in the flow, for example inside a collapsed subtree, marks nothing.
    expect(markSelected(unselected, "nowhere")).toBe(unselected);
  });

  it("selects a node on click and clears the selection on the pane", () => {
    const picked: (string | null)[] = [];
    const { rerender } = render(
      <ProofGraphView
        events={reference()}
        onSelectNode={(id) => picked.push(id)}
      />,
    );
    fireEvent.click(
      screen.getByText("Induktionsschritt").closest(".react-flow__node")!,
    );
    expect(picked).toEqual(["F"]);
    rerender(
      <ProofGraphView
        events={reference()}
        selectedNodeId="F"
        onSelectNode={(id) => picked.push(id)}
      />,
    );
    expect(
      screen
        .getByText("Induktionsschritt")
        .closest(".react-flow__node")!
        .classList.contains("selected"),
    ).toBe(true);
    fireEvent.click(document.querySelector(".react-flow__pane")!);
    expect(picked).toEqual(["F", null]);
  });
});

describe("graph filter", () => {
  const node = (
    id: string,
    kind: GraphNode["kind"],
    parent: string | null,
    over: Partial<GraphNode> = {},
  ): GraphNode => ({
    id,
    kind,
    label: id,
    parent,
    method: "induction",
    agent: "prover",
    updatedAt: "2026-11-29T12:00:00Z",
    ...over,
  });
  /** Chain P -> A -> D -> G -> H with a cross edge H -> D. */
  const chain: ProofGraphModel = {
    nodes: [
      node("P", "GOAL", null, { method: null, agent: "planner" }),
      node("A", "EXPANSION", "P"),
      node("D", "GOAL", "A", { agent: "other" }),
      node("G", "EXPANSION", "D", { updatedAt: "2026-11-29T15:00:00Z" }),
      node("H", "GOAL", "G"),
    ],
    edges: [
      { id: "OR:P->A", kind: "OR", source: "P", target: "A" },
      { id: "AND:A->D", kind: "AND", source: "A", target: "D" },
      { id: "OR:D->G", kind: "OR", source: "D", target: "G" },
      { id: "AND:G->H", kind: "AND", source: "G", target: "H" },
      { id: "DEPENDS_ON:H->D", kind: "DEPENDS_ON", source: "H", target: "D" },
    ],
  };

  it("hides filtered nodes and summarises the paths through them", () => {
    const { nodes, edges } = toFlow(chain, new Map(), {
      filter: { agent: "prover" },
    });
    expect(nodes.map((n) => n.id)).toEqual(["A", "G", "H"]);
    expect(edges.map((e) => e.id).sort()).toEqual(["AND:G->H", "SUMMARY:A->G"]);
    const summary = edges.find((e) => e.id === "SUMMARY:A->G")!;
    expect(summary.label).toBe("zusammengefasst (1)");
    expect(summary.style?.strokeDasharray).toBeDefined();
    const y = new Map(nodes.map((n) => [n.id, n.position.y]));
    expect(y.get("G")).toBeGreaterThan(y.get("A")!);
  });

  it("filters by method, status, verification grade and time window", () => {
    const status = new Map([
      ["P", { status: "RUNNING" as const, unproven: false }],
      ["D", { status: "FAILED" as const, unproven: false }],
    ]);
    const grades = verificationGrades({
      run_id: RUN,
      sequence: 1,
      graph: {
        attempts: {},
        nodes: {},
        steps: {
          s1: {
            accepted: false,
            attempt_id: "a",
            tactic: "t",
            proof_node_id: "D",
            verification: "REJECTED",
          },
          s2: {
            accepted: false,
            attempt_id: "a",
            tactic: "t",
            proof_node_id: "H",
            verification: "VERIFIED",
            verification_result_id: "vr",
          },
          s3: {
            accepted: false,
            attempt_id: "a",
            tactic: "t",
            proof_node_id: "H",
            verification: "OPEN",
          },
        },
      },
    });
    expect([...grades]).toEqual([
      ["D", "REJECTED"],
      ["H", "VERIFIED"],
    ]);
    const ids = (filter: Parameters<typeof passesFilter>[1]) =>
      chain.nodes
        .filter((n) => passesFilter(n, filter, status, grades))
        .map((n) => n.id);
    expect(ids({ method: "induction" })).toEqual(["A", "D", "G", "H"]);
    expect(ids({ status: "FAILED" })).toEqual(["A", "D", "G"]);
    expect(ids({ status: "WAITING" })).toEqual(["A", "G", "H"]);
    expect(ids({ grade: "VERIFIED" })).toEqual(["A", "G", "H"]);
    expect(ids({ grade: "NONE" })).toEqual(["P", "A", "G"]);
    expect(ids({ from: "2026-11-29T14:00:00Z" })).toEqual(["G"]);
    expect(ids({ to: "2026-11-29T14:00:00Z" })).toEqual(["P", "A", "D", "H"]);
  });

  it("counts an unproven VERIFIED step as open, not as verified", () => {
    const grades = verificationGrades({
      run_id: RUN,
      sequence: 1,
      graph: {
        attempts: {},
        nodes: {},
        steps: {
          s: {
            accepted: false,
            attempt_id: "a",
            tactic: "t",
            proof_node_id: "D",
            verification: "VERIFIED",
          },
        },
      },
    });
    expect(grades.get("D")).toBe("OPEN");
  });

  it("applies the filter chosen in the bar", () => {
    render(<ProofGraphView events={reference()} />);
    expect(screen.getByText("Haupttheorem")).toBeDefined();
    fireEvent.change(screen.getByLabelText("Methode"), {
      target: { value: "strategy" },
    });
    expect(screen.queryByText("Haupttheorem")).toBeNull();
    expect(screen.getByText("Induktionsbeweis")).toBeDefined();
    fireEvent.change(screen.getByLabelText("Methode"), {
      target: { value: "" },
    });
    expect(screen.getByText("Haupttheorem")).toBeDefined();
  });
});

describe("waiting branches (F-20.17)", () => {
  const escalate = (node: string) =>
    event("human.escalation.requested", {
      escalation_id: "esc-1",
      proof_node_id: node,
      agent_id: "a1",
      execution_id: "x",
      reason_code: "AMBIGUOUS_FORMALIZATION",
      reason: "unclear",
    });

  it("marks the escalated node and its descendants only", () => {
    const model = buildProofGraph(reference());
    const waiting = waitingNodes(model, ["B"]);
    const { nodes } = toFlow(model, new Map(), { waiting });
    const marked = nodes.filter((n) => n.data.waiting).map((n) => n.id);
    expect(marked).toContain("B");
    expect(marked).toContain("E");
    expect(marked).not.toContain("P");
    expect(marked).not.toContain("A");
    expect(marked).not.toContain("D");
  });

  it("removes the mark after human.escalation.resolved", () => {
    const evs = [...reference(), escalate("E")];
    const { rerender } = render(<ProofGraphView events={evs} />);
    expect(screen.getAllByText("Wartet auf Antwort")).toHaveLength(1);
    rerender(
      <ProofGraphView
        events={[
          ...evs,
          event("human.escalation.resolved", {
            escalation_id: "esc-1",
            proof_node_id: "E",
            resolution: "natural",
          }),
        ]}
      />,
    );
    expect(screen.queryByText("Wartet auf Antwort")).toBeNull();
  });
});

describe("layouts by method, time and dependency (F-16.11)", () => {
  /** Reference graph whose nodes were touched at distinct times, newest first in event order. */
  function timed() {
    const events = reference().map((e, i, all) => ({
      ...e,
      timestamp: new Date(
        Date.UTC(2026, 10, 29, 12, all.length - i),
      ).toISOString(),
    }));
    return buildProofGraph(events);
  }
  const cells = (placed: Map<string, { x: number; y: number }>) =>
    new Set([...placed.values()].map((p) => `${p.x}/${p.y}`)).size;

  it("places every node in its own cell in every layout", () => {
    const model = timed();
    for (const { id } of LAYOUTS) {
      const placed = layoutNodes(id, model.nodes, model.edges);
      expect(placed.size, id).toBe(model.nodes.length);
      expect(cells(placed), id).toBe(model.nodes.length);
    }
  });

  it("groups nodes by method into columns", () => {
    const model = timed();
    const placed = layoutNodes("method", model.nodes, model.edges);
    const columnOf = new Map<string, Set<number>>();
    for (const node of model.nodes) {
      const key = node.method ?? NO_METHOD;
      columnOf.set(
        key,
        (columnOf.get(key) ?? new Set()).add(placed.get(node.id)!.x),
      );
    }
    const columns = [...columnOf.values()];
    for (const xs of columns) expect(xs.size).toBe(1);
    expect(new Set(columns.map((xs) => [...xs][0])).size).toBe(columns.length);
  });

  it("orders nodes by their last update from left to right", () => {
    const model = timed();
    const placed = layoutNodes("time", model.nodes, model.edges);
    const byX = [...model.nodes].sort(
      (a, b) => placed.get(a.id)!.x - placed.get(b.id)!.x,
    );
    const times = byX.map((n) => Date.parse(n.updatedAt));
    expect(times).toEqual([...times].sort((a, b) => a - b));
  });

  it("puts prerequisites above the nodes that need them", () => {
    const model = timed();
    const placed = layoutNodes("dependency", model.nodes, model.edges);
    const y = (id: string) => placed.get(id)!.y;
    // F depends on D, E reuses D; B needs E and F; P needs its expansions.
    expect(y("D")).toBeLessThan(y("F"));
    expect(y("D")).toBeLessThan(y("E"));
    expect(y("F")).toBeLessThan(y("B"));
    expect(y("B")).toBeLessThan(y("P"));
    expect(y("A")).toBeLessThan(y("P"));
  });

  it("survives a dependency cycle", () => {
    const model = timed();
    const edges = [
      ...model.edges,
      { id: "c", kind: "DEPENDS_ON" as const, source: "D", target: "F" },
    ];
    const placed = layoutNodes("dependency", model.nodes, edges);
    expect(cells(placed)).toBe(model.nodes.length);
  });

  it("keeps collapse and focus in every layout", () => {
    const model = timed();
    for (const { id } of LAYOUTS) {
      const collapsed = toFlow(model, new Map(), {
        layout: id,
        collapsed: new Set(["B"]),
      }).nodes.map((n) => n.id);
      expect(collapsed, id).not.toContain("E");
      expect(collapsed, id).toContain("B");
      const focused = toFlow(model, new Map(), { layout: id, focus: "B" });
      expect(focused.nodes.map((n) => n.id).sort(), id).toEqual([
        "B",
        "E",
        "F",
      ]);
      const spots = new Set(
        focused.nodes.map((n) => `${n.position.x}/${n.position.y}`),
      );
      expect(spots.size, id).toBe(3);
    }
  });

  it("offers the layouts in the graph and keeps the nodes shown", () => {
    render(<ProofGraphView events={reference()} />);
    const select = screen.getByLabelText("Layout") as HTMLSelectElement;
    expect([...select.options].map((o) => o.textContent)).toEqual(
      LAYOUTS.map((l) => l.label),
    );
    for (const { id } of LAYOUTS) {
      fireEvent.change(select, { target: { value: id } });
      expect(select.value).toBe(id);
      expect(screen.getByText("Induktionsschritt")).toBeDefined();
    }
  });
});
