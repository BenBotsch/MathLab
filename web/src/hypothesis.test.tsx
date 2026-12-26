import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { EventEnvelope } from "./api";
import { HypothesisInspectorView } from "./components/HypothesisInspector";
import { hypothesesOf, OPEN_OBLIGATIONS } from "./hypothesis";

afterEach(cleanup);

let seq = 0;
const ev = (type: string, payload: Record<string, unknown>): EventEnvelope => {
  seq += 1;
  return {
    event_id: `e${seq}`,
    sequence: seq,
    timestamp: "2026-12-08T12:00:00Z",
    type,
    schema_version: 1,
    run_id: "r1",
    trace_id: "t",
    payload,
  };
};

function events(): EventEnvelope[] {
  seq = 0;
  return [
    ev("simulation.sample.received", {
      simulation_run_id: "s1",
      sample_index: 0,
      values: {},
    }),
    ev("simulation.sample.received", {
      simulation_run_id: "s1",
      sample_index: 1,
      values: {},
    }),
    ev("hypothesis.created", {
      hypothesis_id: "h1",
      statement: "Kritischer Wert bei a = 2",
      epistemic_level: "NUMERICALLY_SUPPORTED",
      simulation_run_ids: ["s1", "s2"],
      findings: { parameter: "a", interval: [1.9, 2.1] },
    }),
    ev("hypothesis.created", { hypothesis_id: "h2", statement: "Vermutung B" }),
    ev("hypothesis.created", { hypothesis_id: "h1", statement: "Doppelt" }),
  ];
}

describe("hypothesesOf", () => {
  it("collects wording, level, sampled cases and findings per hypothesis", () => {
    const [h1, h2, ...rest] = hypothesesOf(events());
    expect(rest).toEqual([]);
    expect(h1).toMatchObject({
      id: "h1",
      statement: "Kritischer Wert bei a = 2",
      level: "NUMERICALLY_SUPPORTED",
      simulations: [
        { runId: "s1", samples: 2 },
        { runId: "s2", samples: 0 },
      ],
      findings: [
        ["parameter", "a"],
        ["interval", "[1.9,2.1]"],
      ],
      obligations: OPEN_OBLIGATIONS,
    });
    expect(h2).toMatchObject({ level: "CONJECTURED", simulations: [] });
  });

  it("ignores malformed hypothesis events", () => {
    seq = 0;
    expect(
      hypothesesOf([
        ev("hypothesis.created", { statement: "ohne ID" }),
        ev("hypothesis.created", { hypothesis_id: "h", statement: 3 }),
      ]),
    ).toEqual([]);
  });
});

describe("HypothesisInspectorView", () => {
  it("shows empirical evidence apart from formal proof obligations", () => {
    render(<HypothesisInspectorView events={events()} />);
    const card = screen.getByLabelText("Hypothese Kritischer Wert bei a = 2");
    const evidence = within(card).getByRole("region", {
      name: "Empirische Evidenz",
    });
    const duties = within(card).getByRole("region", {
      name: "Formale Beweispflichten",
    });
    // Evidence and obligations are separate sections, neither inside the other.
    expect(evidence.contains(duties)).toBe(false);
    expect(duties.contains(evidence)).toBe(false);
    expect(within(evidence).getByRole("note").textContent).toContain(
      "Evidenz ist kein Beweis",
    );
    expect(evidence.textContent).toContain("2 Fälle");
    expect(evidence.textContent).toContain("[1.9,2.1]");
    expect(evidence.textContent).not.toContain("Formaler Beweis");
    for (const o of OPEN_OBLIGATIONS)
      expect(duties.textContent).toContain(`${o}: offen`);
    expect(duties.textContent).not.toContain("Fälle");
    expect(card.textContent).not.toMatch(/verifiziert/i);
  });

  it("marks parts without a source as not recorded", () => {
    render(<HypothesisInspectorView events={events()} />);
    const card = screen.getByLabelText("Hypothese Vermutung B");
    expect(card.textContent).toContain("Formale Versionnicht erfasst");
    expect(card.textContent).toContain(
      "Gefundene Gegenbeispiele: nicht erfasst",
    );
    expect(card.textContent).toContain("Keine Simulationsläufe verknüpft.");
  });

  it("says when a run has no hypotheses", () => {
    render(<HypothesisInspectorView events={[]} />);
    expect(screen.getByText("Keine Hypothesen in diesem Run.")).toBeDefined();
  });
});

function formalizedEvents(): EventEnvelope[] {
  seq = 0;
  return [
    ev("hypothesis.created", { hypothesis_id: "h1", statement: "n^2 >= n" }),
    ev("hypothesis.formalized", {
      hypothesis_id: "h1",
      formal_statement_id: "f1",
      lean_code: "theorem c : forall n : Nat, n <= n * n",
      domains: [{ symbol: "n", domain: "integer" }],
      preconditions: ["n >= 1"],
      related_theorems: [
        {
          name: "Nat.le_mul_self",
          relation: "IMPLIES",
          reference: {
            library: "Mathlib",
            library_version: "v4.12",
            name: "Nat.le_mul_self",
          },
        },
        { name: "Eigenes Lemma", relation: "RELATED" },
      ],
    }),
    ev("counterexample.found", {
      counterexample_id: "c1",
      formal_statement_id: "f1",
      description: "n = 0",
    }),
    ev("counterexample.found", {
      counterexample_id: "c2",
      formal_statement_id: "other",
      description: "gehört zu einer anderen Aussage",
    }),
    ev("counterexample.checked", {
      counterexample_id: "c1",
      verification_status: "VERIFIED",
      verification_result_id: "v1",
    }),
  ];
}

describe("formalized hypotheses (F-17.14)", () => {
  it("links the formal statement, domains and related theorems", () => {
    const [h] = hypothesesOf(formalizedEvents());
    expect(h?.formal).toEqual({
      statementId: "f1",
      leanCode: "theorem c : forall n : Nat, n <= n * n",
      domains: ["n: integer"],
      preconditions: ["n >= 1"],
    });
    expect(h?.theorems).toEqual([
      {
        name: "Nat.le_mul_self",
        relation: "IMPLIES",
        library: "Mathlib@v4.12",
      },
      { name: "Eigenes Lemma", relation: "RELATED", library: null },
    ]);
    // The statement is recorded, the proof is still open.
    expect(h?.obligations).toEqual(["Formaler Beweis mit Prüfnachweis"]);
  });

  it("shows a counterexample of the formal statement at its hypothesis only", () => {
    const [h] = hypothesesOf(formalizedEvents());
    expect(h?.counterexamples).toMatchObject([
      { id: "c1", description: "n = 0", check: "VERIFIED" },
    ]);
  });

  it("renders formal statement, counterexample and theorems", () => {
    render(<HypothesisInspectorView events={formalizedEvents()} />);
    const card = screen.getByLabelText("Hypothese n^2 >= n");
    expect(card.textContent).toContain("theorem c : forall n : Nat");
    expect(card.textContent).toContain("n: integer; n >= 1");
    const cx = within(card).getByRole("list", { name: "Gegenbeispiele" });
    expect(cx.textContent).toContain("n = 0: exakt geprüft");
    expect(cx.textContent).not.toContain("anderen Aussage");
    expect(
      within(card).getByRole("list", { name: "Verwandte Theoreme" })
        .textContent,
    ).toContain("Nat.le_mul_self (folgt aus der Hypothese, Mathlib@v4.12)");
    expect(card.textContent).not.toContain("nicht erfasst");
    expect(card.textContent).toContain(
      "Formaler Beweis mit Prüfnachweis: offen",
    );
  });

  it("keeps an unchecked counterexample marked as unchecked", () => {
    const list = formalizedEvents().filter(
      (e) => e.type !== "counterexample.checked",
    );
    const [h] = hypothesesOf(list);
    expect(h?.counterexamples[0]?.check).toBeNull();
  });

  it("closes the proof duty only through a recorded checker result", () => {
    const base = formalizedEvents();
    const level = (extra: Record<string, unknown>) =>
      ev("hypothesis.level.changed", {
        hypothesis_id: "h1",
        from_level: "NUMERICALLY_SUPPORTED",
        to_level: "FORMALLY_VERIFIED",
        reason: "r",
        ...extra,
      });
    expect(hypothesesOf([...base, level({})])[0]?.obligations).toEqual([
      "Formaler Beweis mit Prüfnachweis",
    ]);
    expect(
      hypothesesOf([...base, level({ verification_result_id: "v9" })])[0]
        ?.obligations,
    ).toEqual([]);
  });

  it("shows only counterexamples that name the hypothesis without a formalisation", () => {
    seq = 0;
    const list = [
      ev("hypothesis.created", { hypothesis_id: "h1", statement: "A" }),
      ev("counterexample.found", {
        counterexample_id: "c1",
        formal_statement_id: "h1",
        description: "x = 0",
      }),
      ev("counterexample.found", {
        counterexample_id: "c2",
        formal_statement_id: "other",
      }),
    ];
    const [h] = hypothesesOf(list);
    expect(h?.formal).toBeNull();
    expect(h?.counterexamples.map((c) => c.id)).toEqual(["c1"]);
    render(<HypothesisInspectorView events={list} />);
    expect(
      screen.getByRole("list", { name: "Gegenbeispiele" }).textContent,
    ).toBe("x = 0: ungeprüft");
  });
});
