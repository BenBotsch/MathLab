import {
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeAll, describe, expect, it } from "vitest";
import { App } from "./App";
import type { OverviewResponse, ProblemRow } from "./api";
import { COLUMNS, costText, filterRows, groupByProject } from "./overview";
import { LOAD_HOOK_MS, loadViews } from "./testViews";

afterEach(() => {
  cleanup();
  window.history.replaceState(null, "", "/");
});

const row = (overrides: Partial<ProblemRow> = {}): ProblemRow => ({
  problem_id: "p1",
  title: "g01",
  projects: [],
  status: "PROVED",
  last_activity: "2026-12-03T12:05:00Z",
  runs: 1,
  active_runs: 0,
  agents_active: 0,
  last_insight: {
    kind: "PROOF",
    label: "Beweis",
    run_id: "r1",
    at: "2026-12-03T12:04:00Z",
  },
  cost: { model_calls: 3, tokens: 30, cost: null },
  latest_run_id: "r5",
  benchmark: { list: "golden-m1", task_id: "g01" },
  recommendation: {
    kind: "RULE",
    code: "REVIEW_PROOF",
    reason: "Beweis prüfen",
  },
  ...overrides,
});

const open = row({
  problem_id: "p2",
  title: "Collatz",
  status: "OPEN",
  last_insight: null,
  benchmark: null,
  cost: { model_calls: 4, tokens: null, cost: null },
  latest_run_id: null,
  recommendation: {
    kind: "RULE",
    code: "RAISE_BUDGET",
    reason: "Budget erhöhen",
  },
});

const overview: OverviewResponse = {
  problems: [row(), open],
  active_runs: [
    {
      run_id: "r9",
      problem_id: "p3",
      title: "Goldbach",
      status: "PAUSED",
      agents_active: 2,
      last_activity: "2026-12-03T12:20:00Z",
    },
  ],
  warnings: [
    {
      code: "BUDGET_EXHAUSTED",
      run_id: "r2",
      problem_id: "p2",
      message: "Budget aufgebraucht",
    },
  ],
  success: {
    problems: 2,
    problems_proved: 1,
    runs: 2,
    runs_with_proof: 1,
    verified_lemmas: 0,
    checked_counterexamples: 0,
  },
};

beforeAll(
  () => loadViews("#/active-runs?run=a1&tab=graph", "#/overview"),
  LOAD_HOOK_MS,
);

describe("overview model", () => {
  it("has a column for every field of UI §13.1", () => {
    expect(COLUMNS.map((c) => c.key)).toEqual([
      "title",
      "project",
      "status",
      "last_activity",
      "agents",
      "insight",
      "cost",
      "benchmark",
      "recommendation",
    ]);
  });

  it("shows the project names of a row and filters each of them", () => {
    const rows = [
      row({ title: "a", projects: ["Primes", "number theory"] }),
      row({ title: "b" }),
    ];
    const text = COLUMNS.find((c) => c.key === "project")!.text;
    expect(rows.map(text)).toEqual(["Primes, number theory", "nicht erfasst"]);
    const only = (value: string) =>
      filterRows(rows, { project: value }).map((r) => r.title);
    expect(only("primes")).toEqual(["a"]);
    expect(only("Number")).toEqual(["a"]);
    expect(only("nicht erfasst")).toEqual(["b"]);
  });

  it("groups by project, named groups first, order within a group kept", () => {
    const groups = groupByProject([
      row({ title: "none" }),
      row({ title: "z", projects: ["Zeta"] }),
      row({ title: "a2", projects: ["Algebra"] }),
      row({ title: "both", projects: ["Algebra", "Zeta"] }),
      row({ title: "a1", projects: ["Algebra"] }),
      row({ title: "odd", projects: ["nicht erfasst"] }),
    ]);
    expect(groups.map((g) => [g.label, g.rows.map((r) => r.title)])).toEqual([
      ["Algebra", ["a2", "a1"]],
      ["Algebra, Zeta", ["both"]],
      ["nicht erfasst", ["odd"]],
      ["Zeta", ["z"]],
      ["nicht erfasst", ["none"]],
    ]);
    expect(new Set(groups.map((g) => g.key)).size).toBe(groups.length);
  });

  it("shows unmeasured cost as not measured, not as 0", () => {
    expect(costText(open)).toBe(
      "4 Aufrufe · Tokens n. gemessen · Kosten n. gemessen",
    );
  });

  it("filters every column by its shown text", () => {
    const rows = [row(), open];
    const only = (key: string, value: string) =>
      filterRows(rows, { [key]: value }).map((r) => r.title);
    expect(only("title", "coll")).toEqual(["Collatz"]);
    expect(only("status", "bewiesen")).toEqual(["g01"]);
    expect(only("last_activity", "2026-12-03")).toEqual(["g01", "Collatz"]);
    expect(only("agents", "0 Agenten")).toEqual(["g01", "Collatz"]);
    expect(only("insight", "Beweis")).toEqual(["g01"]);
    expect(only("cost", "n. gemessen")).toEqual(["g01", "Collatz"]);
    expect(only("cost", "30 Tokens")).toEqual(["g01"]);
    expect(only("benchmark", "golden")).toEqual(["g01"]);
    expect(only("recommendation", "budget")).toEqual(["Collatz"]);
    expect(filterRows(rows, { title: "g", status: "offen" })).toEqual([]);
  });
});

describe("research overview page", () => {
  const fetchFn: typeof fetch = async (input) =>
    new Response(
      JSON.stringify(
        String(input).endsWith("/overview") ? overview : { runs: [] },
      ),
      { headers: { "Content-Type": "application/json" } },
    );

  it("shows metrics, warnings, active runs and a filterable table", async () => {
    render(<App fetchFn={fetchFn} />);
    fireEvent.click(screen.getByRole("button", { name: "Overview" }));
    const table = await screen.findByRole("table");
    for (const c of COLUMNS) {
      expect(
        within(table).getByRole("columnheader", { name: c.label }),
      ).toBeTruthy();
      expect(
        screen.getByRole("searchbox", { name: `Filter ${c.label}` }),
      ).toBeTruthy();
    }
    expect(screen.getByText("Empfohlene Aktion (Regel)")).toBeTruthy();
    expect(screen.getByText("Budget aufgebraucht")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Goldbach" })).toBeTruthy();
    expect(
      within(table).getByRole("link", { name: "g01" }).getAttribute("href"),
    ).toBe("#/active-runs?run=r5");
    // The insight stems from an earlier run than the latest one.
    expect(
      within(table)
        .getByRole("link", { name: "Beweis: Beweis" })
        .getAttribute("href"),
    ).toBe("#/active-runs?run=r1");
    // A problem without a run has nothing to lead to.
    expect(within(table).queryByRole("link", { name: "Collatz" })).toBeNull();
    expect(within(table).getAllByRole("row")).toHaveLength(4);

    fireEvent.change(screen.getByRole("searchbox", { name: "Filter Status" }), {
      target: { value: "offen" },
    });
    expect(within(table).getAllByRole("row")).toHaveLength(3);
    expect(within(table).getByText("Collatz")).toBeTruthy();
    expect(within(table).queryByText("g01")).toBeNull();
  });

  it("opens the run of a problem row through its link", async () => {
    render(<App fetchFn={fetchFn} />);
    fireEvent.click(screen.getByRole("button", { name: "Overview" }));
    fireEvent.click(await screen.findByRole("link", { name: "g01" }));
    await waitFor(() =>
      expect(screen.queryByRole("heading", { name: "Research Overview" })).toBe(
        null,
      ),
    );
    expect(window.location.hash).toBe("#/active-runs?run=r5");
  });

  it("keeps node and tab in the link to the selected run", async () => {
    window.history.replaceState(
      null,
      "",
      "#/active-runs?run=r5&node=n2&tab=graph",
    );
    render(<App fetchFn={fetchFn} />);
    fireEvent.click(screen.getByRole("button", { name: "Overview" }));
    expect(
      (await screen.findByRole("link", { name: "g01" })).getAttribute("href"),
    ).toBe("#/active-runs?run=r5&node=n2&tab=graph");
  });

  it("groups the problems by project and keeps the headers while filtering", async () => {
    const named: OverviewResponse = {
      ...overview,
      problems: [row(), { ...open, projects: ["Zahlentheorie"] }],
    };
    render(
      <App
        fetchFn={async (input) =>
          new Response(
            JSON.stringify(
              String(input).endsWith("/overview") ? named : { runs: [] },
            ),
            { headers: { "Content-Type": "application/json" } },
          )
        }
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Overview" }));
    const table = await screen.findByRole("table");
    const headers = () =>
      [...table.querySelectorAll('th[scope="rowgroup"]')].map(
        (th) => th.textContent,
      );
    expect(headers()).toEqual([
      "Projekt: Zahlentheorie",
      "Projekt: nicht erfasst",
    ]);

    fireEvent.change(
      screen.getByRole("searchbox", { name: "Filter Projekt" }),
      {
        target: { value: "nicht erfasst" },
      },
    );
    expect(headers()).toEqual(["Projekt: nicht erfasst"]);
    expect(within(table).getByText("g01")).toBeTruthy();
    expect(within(table).queryByText("Collatz")).toBeNull();
  });

  it("opens a run from the overview in Active Runs", async () => {
    render(<App fetchFn={fetchFn} />);
    fireEvent.click(screen.getByRole("button", { name: "Overview" }));
    const goldbach = await screen.findByRole("button", { name: "Goldbach" });
    const entries = window.history.length;
    fireEvent.click(goldbach);
    expect(screen.getByRole("button", { current: "page" }).textContent).toBe(
      "Active Runs",
    );
    // Page and run change together, so "back" returns to the overview in one step (F-15.26).
    expect(window.location.hash).toBe("#/active-runs?run=r9");
    expect(window.history.length).toBe(entries + 1);
  });
});
