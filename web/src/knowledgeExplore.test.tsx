import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { useState } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type {
  KnowledgeEdge,
  KnowledgeGraphResponse,
  KnowledgeObject,
} from "./api";
import {
  KnowledgeExplorer,
  KnowledgeFilterBar,
} from "./components/KnowledgeExplorer";
import { ObjectReuse } from "./components/ObjectReuse";
import { PossiblePremises } from "./components/PossiblePremises";
import {
  dependencyChain,
  domainNames,
  filterGraph,
  hypothesesOf,
  NO_DOMAIN,
  NO_FILTER,
  related,
  usedPremises,
  type GraphFilter,
} from "./knowledgeExplore";
import { edgeLook, toKnowledgeFlow } from "./knowledgeGraph";

afterEach(cleanup);

const object = (
  id: string,
  object_class: KnowledgeObject["object_class"],
  overrides: Partial<KnowledgeObject> = {},
): KnowledgeObject => ({
  object_id: id,
  object_class,
  name: id.toLowerCase(),
  content: {},
  source_id: "s",
  proof_artifact_id: null,
  verification_status: "VERIFIED",
  created_at: "2026-12-03T12:00:00Z",
  trust_level: "VERIFIED",
  quarantined: false,
  ...overrides,
});

let n = 0;
const edge = (
  from: string,
  relation: KnowledgeEdge["relation"],
  to: string,
  overrides: { level?: string; kind?: string; at?: string } = {},
): KnowledgeEdge => {
  n += 1;
  const verified =
    (overrides.level ?? "FORMALLY_VERIFIED") === "FORMALLY_VERIFIED";
  return {
    edge_id: `e${n}`,
    relation,
    from_object_id: from,
    to_object_id: to,
    source_id: "s",
    proof_artifact_id: null,
    verification_status: verified ? "VERIFIED" : "OPEN",
    provenance: {
      epistemic_level: overrides.level ?? "FORMALLY_VERIFIED",
      conditions: [],
      library_references: [],
      source: { kind: overrides.kind ?? "VERIFIER", identifier: "x" },
      version_context: { toolchain: "lean4" },
    },
    confidence: null,
    created_at: overrides.at ?? "2026-12-03T12:00:00Z",
    trust_level: verified ? "VERIFIED" : "OPEN",
    quarantined: !verified,
  } as unknown as KnowledgeEdge;
};

// T depends on L1 and L2; L1 depends on D (definition); L2 on L3, which has no dependency.
// T uses theorem M. G generalizes T. T has two proofs. A guess links T to H (hypothesis).
const graph: KnowledgeGraphResponse = {
  objects: [
    object("T", "Theorem"),
    object("L1", "Lemma"),
    object("L2", "Lemma"),
    object("L3", "Lemma", { created_at: "2026-11-01T00:00:00Z" }),
    object("D", "Definition"),
    object("M", "Theorem"),
    object("G", "Theorem"),
    object("P1", "Proof"),
    object("P2", "Proof"),
    object("H", "Lemma", { verification_status: "OPEN" }),
  ],
  edges: [
    edge("T", "DEPENDS_ON", "L1"),
    edge("T", "DEPENDS_ON", "L2"),
    edge("L1", "DEPENDS_ON", "D"),
    edge("L2", "USES_THEOREM", "L3", { level: "NUMERICALLY_SUPPORTED" }),
    edge("T", "USES_THEOREM", "M"),
    edge("G", "GENERALIZES", "T"),
    edge("T", "PROVEN_BY", "P1"),
    edge("T", "PROVEN_BY", "P2"),
    edge("T", "IMPLIES", "H", { level: "MODEL_PROPOSED", kind: "AGENT" }),
    edge("T", "SIMILAR_TO", "M", { level: "MODEL_PROPOSED", kind: "AGENT" }),
  ],
  domains: { T: "number_theory", L1: "number_theory", D: "algebra" },
};

describe("dependencyChain", () => {
  it("follows the dependencies down to definitions and names open ends", () => {
    const chain = dependencyChain(graph, "T")!;
    expect(chain.steps.map((s) => [s.object.object_id, s.depth])).toEqual([
      ["T", 0],
      ["L1", 1],
      ["L2", 1],
      ["M", 1],
      ["D", 2],
      ["L3", 2],
    ]);
    expect(chain.openEnds.map((o) => o.object_id)).toEqual(["M", "L3"]);
    expect(chain.verified).toBe(false);
  });

  it("is verified when every edge of the chain is", () => {
    expect(dependencyChain(graph, "L1")!.verified).toBe(true);
  });

  it("stops at a cycle and returns null for an unknown object", () => {
    const cyclic: KnowledgeGraphResponse = {
      objects: [object("A", "Lemma"), object("B", "Lemma")],
      edges: [edge("A", "DEPENDS_ON", "B"), edge("B", "DEPENDS_ON", "A")],
      domains: {},
    };
    expect(dependencyChain(cyclic, "A")!.steps).toHaveLength(2);
    expect(dependencyChain(graph, "nope")).toBeNull();
  });
});

describe("neighbours", () => {
  it("lists the theorems an object uses", () => {
    expect(usedPremises(graph, "T").map((p) => p.object.object_id)).toEqual([
      "M",
    ]);
  });

  it("finds generalisations, special cases and derivations", () => {
    expect(
      related(graph, "T").generalizations.map((x) => x.object.object_id),
    ).toEqual(["G"]);
    expect(
      related(graph, "G").specialCases.map((x) => x.object.object_id),
    ).toEqual(["T"]);
    expect(
      related(graph, "T").derivations.map((x) => x.object.object_id),
    ).toEqual(["P1", "P2"]);
  });

  it("marks unverified relations as hypotheses but not a similarity", () => {
    const found = hypothesesOf(graph, "T");
    expect(found.map((e) => e.relation)).toEqual(["IMPLIES"]);
    expect(
      edgeLook(graph.edges.find((e) => e.relation === "IMPLIES")!).label,
    ).toMatch(/^Hypothese: IMPLIES/);
    expect(
      edgeLook(graph.edges.find((e) => e.relation === "SIMILAR_TO")!).label,
    ).not.toContain("Hypothese");
  });
});

describe("filterGraph", () => {
  const ids = (g: KnowledgeGraphResponse) => g.objects.map((o) => o.object_id);

  it("filters by verification, dropping edges of removed objects", () => {
    const only = filterGraph(graph, { ...NO_FILTER, verification: "VERIFIED" });
    expect(ids(only)).not.toContain("H");
    expect(only.edges.every((e) => e.to_object_id !== "H")).toBe(true);
    const rest = filterGraph(graph, {
      ...NO_FILTER,
      verification: "UNVERIFIED",
    });
    expect(ids(rest)).toEqual(["H"]);
  });

  it("filters edges by origin", () => {
    const agent = filterGraph(graph, { ...NO_FILTER, origin: "AGENT" });
    expect(agent.edges.map((e) => e.relation)).toEqual([
      "IMPLIES",
      "SIMILAR_TO",
    ]);
  });

  it("filters by period on the day of creation", () => {
    const late = filterGraph(graph, { ...NO_FILTER, from: "2026-12-01" });
    expect(ids(late)).not.toContain("L3");
    const early = filterGraph(graph, { ...NO_FILTER, to: "2026-11-30" });
    expect(ids(early)).toEqual(["L3"]);
  });

  it("filters by domain, keeping only edges between objects of it", () => {
    const only = filterGraph(graph, { ...NO_FILTER, domain: "number_theory" });
    expect(ids(only)).toEqual(["T", "L1"]);
    expect(only.edges.map((e) => [e.from_object_id, e.to_object_id])).toEqual([
      ["T", "L1"],
    ]);
  });

  it("puts objects without a domain under no domain, only under not recorded", () => {
    const none = ids(filterGraph(graph, { ...NO_FILTER, domain: NO_DOMAIN }));
    expect(none).toContain("H");
    expect(none).not.toContain("T");
    for (const domain of domainNames(graph))
      expect(ids(filterGraph(graph, { ...NO_FILTER, domain }))).not.toContain(
        "H",
      );
    expect(domainNames(graph)).toEqual(["algebra", "number_theory"]);
  });

  it("changes nothing without a filter", () => {
    expect(filterGraph(graph, NO_FILTER)).toEqual(graph);
  });
});

describe("flow", () => {
  it("marks the chain with text, not only with a style", () => {
    const { nodes } = toKnowledgeFlow(graph, "T", new Set(["L1"]));
    const l1 = nodes.find((x) => x.id === "L1")!;
    expect(String(l1.className)).toContain("knowledge-node-chain");
    expect((l1.data as { label: string }).label).toContain("in der Kette");
    expect(
      (nodes.find((x) => x.id === "L2")!.data as { label: string }).label,
    ).not.toContain("in der Kette");
  });
});

type Reusing = { problem_id: string; title: string; run_ids: string[] };

/** Fake of the two endpoints the explorer loads for one object. */
const answering =
  (
    availability: string,
    names: string[] = [],
    problems: Reusing[] = [],
  ): typeof fetch =>
  async (input) =>
    new Response(
      JSON.stringify(
        String(input).endsWith("/reuse")
          ? { object_id: "T", problems }
          : {
              object_id: "T",
              availability,
              premises: names.map((name) => ({
                name,
                type: `type of ${name}`,
                reference: `Mathlib@abc/Mathlib.Algebra:${name}`,
              })),
            },
      ),
    );

const noPremises = answering("NOT_CONFIGURED");

const failing: typeof fetch = async () =>
  new Response(JSON.stringify({ error: "INTERNAL_ERROR", message: "boom" }), {
    status: 500,
  });

describe("PossiblePremises", () => {
  const section = () =>
    screen.getByRole("region", { name: "Mögliche Premises" });

  it("shows hits as suggestions with their reference and leaves out used ones", async () => {
    const urls: string[] = [];
    const fetchFn: typeof fetch = async (input, init) => {
      urls.push(String(input));
      return answering("AVAILABLE", ["Nat.add_zero", "Nat.add_comm"])(
        input,
        init,
      );
    };
    render(
      <PossiblePremises
        objectId="T"
        usedNames={["Nat.add_comm"]}
        fetchFn={fetchFn}
      />,
    );
    expect(await screen.findByText(/Vorschlag:/)).toBeTruthy();
    expect(section().textContent).toContain("Sie werden nicht verwendet");
    expect(section().textContent).toContain(
      "Mathlib@abc/Mathlib.Algebra:Nat.add_zero",
    );
    expect(section().textContent).not.toContain("Nat.add_comm");
    expect(within(section()).queryByRole("button")).toBeNull();
    expect(urls).toEqual(["/api/v1/knowledge-graph/T/premises"]);
  });

  it.each([
    ["NOT_CONFIGURED", "ohne Premise-Index"],
    ["NOT_READY", "nicht bereit"],
    ["NO_STATEMENT", "keine formale Aussage"],
    ["AVAILABLE", "keine weitere Premise"],
  ])("says why the list is empty (%s)", async (availability, text) => {
    render(
      <PossiblePremises
        objectId="T"
        usedNames={[]}
        fetchFn={answering(availability)}
      />,
    );
    expect(await screen.findByText(new RegExp(text))).toBeTruthy();
  });

  it("reports a failed request instead of an empty list", async () => {
    render(<PossiblePremises objectId="T" usedNames={[]} fetchFn={failing} />);
    expect((await screen.findByRole("alert")).textContent).toContain("boom");
  });
});

describe("ObjectReuse", () => {
  const section = () =>
    screen.getByRole("region", {
      name: "Wiederverwendung in anderen Problemen",
    });

  it("lists the other problems with their runs", async () => {
    const urls: string[] = [];
    const fetchFn: typeof fetch = async (input, init) => {
      urls.push(String(input));
      return answering(
        "AVAILABLE",
        [],
        [
          { problem_id: "p1", title: "g01", run_ids: ["r1", "r2"] },
          { problem_id: "p2", title: "g02", run_ids: ["r3"] },
        ],
      )(input, init);
    };
    render(<ObjectReuse objectId="T" fetchFn={fetchFn} />);
    expect(await screen.findByText(/g01/)).toBeTruthy();
    expect(section().textContent).toContain("verifiziertem Beweisschritt: 2");
    expect(section().textContent).toContain("Läufe: r1, r2");
    expect(section().textContent).toContain("g02");
    expect(urls).toEqual(["/api/v1/knowledge-graph/T/reuse"]);
  });

  it("says so when no verified step of another problem uses it", async () => {
    render(<ObjectReuse objectId="T" fetchFn={noPremises} />);
    expect(await screen.findByText(/Kein verifizierter Schritt/)).toBeTruthy();
  });

  it("reports a failed request instead of no reuse", async () => {
    render(<ObjectReuse objectId="T" fetchFn={failing} />);
    expect((await screen.findByRole("alert")).textContent).toContain("boom");
  });
});

describe("KnowledgeExplorer", () => {
  it.each([
    ["Lemma", true],
    ["Theorem", true],
    ["Definition", false],
  ] as const)("asks for reuse of a %s: %s", (object_class, shown) => {
    const x = object("X", object_class);
    const only = { objects: [x], edges: [], domains: {} };
    render(
      <KnowledgeExplorer
        graph={only}
        complete={only}
        object={x}
        onSelect={() => {}}
        fetchFn={noPremises}
      />,
    );
    expect(
      screen.queryByRole("region", {
        name: "Wiederverwendung in anderen Problemen",
      }) !== null,
    ).toBe(shown);
  });

  it("shows the interactions of the selected object and follows a click", () => {
    const onSelect = vi.fn();
    render(
      <KnowledgeExplorer
        graph={graph}
        complete={graph}
        object={graph.objects[0]!}
        onSelect={onSelect}
        fetchFn={noPremises}
      />,
    );
    expect(screen.getByText(/Ohne Definition am Ende/)).toBeTruthy();
    expect(
      screen.getByText(/nicht verifiziert/, { selector: "p" }),
    ).toBeTruthy();
    expect(
      screen.getByRole("region", { name: "Hypothesen" }).textContent,
    ).toContain("IMPLIES");
    fireEvent.click(
      screen
        .getByRole("region", { name: "Verallgemeinerungen" })
        .querySelector("button")!,
    );
    expect(onSelect).toHaveBeenCalledWith("G");
  });

  it("renders the separately loaded sections without a key clash", () => {
    const error = vi.spyOn(console, "error");
    const x = object("X", "Lemma");
    const only = { objects: [x], edges: [], domains: {} };
    render(
      <KnowledgeExplorer
        graph={only}
        complete={only}
        object={x}
        onSelect={() => {}}
        fetchFn={noPremises}
      />,
    );
    expect(error).not.toHaveBeenCalled();
    error.mockRestore();
  });

  it("does not suggest a used theorem that a filter hides", async () => {
    const t = object("T", "Theorem");
    const complete: KnowledgeGraphResponse = {
      objects: [t, object("A", "Theorem", { name: "Nat.add_comm" })],
      edges: [edge("T", "USES_THEOREM", "A")],
      domains: {},
    };
    render(
      <KnowledgeExplorer
        graph={{ objects: [t], edges: [], domains: {} }}
        complete={complete}
        object={t}
        onSelect={() => {}}
        fetchFn={answering("AVAILABLE", ["Nat.add_comm"])}
      />,
    );
    expect(await screen.findByText(/keine weitere Premise/)).toBeTruthy();
  });

  it("says so when nothing is recorded", () => {
    render(
      <KnowledgeExplorer
        graph={{ objects: [object("X", "Lemma")], edges: [], domains: {} }}
        complete={{ objects: [object("X", "Lemma")], edges: [], domains: {} }}
        object={object("X", "Lemma")}
        onSelect={() => {}}
        fetchFn={noPremises}
      />,
    );
    expect(screen.getByText("Keine Abhängigkeiten erfasst.")).toBeTruthy();
    expect(screen.getByText("Keine unverifizierten Beziehungen.")).toBeTruthy();
  });
});

describe("KnowledgeFilterBar", () => {
  it("offers the domains that occur and the objects without one", () => {
    const onChange = vi.fn();
    render(
      <KnowledgeFilterBar
        graph={graph}
        filter={NO_FILTER}
        onChange={onChange}
      />,
    );
    const select = screen.getByLabelText("Fachgebiet");
    expect([...select.querySelectorAll("option")].map((o) => o.text)).toEqual([
      "Alle",
      "algebra",
      "number_theory",
      "Nicht erfasst",
    ]);
    fireEvent.change(select, { target: { value: NO_DOMAIN } });
    expect(onChange).toHaveBeenCalledWith({ ...NO_FILTER, domain: NO_DOMAIN });
  });

  it("offers the origins that occur and reports changes", () => {
    function Host() {
      const [filter, setFilter] = useState<GraphFilter>(NO_FILTER);
      return (
        <>
          <KnowledgeFilterBar
            graph={graph}
            filter={filter}
            onChange={setFilter}
          />
          <output>{filter.origin || "alle"}</output>
        </>
      );
    }
    render(<Host />);
    fireEvent.change(screen.getByLabelText("Herkunft der Beziehung"), {
      target: { value: "AGENT" },
    });
    expect(screen.getByRole("status").textContent).toBe("AGENT");
    expect(screen.getByRole("option", { name: "VERIFIER" })).toBeTruthy();
  });
});
