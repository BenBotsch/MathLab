import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { LabComparison, LabConfiguration } from "./api";
import { BenchmarkLaboratory } from "./components/BenchmarkLaboratory";

afterEach(cleanup);

const config = (
  id: string,
  over: Partial<LabConfiguration> = {},
): LabConfiguration => ({
  id,
  kind: "ABLATION",
  name: id,
  description: null,
  source: `benchmarks/reports/${id}.json`,
  benchmark: "golden-m1-ablations v1",
  budget: { model_calls: 3, tokens: null, runtime_seconds: 600 },
  runs: [
    { seed: 1, problems: 12, solved: 6, success_rate: 0.5 },
    { seed: 2, problems: 12, solved: 9, success_rate: 0.75 },
  ],
  spread: { seeds: 2, mean: 0.625, std: 0.177, ci_low: 0.1, ci_high: 0.9 },
  cost_per_run: { model_calls: 10, tokens: null, runtime_seconds: 90 },
  code_commit: null,
  settings: { model: "example", graph: "true" },
  group: "g1",
  active: false,
  ...over,
});

const full = config("full");
const noGraph = config("no-graph", {
  settings: { model: "example", graph: "false" },
});
const trained = config("reward", {
  kind: "TRAINING",
  budget: { model_calls: 3, tokens: null, runtime_seconds: 0 },
  runs: Array.from({ length: 10 }, (_, seed) => ({
    seed,
    problems: 92,
    solved: 90,
    success_rate: 90 / 92,
  })),
  cost_per_run: null,
  group: "g2",
});
const single = config("single", {
  kind: "STRATEGY",
  runs: [{ seed: null, problems: 7, solved: 1, success_rate: 1 / 7 }],
  spread: null,
  group: null,
});

const summary = (mean: number, std: number, half: number) => ({
  seeds: 2,
  mean,
  std,
  ci_low: mean - half,
  ci_high: mean + half,
});

const comparison = (
  over: Partial<LabComparison["report"]> = {},
  significant = false,
): LabComparison => ({
  a: full,
  b: noGraph,
  budget: full.budget,
  report: {
    metric: "success_rate",
    confidence: 0.95,
    a: summary(0.6, 0.1, 0.2),
    b: summary(0.5, 0.1, 0.2),
    difference_mean: 0.1,
    difference_ci_low: -0.15,
    difference_ci_high: 0.35,
    ...over,
  },
  significant,
});

function server(
  configurations: LabConfiguration[],
  answer: LabComparison = comparison(),
  requests: string[] = [],
): typeof fetch {
  return async (input) => {
    const url = String(input);
    requests.push(url);
    const body = url.includes("/laboratory/comparison")
      ? answer
      : { configurations };
    return new Response(JSON.stringify(body), { status: 200 });
  };
}

const options = (select: HTMLElement) =>
  within(select)
    .getAllByRole<HTMLOptionElement>("option")
    .map((option) => option.value);

async function choose() {
  fireEvent.change(await screen.findByLabelText("Konfiguration A"), {
    target: { value: "full" },
  });
  fireEvent.change(screen.getByLabelText("Konfiguration B"), {
    target: { value: "no-graph" },
  });
}

/** Both sides of one row of the comparison. */
async function row(name: string): Promise<(string | null)[]> {
  const table = await screen.findByRole("table", { name: "A/B-Vergleich" });
  const header = within(table).getByRole("rowheader", { name });
  return within(header.closest("tr")!)
    .getAllByRole("cell")
    .map((cell) => cell.textContent);
}

describe("Model and Benchmark Laboratory (F-21.06)", () => {
  it("shows budget, seeds and confidence intervals of an A/B comparison", async () => {
    const requests: string[] = [];
    render(
      <BenchmarkLaboratory
        fetchFn={server([full, noGraph], comparison(), requests)}
      />,
    );
    await choose();
    const budget =
      "Modellaufrufe je Aufgabe: 3, Tokens: unbegrenzt, Laufzeit: 10 min 0 s";
    expect(await row("Budget")).toEqual([budget, budget]);
    expect(await row("Seeds")).toEqual(["1, 2", "1, 2"]);
    expect(await row("Gelöst je Seed")).toEqual(["6/12, 9/12", "6/12, 9/12"]);
    expect(await row("Erfolgsquote, 95-%-Intervall")).toEqual([
      "40.0 % bis 80.0 %",
      "30.0 % bis 70.0 %",
    ]);
    expect(await row("Abweichung: graph")).toEqual(["true", "false"]);
    expect(
      screen.queryByRole("rowheader", { name: "Abweichung: model" }),
    ).toBeNull();
    const result = screen.getByRole("region", {
      name: "Ergebnis des Vergleichs",
    });
    expect(result.textContent).toContain(
      "Differenz A − B: +10.0 Prozentpunkte (95-%-Intervall: -15.0 bis +35.0)",
    );
    expect(result.textContent).toContain("Kein Unterschied belegt");
    expect(result.textContent).toContain("nicht die Auswahl der Aufgaben");
    expect(requests[1]).toMatch(/comparison\?a=full&b=no-graph$/);
  });

  it("names the better side only if the interval excludes zero", async () => {
    const worse = {
      difference_mean: -0.3,
      difference_ci_low: -0.4,
      difference_ci_high: -0.2,
    };
    render(
      <BenchmarkLaboratory
        fetchFn={server([full, noGraph], comparison(worse, true))}
      />,
    );
    await choose();
    expect(await screen.findByText(/^B löst mehr Aufgaben/)).toBeTruthy();
  });

  it("claims nothing from intervals without any spread", async () => {
    const flat = {
      a: summary(1, 0, 0),
      b: summary(0.2, 0, 0),
      difference_mean: 0.8,
      difference_ci_low: 0.8,
      difference_ci_high: 0.8,
    };
    render(
      <BenchmarkLaboratory
        fetchFn={server([full, noGraph], comparison(flat, true))}
      />,
    );
    await choose();
    expect(
      await screen.findByText(/fallen auf einen Punkt zusammen/),
    ).toBeTruthy();
    expect(screen.queryByText(/löst mehr Aufgaben/)).toBeNull();
  });

  it("says that a model was measured on recorded verdicts", async () => {
    const model = (id: string) =>
      config(id, {
        kind: "MODEL",
        budget: { model_calls: 1, tokens: null, runtime_seconds: 0 },
        cost_per_run: { model_calls: 12, tokens: null, runtime_seconds: 0 },
      });
    const [a, b] = [model("full"), model("no-graph")];
    render(
      <BenchmarkLaboratory
        fetchFn={server([a, b], { ...comparison(), a, b, budget: a.budget })}
      />,
    );
    await choose();
    const spent = "Taktikversuche: 12.0, sonst nichts verbraucht";
    expect(await row("Ressourcen je Lauf")).toEqual([spent, spent]);
    expect(
      screen.getByText(/aufgezeichneten Lean-Urteilen, nicht mit einer neuen/),
    ).toBeTruthy();
  });

  it("shows no success rate beyond 0 and 100 %", async () => {
    const wide = { a: summary(0.9, 0.1, 0.3), b: summary(0.1, 0.1, 0.3) };
    render(
      <BenchmarkLaboratory
        fetchFn={server([full, noGraph], comparison(wide))}
      />,
    );
    await choose();
    expect(await row("Erfolgsquote, 95-%-Intervall")).toEqual([
      "60.0 % bis 100.0 %",
      "0.0 % bis 40.0 %",
    ]);
    expect(screen.queryByText(/aufgezeichneten Lean-Urteilen/)).toBeNull();
  });

  it("offers for B only measurements comparable with A", async () => {
    const second = { ...trained, id: "reward-b" };
    render(
      <BenchmarkLaboratory
        fetchFn={server([full, noGraph, trained, second, single])}
      />,
    );
    const a = await screen.findByLabelText("Konfiguration A");
    const b = screen.getByLabelText("Konfiguration B");
    expect(options(a)).toEqual(["", "full", "no-graph", "reward", "reward-b"]);
    expect(options(b)).toEqual([""]);
    fireEvent.change(a, { target: { value: "reward" } });
    expect(options(b)).toEqual(["", "reward-b"]);
    fireEvent.change(b, { target: { value: "reward-b" } });
    await screen.findByRole("table", { name: "A/B-Vergleich" });
    // Another A leaves the group, so the old B no longer applies.
    fireEvent.change(a, { target: { value: "full" } });
    expect(options(b)).toEqual(["", "no-graph"]);
    expect(screen.queryByRole("table", { name: "A/B-Vergleich" })).toBeNull();
  });

  it("lists measurements without repetition as not comparable", async () => {
    render(<BenchmarkLaboratory fetchFn={server([single, trained])} />);
    const strategies = await screen.findByRole("table", { name: "Strategien" });
    expect(strategies.textContent).toContain("ein Lauf, ohne Wiederholung");
    expect(strategies.textContent).toContain("keines, nicht wiederholt");
    const training = screen.getByRole("table", { name: "Trainingsläufe" });
    expect(training.textContent).toContain("0–9");
    expect(training.textContent).toContain(
      "Taktikversuche je Aufgabe: 3, Tokens: unbegrenzt, Laufzeit: entfällt",
    );
    expect(training.textContent).toContain("nicht erfasst");
    expect(
      screen.getByText("Keine zwei Messungen sind vergleichbar."),
    ).toBeTruthy();
  });

  it("marks the active model of a registry", async () => {
    const active = config("prover v2", { kind: "MODEL", active: true });
    render(<BenchmarkLaboratory fetchFn={server([active])} />);
    const models = await screen.findByRole("table", {
      name: "Modellversionen",
    });
    expect(models.textContent).toContain("prover v2 (aktiv)");
  });

  it("shows the error of the server and loads again", async () => {
    let fail = true;
    const flaky: typeof fetch = async (input, init) =>
      fail
        ? new Response(
            JSON.stringify({ error: "UNAVAILABLE", message: "no laboratory" }),
            { status: 503 },
          )
        : server([])(input, init);
    render(<BenchmarkLaboratory fetchFn={flaky} />);
    expect((await screen.findByRole("alert")).textContent).toContain(
      "Dienst nicht verfügbar: no laboratory",
    );
    fail = false;
    fireEvent.click(screen.getByRole("button", { name: /erneut/i }));
    expect(
      await screen.findByText("Keine Messungen gespeichert."),
    ).toBeTruthy();
  });
});
