import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, beforeAll, describe, expect, it } from "vitest";
import { App } from "./App";
import type {
  KnowledgeGraphResponse,
  KnowledgeObject,
  MethodExperienceResponse,
} from "./api";
import { listObjects, searchObjects } from "./knowledgeLists";
import { LOAD_HOOK_MS, loadViews } from "./testViews";

afterEach(cleanup);

const object = (
  id: string,
  object_class: KnowledgeObject["object_class"],
  name: string,
  over: Partial<KnowledgeObject> = {},
): KnowledgeObject => ({
  object_id: id,
  object_class,
  name,
  content: {},
  source_id: "run-7",
  proof_artifact_id: null,
  verification_status: "VERIFIED",
  created_at: "2026-12-03T12:00:00Z",
  trust_level: "VERIFIED",
  quarantined: false,
  ...over,
});

const graph: KnowledgeGraphResponse = {
  objects: [
    object("l2", "Lemma", "Sum of evens"),
    object("t1", "Theorem", "Euclid", { verification_status: "OPEN" }),
    object("l1", "Lemma", "Parity", {
      trust_level: "PLAUSIBLE",
      quarantined: true,
    }),
    object("m1", "ProofMethod", "Induction"),
    object("d1", "Definition", "Even"),
    object("t2", "Theorem", "Nat.add_zero", {
      content: { library: "Init" },
      verification_status: "OPEN",
    }),
  ],
  edges: [],
  domains: {},
} as KnowledgeGraphResponse;

const statistics: MethodExperienceResponse = {
  problem_class: null,
  problem_classes: [],
  methods: [],
};

const backend: typeof fetch = async (input) =>
  new Response(
    JSON.stringify(
      String(input).includes("/methods/experience") ? statistics : graph,
    ),
    { status: 200 },
  );

beforeAll(
  () => loadViews("#/active-runs?run=a1", "#/theorems", "#/methods"),
  LOAD_HOOK_MS,
);

describe("lists of theorems, lemmas and methods (F-21.11)", () => {
  it("selects the classes of a list and sorts by name", () => {
    expect(listObjects(graph, "theorems").map((o) => o.name)).toEqual([
      "Euclid",
      "Parity",
      "Sum of evens",
    ]);
    expect(listObjects(graph, "methods").map((o) => o.name)).toEqual([
      "Induction",
    ]);
  });

  it("searches name, status and source by every word", () => {
    const rows = listObjects(graph, "theorems");
    expect(searchObjects(rows, "open euclid").map((o) => o.name)).toEqual([
      "Euclid",
    ]);
    expect(searchObjects(rows, "run-7")).toHaveLength(3);
    expect(searchObjects(rows, "nothing")).toEqual([]);
  });

  it("shows verification status and source of every lemma", async () => {
    render(<App fetchFn={backend} />);
    fireEvent.click(screen.getByRole("button", { name: "Theorems & Lemmas" }));
    const table = await screen.findByRole("table");
    const rows = within(table).getAllByRole("row").slice(1);
    expect(rows).toHaveLength(3);
    for (const row of rows) {
      const cells = within(row).getAllByRole("cell");
      expect(["Verifiziert", "Offen"]).toContain(cells[2]?.textContent);
      expect(cells[4]?.textContent).toBe("run-7");
    }
    expect(table.textContent).toContain("Plausibel (in Quarantäne)");
    fireEvent.change(
      screen.getByRole("searchbox", { name: "Theorems & Lemmas durchsuchen" }),
      { target: { value: "parity" } },
    );
    expect(within(screen.getByRole("table")).getAllByRole("row")).toHaveLength(
      2,
    );
  });

  it("lists proof methods above their experience statistics", async () => {
    render(<App fetchFn={backend} />);
    fireEvent.click(screen.getByRole("button", { name: "Methods" }));
    expect(await screen.findByText("Induction")).toBeTruthy();
    expect(
      screen.getByRole("region", { name: "Erfahrungsstatistik" }),
    ).toBeTruthy();
  });

  it("starts each list with an empty search", async () => {
    render(<App fetchFn={backend} />);
    fireEvent.click(screen.getByRole("button", { name: "Theorems & Lemmas" }));
    await screen.findByRole("table");
    fireEvent.change(screen.getByRole("searchbox"), {
      target: { value: "parity" },
    });
    fireEvent.click(screen.getByRole("button", { name: "Methods" }));
    expect(await screen.findByText("Induction")).toBeTruthy();
    expect(screen.getByRole<HTMLInputElement>("searchbox").value).toBe("");
  });

  it("reports a failing backend", async () => {
    const down: typeof fetch = async () =>
      new Response(JSON.stringify({ error: "x", message: "kaputt" }), {
        status: 500,
      });
    render(<App fetchFn={down} />);
    fireEvent.click(screen.getByRole("button", { name: "Methods" }));
    // The list and the statistics load separately and both report the failure.
    const alerts = await screen.findAllByRole("alert");
    expect(alerts.length).toBeGreaterThan(0);
    for (const alert of alerts) expect(alert.textContent).toContain("kaputt");
  });
});
