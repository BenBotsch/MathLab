import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import {
  afterEach,
  beforeAll,
  beforeEach,
  describe,
  expect,
  it,
  vi,
} from "vitest";
import type { EventEnvelope } from "./api";
import { eventEnvelope } from "./apiFixtures";
import { App } from "./App";
import {
  CounterexampleLaboratory,
  NO_CONDITIONS,
} from "./components/CounterexampleLaboratory";
import { counterexamplesOf } from "./counterexamples";
import { LOAD_HOOK_MS, loadViews } from "./testViews";

type Payload = Record<string, unknown>;
type Entry = [string, Payload];

const events = (list: Entry[], run = "r1", minute = 0): EventEnvelope[] =>
  list.map(([type, payload], i) => ({
    ...eventEnvelope(run, i + 1, type),
    timestamp: `2026-12-10T12:0${minute}:00Z`,
    payload,
  }));

const found = (id: string, over: Payload = {}): Entry => [
  "counterexample.found",
  {
    counterexample_id: id,
    formal_statement_id: "f1",
    assignment: { x: "1/2", y: 2 },
    description: "smt case",
    source: { kind: "SYMBOLIC_ENGINE", identifier: "z3@4.15" },
    conditions: {
      variables: [
        { symbol: "y", domain: "integer" },
        { symbol: "x", domain: "real" },
      ],
      hypotheses: ["x > 0"],
      claim: "x**2 > x",
    },
    ...over,
  },
];

const checked = (id: string, verification_status: string): Entry => [
  "counterexample.checked",
  { counterexample_id: id, verification_status, verification_result_id: "v" },
];

const hypothesis: Entry[] = [
  ["hypothesis.created", { hypothesis_id: "h1", statement: "x² exceeds x" }],
  [
    "hypothesis.formalized",
    { hypothesis_id: "h1", formal_statement_id: "f1", lean_code: "theorem t" },
  ],
];

const study = (id: string, findings: Payload): Entry => [
  "simulation.run.completed",
  {
    simulation_run_id: id,
    experiment: "scan",
    parameters: { variable: "x" },
    seed: 7,
    findings: { count: 100, ...findings },
  },
];

const sampled = {
  source: { kind: "SIMULATION", identifier: "numpy@2.3.4#s1" },
};

function api(
  runs: Record<string, EventEnvelope[] | null>,
  exported: () => Response = () => new Response("{}"),
) {
  const asked: string[] = [];
  const fetchFn = (async (input: RequestInfo | URL) => {
    const url = String(input);
    if (url.endsWith("/export")) {
      asked.push(url);
      return exported();
    }
    const match = /\/runs\/([^/]+)\/events\?after=(\d+)/.exec(url);
    if (match === null)
      return new Response(
        JSON.stringify({
          runs: Object.keys(runs).map((run_id) => ({
            run_id,
            status: "COMPLETED",
            last_sequence: 1,
          })),
        }),
      );
    const stored = runs[match[1] ?? ""];
    if (!stored) return new Response("{}", { status: 500 });
    return new Response(JSON.stringify(match[2] === "0" ? stored : []));
  }) as typeof fetch;
  return { asked, fetchFn };
}

const saved: string[] = [];

beforeEach(() => {
  saved.length = 0;
  URL.createObjectURL = () => "blob:counterexample";
  URL.revokeObjectURL = () => undefined;
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (
    this: HTMLAnchorElement,
  ) {
    saved.push(this.download);
  });
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

beforeAll(() => loadViews("#/experiments?lab=counterexamples"), LOAD_HOOK_MS);

describe("counterexamplesOf", () => {
  it("reads assignment, conditions and source, in the order of the variables", () => {
    const [c, ...rest] = counterexamplesOf(
      events([found("c1"), found("c1", { assignment: {} })]),
    );
    expect(rest).toEqual([]);
    expect(c).toMatchObject({
      assignment: [
        ["y", "2"],
        ["x", "1/2"],
      ],
      conditions: { hypotheses: ["x > 0"], claim: "x**2 > x" },
      source: "z3@4.15",
      simulationId: null,
      check: null,
    });
  });

  it("takes the status from the check and the simulation from the source", () => {
    const list = counterexamplesOf(
      events([
        found("c1", sampled),
        found("c2"),
        checked("c1", "VERIFIED"),
        checked("c2", "OPEN"),
      ]),
    );
    expect(list.map((c) => [c.check, c.source, c.simulationId])).toEqual([
      ["VERIFIED", "numpy@2.3.4", "s1"],
      [null, "z3@4.15", null],
    ]);
  });

  it("says that a large integer is rounded instead of showing a wrong value", () => {
    const assignment: unknown = JSON.parse('{"x": 100000000000000000001}');
    const [c] = counterexamplesOf(events([found("c1", { assignment })]));
    expect(c?.assignment).toEqual([
      ["x", "100000000000000000000 (gerundet, exakt im Export)"],
    ]);
  });

  it("reads a payload from before F-05.07", () => {
    const [c] = counterexamplesOf(
      events([
        [
          "counterexample.found",
          { counterexample_id: "c1", formal_statement_id: "f1" },
        ],
      ]),
    );
    expect(c).toMatchObject({ assignment: [], conditions: null, source: null });
  });
});

describe("CounterexampleLaboratory", () => {
  it("shows conditions, status and a link to the refuted hypothesis", async () => {
    const { fetchFn } = api({
      r1: events([...hypothesis, found("c1"), checked("c1", "VERIFIED")]),
    });
    render(<CounterexampleLaboratory fetchFn={fetchFn} />);
    const article = await screen.findByRole("article", {
      name: "Gegenbeispiel y = 2, x = 1/2",
    });
    for (const text of [
      "Formal geprüft",
      "x**2 > x",
      "y: integer, x: real",
      "x > 0",
      "z3@4.15",
    ])
      expect(article.textContent).toContain(text);
    expect(
      within(article)
        .getByRole("link", { name: "x² exceeds x" })
        .getAttribute("href"),
    ).toBe("#/active-runs?run=r1");
  });

  it("does not call an unchecked or rejected counterexample checked", async () => {
    const { fetchFn } = api({
      r1: events([found("c1"), found("c2"), checked("c2", "REJECTED")]),
    });
    render(<CounterexampleLaboratory fetchFn={fetchFn} />);
    const [open, rejected] = await screen.findAllByRole("article");
    expect(open?.textContent).toContain("Kandidat, nicht formal geprüft");
    expect(rejected?.textContent).toContain("Prüfung abgelehnt");
    expect(document.body.textContent).not.toContain("Formal geprüft");
  });

  it("saves the file of the server", async () => {
    const { asked, fetchFn } = api({ r1: events([found("c1")]) });
    render(<CounterexampleLaboratory fetchFn={fetchFn} />);
    fireEvent.click(
      await screen.findByRole("button", {
        name: "Mit Bedingungen exportieren",
      }),
    );
    await vi.waitFor(() => expect(saved).toEqual(["counterexample-c1.json"]));
    expect(asked).toEqual(["/api/v1/runs/r1/counterexamples/c1/export"]);
  });

  it("says why an export was refused and saves nothing", async () => {
    const { fetchFn } = api(
      { r1: events([found("c1")]) },
      () =>
        new Response(JSON.stringify({ error: "CONFLICT", message: "gone" }), {
          status: 409,
        }),
    );
    render(<CounterexampleLaboratory fetchFn={fetchFn} />);
    fireEvent.click(await screen.findByRole("button"));
    expect((await screen.findByRole("alert")).textContent).toContain(
      "Konflikt: gone",
    );
    expect(saved).toEqual([]);
  });

  it("offers no export without recorded conditions", async () => {
    const { fetchFn } = api({
      r1: events([found("c1", { conditions: null })]),
    });
    render(<CounterexampleLaboratory fetchFn={fetchFn} />);
    const article = await screen.findByRole("article");
    expect(article.textContent).toContain(NO_CONDITIONS);
    expect(article.textContent).toContain("smt case");
    expect(within(article).queryByRole("button")).toBeNull();
  });

  it("marks the studies whose points violate a claim", async () => {
    const { fetchFn } = api({
      r1: events([
        study("s1", { violations: 3 }),
        study("s2", { sign_changes: [{ between: [0, 1] }] }),
        found("c1", sampled),
      ]),
    });
    render(<CounterexampleLaboratory fetchFn={fetchFn} />);
    const [, violating, clean] = await screen.findAllByRole("row");
    expect(violating?.textContent).toContain("3, davon 1 als Gegenbeispiel");
    expect(violating?.querySelector(".status-badge")).not.toBeNull();
    expect(clean?.textContent).toContain("Vorzeichenwechsel: 1");
    expect(clean?.querySelector(".status-badge")).toBeNull();
  });

  it("lists the newest first and names runs that fail to load", async () => {
    const { fetchFn } = api({
      r1: events([found("c1", { assignment: { x: 1 } })]),
      r2: events([found("c2", { assignment: { x: 2 } })], "r2", 1),
      r3: null,
    });
    render(<CounterexampleLaboratory fetchFn={fetchFn} />);
    const articles = await screen.findAllByRole("article");
    expect(articles.map((a) => a.getAttribute("aria-label"))).toEqual([
      "Gegenbeispiel x = 2",
      "Gegenbeispiel x = 1",
    ]);
    expect(screen.getByRole("alert").textContent).toContain("r3");
  });

  it("opens from the Experiments page by its address", async () => {
    window.history.replaceState(null, "", "#/experiments?lab=counterexamples");
    render(<App fetchFn={api({}).fetchFn} />);
    expect(
      await screen.findByText("Keine Gegenbeispiele vorhanden."),
    ).toBeTruthy();
    expect(screen.getByText("Keine Parameterstudien vorhanden.")).toBeTruthy();
    window.history.replaceState(null, "", "#/");
  });
});
