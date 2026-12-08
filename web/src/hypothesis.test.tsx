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
