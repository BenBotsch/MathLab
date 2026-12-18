import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { EventEnvelope } from "./api";
import { pacedStream } from "./apiFixtures";
import { LiveVisualization } from "./components/LiveVisualization";
import {
  diagramLayers,
  parseVisualization,
  plotExtent,
  visualizationsOf,
} from "./visualization";

afterEach(cleanup);

const RUN = "r1";
let seq = 0;
const viz = (payload: Record<string, unknown>): EventEnvelope => {
  seq += 1;
  return {
    event_id: `e${seq}`,
    sequence: seq,
    timestamp: "2026-12-18T12:00:00Z",
    type: "visualization.published",
    schema_version: 1,
    run_id: RUN,
    trace_id: "t",
    payload,
  };
};

const equation = (over: Record<string, unknown> = {}) =>
  viz({
    visualization_id: "v-eq",
    kind: "equation",
    title: "Gaußsche Summe",
    explanation: "Summe der ersten n Zahlen.",
    epistemic_level: "SYMBOLICALLY_DERIVED",
    equation: "\\sum_{k=1}^n k = \\frac{n(n+1)}{2}",
    ...over,
  });
const plot = (over: Record<string, unknown> = {}) =>
  viz({
    visualization_id: "v-plot",
    kind: "plot",
    title: "Quadratzahlen",
    epistemic_level: "NUMERICALLY_SUPPORTED",
    series: [
      {
        label: "n²",
        points: [
          [1, 1],
          [2, 4],
          [3, 9],
        ],
      },
    ],
    ...over,
  });
const diagram = (over: Record<string, unknown> = {}) =>
  viz({
    visualization_id: "v-dia",
    kind: "diagram",
    title: "Herleitung",
    epistemic_level: "CONJECTURED",
    nodes: [
      { node_id: "a", label: "Annahme" },
      { node_id: "b", label: "Folgerung" },
    ],
    edges: [{ source: "a", target: "b", label: "impliziert" }],
    ...over,
  });

describe("visualization events", () => {
  it("keeps the level of the event and never reads a verified level", () => {
    const [v] = visualizationsOf([equation()]);
    expect(v).toMatchObject({
      kind: "equation",
      level: "SYMBOLICALLY_DERIVED",
    });
    for (const level of ["FORMALLY_VERIFIED", "PARTIALLY_PROVEN", "VERIFIED"]) {
      expect(
        parseVisualization(equation({ epistemic_level: level })),
      ).toMatchObject({ kind: "invalid" });
    }
  });

  it.each([
    ["no equation", equation({ equation: "" })],
    ["no series", plot({ series: [] })],
    [
      "a point that is no number",
      plot({ series: [{ label: "f", points: [[1, "x"]] }] }),
    ],
    [
      "an infinite point",
      plot({ series: [{ label: "f", points: [[1, Infinity]] }] }),
    ],
    ["a dangling edge", diagram({ edges: [{ source: "a", target: "zz" }] })],
    [
      "duplicate nodes",
      diagram({
        nodes: [
          { node_id: "a", label: "A" },
          { node_id: "a", label: "B" },
        ],
      }),
    ],
    ["an unknown kind", equation({ kind: "movie" })],
    ["a missing level", equation({ epistemic_level: undefined })],
  ])("turns %s into an error entry", (_name, event) => {
    expect(parseVisualization(event)).toMatchObject({ kind: "invalid" });
  });

  it("lets a repeated id replace the earlier entry and ignores other events", () => {
    const other = { ...equation(), type: "agent.heartbeat" };
    const list = visualizationsOf([
      equation(),
      other,
      equation({ title: "Neu" }),
    ]);
    expect(list.map((v) => v.title)).toEqual(["Neu"]);
  });

  it("widens a flat axis and layers a diagram by longest path", () => {
    expect(
      plotExtent([
        {
          label: "c",
          points: [
            [1, 5],
            [2, 5],
          ],
        },
      ]).y,
    ).toEqual([4, 6]);
    const nodes = ["a", "b", "c"].map((id) => ({ id, label: id }));
    const edges = [
      { source: "a", target: "b", label: null },
      { source: "b", target: "c", label: null },
      { source: "a", target: "c", label: null },
      { source: "c", target: "a", label: null },
    ];
    const layers = diagramLayers(nodes, edges);
    expect(layers.get("a")).toBe(0);
    expect(layers.get("c")).toBe(2);
  });
});

describe("LiveVisualization", () => {
  function serve(events: readonly EventEnvelope[]): typeof fetch {
    let loads = 0;
    return async (input) => {
      const url = new URL(String(input), "http://x");
      if (url.pathname.endsWith("/stream")) return pacedStream(events.slice(1));
      loads += 1;
      const known = loads === 1 ? 1 : events.length;
      const after = Number(url.searchParams.get("after"));
      return new Response(
        JSON.stringify(
          events.slice(0, known).filter((e) => e.sequence > after),
        ),
      );
    };
  }

  it("shows a new derivation step without reloading and sets equations with KaTeX", async () => {
    seq = 0;
    render(
      <LiveVisualization
        runId={RUN}
        at={null}
        fetchFn={serve([equation(), plot(), diagram()])}
      />,
    );
    await screen.findByText("Gaußsche Summe");
    expect(document.querySelector(".katex")).not.toBeNull();
    // The plot and the diagram arrive through the stream, not through a reload of the view.
    expect(
      await screen.findByRole("img", { name: "Plot: Quadratzahlen" }),
    ).toBeTruthy();
    expect(
      await screen.findByRole("img", { name: "Diagramm: Herleitung" }),
    ).toBeTruthy();
  });

  it("makes the plot interactive and states the level on each card", async () => {
    seq = 0;
    render(
      <LiveVisualization runId={RUN} at={null} fetchFn={serve([plot()])} />,
    );
    const point = await screen.findByRole("img", { name: "n²: x = 2, y = 4" });
    fireEvent.focus(point);
    expect(screen.getByRole("status").textContent).toBe("n²: x = 2, y = 4");
    fireEvent.mouseEnter(screen.getByRole("img", { name: "n²: x = 3, y = 9" }));
    expect(screen.getByRole("status").textContent).toBe("n²: x = 3, y = 9");
    expect(screen.getByText("Numerisch gestützt")).toBeTruthy();
    expect(screen.getByRole("note").textContent).toContain(
      "Keine formale Prüfung",
    );
    expect(screen.queryByText(/verifiziert/i)).toBeNull();
  });

  it("shows a visible error for invalid data and keeps the other entries", async () => {
    seq = 0;
    render(
      <LiveVisualization
        runId={RUN}
        at={null}
        fetchFn={serve([
          equation(),
          plot({ visualization_id: "bad", title: "Kaputt", series: [] }),
        ])}
      />,
    );
    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("nicht darstellbar");
    expect(screen.getByText("Gaußsche Summe")).toBeTruthy();
  });

  it("follows the replay point", async () => {
    seq = 0;
    const events = [equation(), plot()];
    render(<LiveVisualization runId={RUN} at={1} fetchFn={serve(events)} />);
    await screen.findByText("Gaußsche Summe");
    expect(screen.queryByText("Quadratzahlen")).toBeNull();
  });
});
