import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { MethodExperienceResponse, MethodStats } from "./api";
import { MethodStatistics } from "./components/MethodStatistics";

afterEach(cleanup);

const stats = (
  method: string,
  over: Partial<MethodStats> = {},
): MethodStats => ({
  method,
  problem_class: null,
  attempts: 0,
  problems: 0,
  finished: 0,
  verified: 0,
  success_rate: null,
  success_by_class: {},
  observed_valid_classes: [],
  mean_model_calls: null,
  mean_duration_ms: null,
  common_failures: [],
  helpful_combinations: [],
  preferred_models: [],
  ...over,
});

const all: MethodExperienceResponse = {
  problem_class: null,
  problem_classes: ["algebra", "number_theory"],
  methods: [
    stats("complete-proof", {
      attempts: 3,
      problems: 2,
      finished: 2,
      verified: 1,
      success_rate: 0.5,
      success_by_class: { algebra: null, number_theory: 0.5 },
      observed_valid_classes: ["number_theory"],
      mean_model_calls: 2,
      mean_duration_ms: 1500,
      common_failures: [{ key: "TYPE_ERROR", count: 2 }],
      helpful_combinations: [{ key: "proof-search", count: 1 }],
      preferred_models: [
        { configuration: "example-model", attempts: 3, verified: 1 },
      ],
    }),
    stats("contradiction"),
    stats("induction_natural_numbers"),
  ],
};

const algebra: MethodExperienceResponse = {
  problem_class: "algebra",
  problem_classes: all.problem_classes,
  methods: [stats("complete-proof"), stats("contradiction")],
};

function server(requests: string[] = []): typeof fetch {
  return async (input) => {
    const url = String(input);
    requests.push(url);
    const body = url.includes("problem_class=algebra") ? algebra : all;
    return new Response(JSON.stringify(body), { status: 200 });
  };
}

/** The value shown under a term of one method's card. */
function value(card: HTMLElement, term: string): string | null | undefined {
  return within(card).getByText(term).nextElementSibling?.textContent;
}

describe("experience statistics per proof method (F-21.17)", () => {
  it("shows every statistic of a used method", async () => {
    render(<MethodStatistics fetchFn={server()} />);
    const card = await screen.findByRole("article", { name: "complete-proof" });
    expect(value(card, "Anwendungsfälle")).toBe("Versuche: 3, Probleme: 2");
    expect(value(card, "Erfolg")).toBe(
      "verifiziert: 1 von 2 beendeten (50.0 %)",
    );
    expect(value(card, "Erfolg nach Problemklasse")).toBe(
      "algebra: kein Versuch beendet, number_theory: 50.0 %",
    );
    expect(value(card, "Beobachtet gültig in")).toBe("number_theory");
    expect(value(card, "Durchschnittliche Suche")).toContain(
      "Modellaufrufe: 2.0, Dauer: ",
    );
    expect(value(card, "Häufige Fehler")).toBe("TYPE_ERROR (2)");
    expect(value(card, "Hilfreiche Kombinationen")).toBe("proof-search (1)");
    expect(value(card, "Modellkonfigurationen")).toBe(
      "example-model (verifiziert: 1 von 3)",
    );
    expect(screen.getAllByRole("article")).toHaveLength(1);
    expect(
      screen.getByText(
        "Ohne Versuch: contradiction, induction_natural_numbers",
      ),
    ).toBeTruthy();
  });

  it("asks for one problem class and shows its answer", async () => {
    const requests: string[] = [];
    render(<MethodStatistics fetchFn={server(requests)} />);
    await screen.findByRole("article", { name: "complete-proof" });
    fireEvent.change(screen.getByRole("combobox", { name: "Problemklasse" }), {
      target: { value: "algebra" },
    });
    expect(
      await screen.findByText("Noch kein Beweisversuch erfasst."),
    ).toBeTruthy();
    expect(screen.queryByRole("article")).toBeNull();
    expect(requests.at(-1)).toContain(
      "/methods/experience?problem_class=algebra",
    );
  });

  it("does not show the previous class while the next one is missing", async () => {
    const stuck: typeof fetch = async (input) =>
      String(input).includes("problem_class")
        ? new Promise<Response>(() => {})
        : server()(input);
    render(<MethodStatistics fetchFn={stuck} />);
    await screen.findByRole("article", { name: "complete-proof" });
    fireEvent.change(screen.getByRole("combobox"), {
      target: { value: "algebra" },
    });
    expect(screen.queryByRole("article")).toBeNull();
    expect(screen.getByText("Statistik wird geladen …")).toBeTruthy();
  });

  it("reports a failing backend", async () => {
    const down: typeof fetch = async () =>
      new Response(JSON.stringify({ error: "x", message: "kaputt" }), {
        status: 500,
      });
    render(<MethodStatistics fetchFn={down} />);
    expect((await screen.findByRole("alert")).textContent).toContain("kaputt");
  });
});
