import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeAll, describe, expect, it } from "vitest";
import type { EventEnvelope } from "./api";
import { App } from "./App";
import { SimulationWorkspace } from "./components/SimulationWorkspace";
import { comparisonKey, extent, simulationsOf } from "./simulation";
import { LOAD_HOOK_MS, loadViews } from "./testViews";

afterEach(cleanup);

type Payload = Record<string, unknown>;
type Entry = [string, Payload];

function events(list: Entry[], run = "r1", offset = 0): EventEnvelope[] {
  return list.map(([type, payload], i) => ({
    event_id: `${run}-${i + offset}`,
    sequence: i + 1 + offset,
    timestamp: "2026-12-10T12:00:00Z",
    type,
    schema_version: 1,
    run_id: run,
    trace_id: "t",
    payload,
    agent_id: "experimental",
    proof_node_id: null,
  }));
}

const completed = (id: string, over: Payload = {}): Entry => [
  "simulation.run.completed",
  {
    simulation_run_id: id,
    experiment: "real_root_count",
    parameters: {
      coefficients: ["1", "0", "-a", "1"],
      parameter: "a",
      range: [0, 4],
    },
    seed: 7,
    precision: "float64",
    tolerance: 1e-9,
    tool_version: "numpy@2.3.4",
    model_version: null,
    findings: {
      count: 1000,
      transitions: [{ between: [1.889, 1.891], from: 1, to: 3 }],
    },
    result_class: "EXPERIMENTAL",
    ...over,
  },
];

const sample = (id: string, index: number, values: Payload): Entry => [
  "simulation.sample.received",
  { simulation_run_id: id, sample_index: index, values },
];

const cubic = (id: string, over: Payload = {}): Entry[] => [
  completed(id, over),
  sample(id, 0, { point: { a: 0 }, value: 1, roots: [-1] }),
  sample(id, 1, { point: { a: 4 }, value: 3, roots: [-2.11, 0.25, 1.86] }),
];

const hypothesis: Entry = [
  "hypothesis.created",
  {
    hypothesis_id: "h1",
    statement: "Root count changes near a = 1.89",
    epistemic_level: "NUMERICALLY_SUPPORTED",
    simulation_run_ids: ["s1"],
  },
];

const calculation: Entry = [
  "symbolic.calculation.completed",
  {
    operation: "expand",
    expression: "(x - r)**2*(x + 2*r)",
    result: "2*r**3 - 3*r**2*x + x**3",
    evidence_id: "ev-1",
    epistemic_level: "SYMBOLICALLY_DERIVED",
  },
];

const reconstruction: Entry = [
  "symbolic.reconstruction.completed",
  {
    evidence_id: "ev-1",
    attempts: 1,
    tactic: "by ring",
    epistemic_level: "FORMALLY_VERIFIED",
    verification_result_id: "vr-1",
  },
];

function api(runs: Record<string, EventEnvelope[] | null>): typeof fetch {
  return (async (input: RequestInfo | URL) => {
    const url = String(input);
    const match = /\/runs\/([^/]+)\/events\?after=(\d+)/.exec(url);
    if (match !== null) {
      const stored = runs[match[1] ?? ""];
      if (!stored) return new Response("{}", { status: 500 });
      return new Response(JSON.stringify(match[2] === "0" ? stored : []));
    }
    // The live stream stays open without messages.
    if (/\/runs\/[^/?]+\//.test(url)) return new Promise<Response>(() => {});
    return new Response(
      JSON.stringify({
        runs: Object.keys(runs).map((run_id) => ({
          run_id,
          status: "RUNNING",
          last_sequence: 1,
        })),
      }),
    );
  }) as typeof fetch;
}

/** The agent's report of a finished task, naming the simulations as evidence. */
const reported = (kind: string, ...ids: string[]): Entry => [
  "agent.result.reported",
  {
    message: {
      agent: "experimental",
      task_id: `task-${ids.join("-")}`,
      status: "SUCCESS",
      method: `experimental ${kind}`,
      evidence_ids: ids,
    },
  },
];

beforeAll(
  () => loadViews("#/active-runs?run=a1", "#/simulation"),
  LOAD_HOOK_MS,
);

describe("simulationsOf", () => {
  it("joins settings, samples and hypotheses of a simulation", () => {
    const [s, ...rest] = simulationsOf(events([...cubic("s1"), hypothesis]));
    expect(rest).toEqual([]);
    expect(s).toMatchObject({
      id: "s1",
      runId: "r1",
      count: 1000,
      markParameter: "a",
      marks: [{ kind: "critical", low: 1.889, high: 1.891, change: "1 → 3" }],
      settings: { seed: 7, precision: "float64", modelVersion: null },
    });
    expect(s?.samples.map((r) => r.roots?.length)).toEqual([1, 3]);
    expect(s?.hypotheses.map((h) => h.id)).toEqual(["h1"]);
  });

  it("keeps samples without settings from before the completed event", () => {
    const [s] = simulationsOf(
      events([sample("s1", 0, { point: { x: 1 }, value: null })]),
    );
    expect(s).toMatchObject({ settings: null, count: null, marks: [] });
    expect(s?.samples[0]).toMatchObject({ value: null, violates: false });
  });

  it("marks violating samples missing from the thinned counterexamples", () => {
    const [s] = simulationsOf(
      events([
        completed("s1", {
          experiment: "sample",
          parameters: { claim: { relation: ">=", bound: 0 } },
          findings: { violations: 3, counterexamples: [{ index: 0 }] },
        }),
        ...[-1, -2, 5, null].map((value, i) =>
          sample("s1", i, { point: { x: i }, value }),
        ),
      ]),
    );
    expect(s?.samples.map((r) => r.violates)).toEqual([
      true,
      true,
      false,
      true,
    ]);
  });

  it("compares runs that differ in seed but not in parameters", () => {
    const [a, b, c] = simulationsOf(
      events([
        completed("a"),
        completed("b", { seed: 8 }),
        completed("c", { parameters: { parameter: "a", range: [1, 2] } }),
      ]),
    );
    expect(comparisonKey(a!)).toBe(comparisonKey(b!));
    expect(comparisonKey(a!)).not.toBe(comparisonKey(c!));
  });

  it("widens the extent of a single value", () => {
    expect(extent([])).toBeNull();
    expect(extent([0])).toEqual([-1, 1]);
    expect(extent([3, 1])).toEqual([1, 3]);
  });
});

describe("SimulationWorkspace", () => {
  it("shows parameters, model, seed, precision and result status", async () => {
    render(
      <SimulationWorkspace
        fetchFn={api({
          r1: events([
            ...cubic("s1"),
            ...cubic("s2", { model_version: "model-x@1" }),
          ]),
        })}
      />,
    );
    const [first, second] = await screen.findAllByRole("article");
    for (const text of [
      "Experimentell",
      "Modellkein Modell beteiligt",
      "Seed7",
      "Präzisionfloat64",
      "Toleranz1e-9",
      "numpy@2.3.4",
      'coefficients: ["1","0","-a","1"]',
      "Kritischer Parameter: a zwischen 1.889 und 1.891 (1 → 3)",
    ])
      expect(first?.textContent).toContain(text);
    expect(second?.textContent).toContain("Modellmodel-x@1");
  });

  it("separates numerical, symbolic and formal results", async () => {
    render(
      <SimulationWorkspace
        fetchFn={api({
          r1: events([...cubic("s1"), hypothesis, calculation, reconstruction]),
        })}
      />,
    );
    const article = await screen.findByRole("article");
    expect(article.textContent).toContain("Numerisch gestützt");
    const region = (name: string) =>
      screen.getByRole("region", { name }).textContent ?? "";
    expect(region("Numerik")).not.toMatch(/Symbolisch abgeleitet|Formal gepr/);
    expect(region("Symbolik")).toContain("symbolic.calculation.completed");
    expect(region("Symbolik")).toContain("Symbolisch abgeleitet");
    expect(region("Symbolik")).not.toContain("Formal geprüft");
    expect(region("Formale Prüfung")).toContain(
      "symbolic.reconstruction.completed",
    );
    expect(region("Formale Prüfung")).toContain("Formal geprüft");
    expect(region("Formale Prüfung")).toContain("vr-1");
  });

  it("switches the measure and hides a simulation", async () => {
    render(
      <SimulationWorkspace
        fetchFn={api({ r1: events([...cubic("s1"), ...cubic("s2")]) })}
      />,
    );
    const [article] = await screen.findAllByRole("article");
    expect(article?.querySelectorAll(".plot-mark")).toHaveLength(1);
    expect(article?.querySelectorAll(".plot-line")).toHaveLength(1);
    fireEvent.change(screen.getByLabelText("Größe"), {
      target: { value: "roots" },
    });
    expect(
      screen.getAllByRole("img", { name: /Reelle Nullstellen über a/ }),
    ).toHaveLength(2);
    expect(article?.querySelectorAll(".plot-dot")).toHaveLength(4);
    fireEvent.click(screen.getAllByRole("checkbox")[0]!);
    expect(screen.getAllByRole("article")).toHaveLength(1);
  });

  it("interrupts the line at a discontinuity and marks extreme and undefined values", async () => {
    const scan = completed("s1", {
      experiment: "scan",
      parameters: { expression: "1/x", variable: "x", range: [-2, 2] },
      findings: {
        non_finite: 1,
        sign_changes: [{ between: [-1, 1] }],
        discontinuities: [{ between: [-0.1, 0.1] }],
        minimum: { index: 1, point: { x: -1 }, value: -1 },
        maximum: { index: 3, point: { x: 1 }, value: 1 },
      },
    });
    const rows = [-0.5, -1, null, 1, 0.5].map((value, i) =>
      sample("s1", i, { point: { x: i - 2 }, value }),
    );
    render(
      <SimulationWorkspace fetchFn={api({ r1: events([scan, ...rows]) })} />,
    );
    const article = await screen.findByRole("article");
    const path = article.querySelector(".plot-line")?.getAttribute("d") ?? "";
    expect(path.match(/[ML]/g)).toEqual(["M", "L", "M", "L"]);
    expect(
      article.querySelectorAll('.plot-mark[data-mark="discontinuity"]'),
    ).toHaveLength(1);
    expect(article.querySelectorAll(".plot-mark")).toHaveLength(1);
    expect(article.textContent).toContain("Vorzeichenwechsel: x zwischen");
    expect(article.querySelectorAll(".plot-extreme")).toHaveLength(2);
    expect(article.querySelectorAll(".plot-undefined")).toHaveLength(1);
  });

  it("shows two parameters as a surface until one is dropped", async () => {
    const rows = [0, 1, 2].map((i) =>
      sample("s1", i, { point: { x: i, y: 2 - i }, value: i }),
    );
    render(
      <SimulationWorkspace
        fetchFn={api({
          r1: events([completed("s1", { experiment: "sample" }), ...rows]),
        })}
      />,
    );
    expect(
      await screen.findByRole("img", { name: /Wert über x und y/ }),
    ).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Zweiter Parameter"), {
      target: { value: "" },
    });
    expect(screen.getByRole("img", { name: /Wert über x, 3/ })).toBeTruthy();
  });

  it("compares with a second run and names a run that fails to load", async () => {
    render(
      <SimulationWorkspace
        fetchFn={api({
          r1: events(cubic("s1")),
          r2: events(cubic("s2", { seed: 8 }), "r2"),
          r3: null,
        })}
      />,
    );
    await screen.findByRole("article");
    const other = screen.getByLabelText("Vergleichen mit");
    fireEvent.change(other, { target: { value: "r2" } });
    const second = await screen.findByRole("article", { name: /Seed 8/ });
    expect(within(second).getByText("r2")).toBeTruthy();
    expect(screen.getAllByRole("article")).toHaveLength(2);
    fireEvent.change(other, { target: { value: "r3" } });
    expect((await screen.findByRole("alert")).textContent).toContain("r3");
  });

  it("shares the chosen run with the URL (F-15.26)", async () => {
    render(
      <App
        fetchFn={api({
          r1: events(cubic("s1")),
          r2: events(cubic("s2", { seed: 8 }), "r2"),
        })}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Simulation" }));
    const select = await screen.findByLabelText<HTMLSelectElement>("Run");
    fireEvent.change(select, { target: { value: "r2" } });
    expect(window.location.hash).toBe("#/simulation?run=r2");
    act(() => {
      window.history.replaceState(null, "", "#/simulation?run=r1");
      window.dispatchEvent(new Event("hashchange"));
    });
    expect(select.value).toBe("r1");
  });

  it("opens from the navigation", async () => {
    render(<App fetchFn={api({})} />);
    fireEvent.click(screen.getByRole("button", { name: "Simulation" }));
    expect(await screen.findByText("Keine Runs vorhanden.")).toBeTruthy();
  });
});

describe("experiment change (F-20.18)", () => {
  /** A server with one live run; `push` writes events to its stream like the backend would. */
  function liveServer(
    stored: EventEnvelope[],
    {
      status = "RUNNING",
      reject = false,
    }: { status?: string; reject?: boolean } = {},
  ) {
    const sent: Record<string, unknown>[] = [];
    const encoder = new TextEncoder();
    let stream: ReadableStreamDefaultController<Uint8Array> | null = null;
    const fetchFn = (async (input: RequestInfo | URL, init?: RequestInit) => {
      const url = new URL(String(input), "http://x");
      if (init?.method === "POST") {
        sent.push(JSON.parse(String(init.body)) as Record<string, unknown>);
        return reject
          ? new Response(
              JSON.stringify({ error: "CONFLICT", message: "run has ended" }),
              { status: 409 },
            )
          : new Response(JSON.stringify({ state_version: 8 }));
      }
      if (url.pathname.endsWith("/stream"))
        return new Response(
          new ReadableStream<Uint8Array>({
            start: (controller) => {
              stream = controller;
            },
          }),
        );
      if (url.pathname.endsWith("/events")) {
        const after = Number(url.searchParams.get("after"));
        return new Response(
          JSON.stringify(stored.filter((e) => e.sequence > after)),
        );
      }
      if (url.pathname.endsWith("/runs"))
        return new Response(
          JSON.stringify({
            runs: [{ run_id: "r1", status, last_sequence: stored.length }],
          }),
        );
      return new Response(JSON.stringify({ run_id: "r1", state_version: 7 }));
    }) as typeof fetch;
    const push = (list: Entry[]) => {
      for (const e of events(list, "r1", stored.length)) {
        stored.push(e);
        stream?.enqueue(
          encoder.encode(
            `id: ${e.sequence}\nevent: ${e.type}\ndata: ${JSON.stringify(e)}\n\n`,
          ),
        );
      }
    };
    return { fetchFn, sent, push };
  }

  const firstRun = () => events([...cubic("s1"), reported("simulation", "s1")]);
  const open = async () =>
    fireEvent.click(
      await screen.findByRole("button", { name: "Parameter ändern" }),
    );
  const field = (label: RegExp | string) => screen.getByLabelText(label);

  it("reads version, origin and the kind of task from the events", () => {
    const [a, b, c] = simulationsOf(
      events([
        ...cubic("s1"),
        reported("simulation", "s1"),
        completed("s2", { version: 2, derived_from: "s1" }),
        completed("s3"),
        reported("sweep", "s3"),
      ]),
    );
    expect(
      [a, b, c].map((s) => [s?.version, s?.derivedFrom, s?.single]),
    ).toEqual([
      [null, null, true],
      [2, "s1", false],
      [null, null, false],
    ]);
  });

  it("sends only the changed fields and shows the new version next to the old one after the events", async () => {
    const { fetchFn, sent, push } = liveServer(firstRun());
    render(<SimulationWorkspace fetchFn={fetchFn} />);
    await open();
    const parameters = {
      coefficients: ["1", "0", "-a", "1"],
      parameter: "a",
      range: [0, 5],
    };
    fireEvent.change(field(/^Parameter \(JSON/), {
      target: { value: JSON.stringify(parameters) },
    });
    fireEvent.change(field("Seed"), { target: { value: "99" } });
    fireEvent.change(field("Begründung (optional)"), {
      target: { value: "wider range" },
    });
    fireEvent.click(
      screen.getByRole("button", { name: "Neue Version anfordern" }),
    );
    expect((await screen.findByRole("status")).textContent).toContain(
      "angefordert",
    );
    expect(sent).toEqual([
      expect.objectContaining({
        type: "experiment.change_parameters",
        run_id: "r1",
        expected_state_version: 7,
        parameters: {
          simulation_run_id: "s1",
          changes: { parameters: { range: [0, 5] }, seed: 99 },
          reason: "wider range",
        },
      }),
    ]);
    // The acknowledgement alone shows nothing new.
    expect(screen.getAllByRole("article")).toHaveLength(1);

    push([
      completed("s2", { version: 2, derived_from: "s1", seed: 99, parameters }),
      sample("s2", 0, { point: { a: 0 }, value: 1, roots: [-1] }),
      sample("s2", 1, { point: { a: 5 }, value: 4, roots: [-2.4, 0.2, 2.2] }),
      reported("simulation", "s2"),
    ]);
    const [older, newer] = await waitFor(() => {
      const articles = screen.getAllByRole("article");
      expect(articles).toHaveLength(2);
      return articles;
    });
    expect(older?.getAttribute("aria-label")).toBe(
      "Anzahl reeller Nullstellen, Seed 7",
    );
    expect(older?.textContent).toContain("Seed7");
    expect(older?.textContent).not.toContain("abgeleitet von");
    expect(newer?.getAttribute("aria-label")).toContain("Seed 99, Version 2");
    expect(newer?.textContent).toContain("abgeleitet von");
    expect(newer?.textContent).toContain("s1");
    expect(newer?.textContent).toContain("Seed99");
  });

  it("shows a rejection of the backend and a form without change", async () => {
    const { fetchFn, sent } = liveServer(firstRun(), { reject: true });
    render(<SimulationWorkspace fetchFn={fetchFn} />);
    await open();
    const submit = () =>
      fireEvent.click(
        screen.getByRole("button", { name: "Neue Version anfordern" }),
      );
    submit();
    expect((await screen.findByRole("alert")).textContent).toContain(
      "Keine Änderung",
    );
    expect(sent).toEqual([]);
    fireEvent.change(field("Seed"), { target: { value: "8" } });
    submit();
    await waitFor(() =>
      expect(screen.getByRole("alert").textContent).toContain(
        "Konflikt: run has ended",
      ),
    );
    expect(sent).toHaveLength(1);
    fireEvent.change(field("Toleranz"), { target: { value: "-1" } });
    submit();
    expect((await screen.findByRole("alert")).textContent).toContain(
      "Toleranz",
    );
    expect(sent).toHaveLength(1);
  });

  it("offers no change without a live run, in replay or for other tasks", async () => {
    const offered = async (
      list: EventEnvelope[],
      options: Parameters<typeof liveServer>[1] = {},
      replayAt: number | null = null,
    ) => {
      render(
        <SimulationWorkspace
          fetchFn={liveServer(list, options).fetchFn}
          replayAt={replayAt}
        />,
      );
      await screen.findAllByRole("article");
      const found = screen.queryByRole("button", { name: "Parameter ändern" });
      cleanup();
      return found !== null;
    };
    expect(await offered(firstRun())).toBe(true);
    expect(await offered(firstRun(), { status: "COMPLETED" })).toBe(false);
    expect(await offered(firstRun(), { status: "FAILED" })).toBe(false);
    expect(await offered(firstRun(), {}, 3)).toBe(false);
    expect(
      await offered(events([...cubic("s1"), reported("sweep", "s1")])),
    ).toBe(false);
    expect(
      await offered(events([...cubic("s1"), reported("counterexample", "s1")])),
    ).toBe(false);
    // Before the task has reported, its kind is not known.
    expect(await offered(events(cubic("s1")))).toBe(false);
    // Samples without settings cannot be changed.
    expect(
      await offered(
        events([
          sample("s1", 0, { point: { x: 1 }, value: 1 }),
          reported("simulation", "s1"),
        ]),
      ),
    ).toBe(false);
  });
});
