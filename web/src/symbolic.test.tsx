import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, beforeAll, describe, expect, it } from "vitest";
import type { EventEnvelope } from "./api";
import { App } from "./App";
import { SymbolicWorkspace } from "./components/SymbolicWorkspace";
import { calculationsOf } from "./symbolic";
import { LOAD_HOOK_MS, loadKatex, loadViews } from "./testViews";

afterEach(cleanup);

type Payload = Record<string, unknown>;

function events(list: [string, Payload][], run = "r1"): EventEnvelope[] {
  return list.map(([type, payload], i) => ({
    event_id: `${run}-${i}`,
    sequence: i + 1,
    timestamp: `2026-12-10T12:00:${String(i).padStart(2, "0")}Z`,
    type,
    schema_version: 1,
    run_id: run,
    trace_id: "t",
    payload,
    agent_id: "symbolic",
    proof_node_id: null,
  }));
}

const calculation = (over: Payload = {}): [string, Payload] => [
  "symbolic.calculation.completed",
  {
    operation: "expand > factor",
    expression: "(x + 1)**2 - 1",
    result: "x*(x + 2)",
    expression_latex: "\\left(x + 1\\right)^{2} - 1",
    result_latex: "x \\left(x + 2\\right)",
    steps: [
      {
        operation: "expand",
        input: "(x + 1)**2 - 1",
        output: "x**2 + 2*x",
        input_latex: "\\left(x + 1\\right)^{2} - 1",
        output_latex: "x^{2} + 2 x",
      },
      {
        operation: "factor",
        input: "x**2 + 2*x",
        output: "x*(x + 2)",
        input_latex: "x^{2} + 2 x",
        output_latex: "x \\left(x + 2\\right)",
      },
    ],
    source: "sympy",
    source_version: "1.14.0",
    assumptions: [{ symbol: "x", domain: "real", condition: "x > 0" }],
    evidence_id: "ev-1",
    epistemic_level: "SYMBOLICALLY_DERIVED",
    ...over,
  },
];

const oneStep = calculation({ operation: "factor", steps: [] });

const reconstruction = (over: Payload = {}): [string, Payload] => [
  "symbolic.reconstruction.completed",
  {
    evidence_id: "ev-1",
    attempts: 1,
    tactic: "by ring",
    epistemic_level: "FORMALLY_VERIFIED",
    verification_result_id: "vr-1",
    ...over,
  },
];

const failed = reconstruction({
  attempts: 4,
  tactic: null,
  epistemic_level: "SYMBOLICALLY_DERIVED",
  verification_result_id: null,
});

const trustOf = (list: [string, Payload][]) =>
  calculationsOf(events(list)).map((c) => [
    c.trust,
    ...c.steps.map((s) => s.trust),
  ]);

const SYMBOLIC = "SYMBOLICALLY_DERIVED";
const FORMAL = "FORMALLY_VERIFIED";

beforeAll(async () => {
  await loadKatex();
  await loadViews("#/active-runs", "#/experiments?lab=symbolic");
}, LOAD_HOOK_MS);

describe("calculationsOf", () => {
  it.each<[string, [string, Payload][], string[][]]>([
    [
      "stays symbolic without a reconstruction",
      [oneStep],
      [[SYMBOLIC, SYMBOLIC]],
    ],
    [
      "stays symbolic after a failed one",
      [oneStep, failed],
      [[SYMBOLIC, SYMBOLIC]],
    ],
    [
      "is formal after an accepted one",
      [oneStep, reconstruction()],
      [[FORMAL, FORMAL]],
    ],
    [
      "keeps an accepted proof after a later failure",
      [oneStep, reconstruction(), failed],
      [[FORMAL, FORMAL]],
    ],
    [
      "covers only the result of several steps",
      [calculation(), reconstruction()],
      [[FORMAL, SYMBOLIC, SYMBOLIC]],
    ],
    [
      "needs a checker result",
      [oneStep, reconstruction({ verification_result_id: null })],
      [[SYMBOLIC, SYMBOLIC]],
    ],
    [
      "ignores the reconstruction of another calculation",
      [oneStep, reconstruction({ evidence_id: "ev-2" })],
      [[SYMBOLIC, SYMBOLIC]],
    ],
    [
      "ignores a level claimed by the calculation itself",
      [calculation({ steps: [], epistemic_level: FORMAL })],
      [[SYMBOLIC, SYMBOLIC]],
    ],
    [
      "verifies none of two calculations with the same evidence ID",
      [oneStep, oneStep, reconstruction()],
      [
        [SYMBOLIC, SYMBOLIC],
        [SYMBOLIC, SYMBOLIC],
      ],
    ],
  ])("%s", (_, list, expected) => {
    expect(trustOf(list)).toEqual(expected);
  });

  it("reads a payload from before F-05.02 as one step", () => {
    const [c] = calculationsOf(
      events([
        [
          "symbolic.calculation.completed",
          { operation: "simplify", expression: "x + x", result: "2*x" },
        ],
      ]),
    );
    expect(c).toMatchObject({ source: null, assumptions: [] });
    expect(c?.steps).toEqual([
      {
        operation: "simplify",
        input: { text: "x + x", latex: null },
        output: { text: "2*x", latex: null },
        trust: SYMBOLIC,
      },
    ]);
  });
});

function api(runs: Record<string, EventEnvelope[] | null>): typeof fetch {
  return (async (input: RequestInfo | URL) => {
    const url = String(input);
    const match = /\/runs\/([^/]+)\/events\?after=(\d+)/.exec(url);
    if (match === null)
      return new Response(
        JSON.stringify({
          runs: Object.keys(runs).map((run_id) => ({
            run_id,
            status: "RUNNING",
            last_sequence: 1,
          })),
        }),
      );
    const stored = runs[match[1] ?? ""];
    if (!stored) return new Response("{}", { status: 500 });
    return new Response(JSON.stringify(match[2] === "0" ? stored : []));
  }) as typeof fetch;
}

describe("SymbolicWorkspace", () => {
  it("shows source and trust level of every step and of the result", async () => {
    render(
      <SymbolicWorkspace
        fetchFn={api({ r1: events([calculation(), reconstruction()]) })}
      />,
    );
    const article = await screen.findByRole("article");
    const steps = within(article).getAllByRole("listitem");
    expect(steps).toHaveLength(2);
    for (const step of steps) {
      expect(step.textContent).toContain("Quelle: sympy 1.14.0");
      expect(step.textContent).toContain("Symbolisch abgeleitet");
      expect(step.textContent).not.toContain("Formal geprüft");
      expect(step.querySelector(".katex")).not.toBeNull();
    }
    const result = within(article).getByRole("region", { name: "Ergebnis" });
    expect(result.textContent).toContain("Formal geprüft");
    expect(result.textContent).toContain("nicht die einzelnen Schritte");
    expect(result.textContent).toContain("by ring");
    expect(result.textContent).toContain("vr-1");
    const row = within(article).getByRole("row", { name: /x > 0/ });
    expect(row.textContent).toBe("xrealx > 0");
  });

  it("shows text without LaTeX and names a failed reconstruction", async () => {
    const plain = calculation({
      steps: [],
      expression_latex: null,
      result_latex: null,
      assumptions: [],
      source: null,
    });
    render(
      <SymbolicWorkspace fetchFn={api({ r1: events([plain, failed]) })} />,
    );
    const article = await screen.findByRole("article");
    expect(article.querySelector(".katex")).toBeNull();
    expect(article.textContent).toContain("x*(x + 2)");
    expect(article.textContent).toContain("Quelle: nicht erfasst");
    expect(article.textContent).toContain("Beweisversuche in Lean: 4");
    expect(article.textContent).not.toContain("Formal geprüft");
  });

  it("lists the newest calculation first and names runs that fail to load", async () => {
    const later = events([["run.paused", {}], calculation()], "r2");
    render(
      <SymbolicWorkspace
        fetchFn={api({ r1: events([calculation()]), r2: later, r3: null })}
      />,
    );
    const articles = await screen.findAllByRole("article");
    expect(
      articles.map((a) => /Run (r\d)/.exec(a.textContent ?? "")?.[1]),
    ).toEqual(["r2", "r1"]);
    expect(screen.getByRole("alert").textContent).toContain("r3");
    expect(screen.getByRole("link", { name: "r2" }).getAttribute("href")).toBe(
      "#/active-runs?run=r2",
    );
  });

  it("opens from the Experiments page", async () => {
    render(<App fetchFn={api({})} />);
    fireEvent.click(screen.getByRole("button", { name: "Experiments" }));
    expect(await screen.findByText("Keine Versuche gefunden.")).toBeTruthy();
    fireEvent.click(screen.getByRole("tab", { name: "Symbolik" }));
    expect(
      await screen.findByText("Keine symbolischen Rechnungen vorhanden."),
    ).toBeTruthy();
  });
});
