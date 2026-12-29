import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeAll, describe, expect, it } from "vitest";
import { App } from "./App";
import type {
  EventEnvelope,
  KnowledgeEdge,
  KnowledgeGraphResponse,
} from "./api";
import { edgeLook, toKnowledgeFlow } from "./knowledgeGraph";
import { NO_DOMAIN } from "./knowledgeExplore";
import { LOAD_HOOK_MS, loadViews } from "./testViews";

afterEach(cleanup);

beforeAll(() => {
  // React Flow measures its container; jsdom has no layout engine.
  globalThis.ResizeObserver ??= class {
    observe() {}
    unobserve() {}
    disconnect() {}
  } as unknown as typeof ResizeObserver;
});

const lemma = (id: string, name: string) => ({
  object_id: id,
  object_class: "Lemma" as const,
  name,
  content: {},
  source_id: "a1",
  proof_artifact_id: `sha256:${id}`,
  verification_status: "VERIFIED" as const,
  created_at: "2026-12-03T12:00:00Z",
  trust_level: "VERIFIED" as const,
  quarantined: false,
});

const provenance = (
  level: KnowledgeEdge["provenance"]["epistemic_level"],
): KnowledgeEdge["provenance"] => ({
  epistemic_level: level,
  conditions: [],
  library_references: [],
  source: { kind: "AGENT", identifier: "a1" },
  version_context: { toolchain: "lean4" },
});

const edge = (overrides: Partial<KnowledgeEdge> = {}): KnowledgeEdge => ({
  edge_id: "e1",
  relation: "DEPENDS_ON",
  from_object_id: "P",
  to_object_id: "Q",
  source_id: "a1",
  proof_artifact_id: "sha256:P",
  verification_status: "VERIFIED",
  provenance: provenance("FORMALLY_VERIFIED"),
  confidence: null,
  created_at: "2026-12-03T12:00:00Z",
  trust_level: "VERIFIED",
  quarantined: false,
  ...overrides,
});

const knowledge: KnowledgeGraphResponse = {
  objects: [lemma("P", "sum_odd_eq_sq"), lemma("Q", "odd_add_odd")],
  edges: [edge()],
  domains: { P: "number_theory" },
};

beforeAll(
  () => loadViews("#/active-runs?run=a1&tab=graph", "#/knowledge-graph"),
  LOAD_HOOK_MS,
);

describe("edge look", () => {
  it("draws verified edges solid and unlabelled by level", () => {
    const look = edgeLook(edge());
    expect(look).toEqual({ verified: true, label: "DEPENDS_ON" });
  });

  it("draws every edge below verified dashed with its level as label", () => {
    for (const weaker of [
      edge({ verification_status: "OPEN" }),
      edge({ provenance: provenance("CONJECTURED") }),
    ]) {
      const look = edgeLook(weaker);
      expect(look.verified).toBe(false);
      expect(look.dash).toBeDefined();
      expect(look.label).toContain("nicht verifiziert");
    }
    expect(
      edgeLook(edge({ provenance: provenance("NUMERICALLY_SUPPORTED") })).label,
    ).toContain("NUMERICALLY_SUPPORTED");
  });

  it("keeps similarity apart from formal relations, even when verified", () => {
    const look = edgeLook(edge({ relation: "SIMILAR_TO", confidence: 0.8 }));
    expect(look.verified).toBe(false);
    expect(look.dash).toBeDefined();
    expect(look.label).toContain("Ähnlichkeit");
  });

  it("places a lemma right of the lemmas it depends on", () => {
    const flow = toKnowledgeFlow(knowledge, "Q");
    const at = Object.fromEntries(flow.nodes.map((n) => [n.id, n]));
    expect(at["P"]!.position.x).toBeGreaterThan(at["Q"]!.position.x);
    expect(at["Q"]!.selected).toBe(true);
    expect(flow.edges[0]!.style).toEqual({});
  });
});

const goal = (sequence: number, id: string, text: string): EventEnvelope => ({
  event_id: `e${sequence}`,
  sequence,
  timestamp: "2026-12-03T12:00:00Z",
  type: "proof.goal.created",
  schema_version: 1,
  run_id: "a1",
  trace_id: "t",
  payload: { proof_node_id: id, goal: text },
});

const metrics = {
  agents_active: 0,
  agents_completed: 0,
  proof_attempts: 0,
  search_branches: 0,
  verified_lemmas: 2,
  verified_proofs: 0,
  open_obligations: 0,
  tokens_used: 0,
  attempts_without_token_count: 0,
};

/** One run whose goal nodes are lemmas of `graph`. */
const backendWith =
  (graph: KnowledgeGraphResponse): typeof fetch =>
  async (input) => {
    const url = String(input);
    const events = [goal(1, "P", "Haupttheorem"), goal(2, "Q", "Nebensatz")];
    const body = url.endsWith("/knowledge-graph")
      ? graph
      : url.endsWith("/premises")
        ? { object_id: "P", availability: "NOT_CONFIGURED", premises: [] }
        : url.endsWith("/reuse")
          ? { object_id: "P", problems: [] }
          : url.endsWith("/runs")
            ? {
                runs: [
                  {
                    run_id: "a1",
                    title: "a1",
                    status: "FAILED",
                    last_sequence: 2,
                  },
                ],
              }
            : url.includes("/events")
              ? url.includes("after=0")
                ? events
                : []
              : url.endsWith("/proof-graph")
                ? { run_id: "a1", sequence: 2, graph: { nodes: {}, steps: {} } }
                : url.includes("/stream")
                  ? null
                  : {
                      run_id: "a1",
                      status: "FAILED",
                      last_sequence: 2,
                      state_version: 0,
                      metrics: { model_calls_used: 0, runtime_seconds_used: 0 },
                      run_metrics: metrics,
                      created: null,
                      remaining: null,
                    };
    return body === null
      ? new Response(null, { status: 503 })
      : new Response(JSON.stringify(body));
  };

const backend = backendWith(knowledge);

describe("knowledge graph page", () => {
  it("finds a verified lemma from the proof graph and back", async () => {
    render(<App fetchFn={backend} />);
    fireEvent.click(await screen.findByRole("button", { name: "a1" }));
    fireEvent.click(screen.getByRole("tab", { name: "Beweisgraph" }));
    fireEvent.click(
      (await screen.findByText("Nebensatz")).closest(".react-flow__node")!,
    );

    // Proof graph → knowledge graph: the selected node is the lemma with the same ID.
    // Leaving from another tab proves that the way back opens the graph.
    fireEvent.click(screen.getByRole("tab", { name: "Überblick" }));
    fireEvent.click(
      await screen.findByRole("button", { name: "Im Wissensgraph zeigen" }),
    );
    const detail = await screen.findByTestId("knowledge-detail");
    expect(detail.textContent).toContain("Lemma: odd_add_odd");
    expect(detail.textContent).toContain("Verifiziert");
    expect(detail.textContent).toContain("Fachgebiet: nicht erfasst");

    // Knowledge graph → proof graph: another lemma opens its run and node.
    fireEvent.click(
      screen.getByRole("button", { name: "Lemma: sum_odd_eq_sq" }),
    );
    expect(screen.getByTestId("knowledge-detail").textContent).toContain(
      "Fachgebiet: number_theory",
    );
    fireEvent.click(
      screen.getByRole("button", { name: "Im Proof Graph öffnen" }),
    );
    const node = (await screen.findByText("Haupttheorem")).closest(
      ".react-flow__node",
    )!;
    await waitFor(() => expect(node.classList.contains("selected")).toBe(true));
    expect(
      screen
        .getByRole("button", { name: "Active Runs" })
        .getAttribute("aria-current"),
    ).toBe("page");
  });

  it("filters the objects by domain", async () => {
    render(<App fetchFn={backend} />);
    fireEvent.click(screen.getByRole("button", { name: "Knowledge Graph" }));
    const select = await screen.findByLabelText("Fachgebiet");
    const listed = () =>
      [
        ...screen
          .getByRole("list", { name: "Wissensobjekte" })
          .querySelectorAll("button"),
      ].map((b) => b.textContent);

    fireEvent.change(select, { target: { value: "number_theory" } });
    expect(listed()).toEqual(["Lemma: sum_odd_eq_sq"]);
    fireEvent.change(select, { target: { value: NO_DOMAIN } });
    expect(listed()).toEqual(["Lemma: odd_add_odd"]);
  });

  it("says when the selected node is not in the knowledge graph", async () => {
    const onlyP = {
      objects: [knowledge.objects[0]!],
      edges: [],
      domains: {},
    };
    render(<App fetchFn={backendWith(onlyP)} />);
    fireEvent.click(await screen.findByRole("button", { name: "a1" }));
    fireEvent.click(screen.getByRole("tab", { name: "Beweisgraph" }));
    fireEvent.click(
      (await screen.findByText("Nebensatz")).closest(".react-flow__node")!,
    );
    fireEvent.click(
      await screen.findByRole("button", { name: "Im Wissensgraph zeigen" }),
    );
    expect(await screen.findByTestId("knowledge-missing")).toBeTruthy();
    expect(screen.queryByTestId("knowledge-detail")).toBeNull();
  });

  it("shows the API error", async () => {
    const down: typeof fetch = async () =>
      new Response(JSON.stringify({ error: "UNAVAILABLE", message: "down" }), {
        status: 503,
      });
    render(<App fetchFn={down} />);
    fireEvent.click(screen.getByRole("button", { name: "Knowledge Graph" }));
    await waitFor(() =>
      expect(screen.getAllByRole("alert").map((a) => a.textContent)).toContain(
        "Dienst nicht verfügbar: down",
      ),
    );
  });
});
