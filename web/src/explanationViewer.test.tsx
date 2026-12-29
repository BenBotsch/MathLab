import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { ExplanationViewer } from "./components/ExplanationViewer";
import { MathText } from "./components/MathText";
import { nodeOfResult, rootGoal } from "./verification";
import { LOAD_HOOK_MS, loadKatex } from "./testViews";

afterEach(cleanup);

const json = (body: unknown) => new Response(JSON.stringify(body));

const event = (
  sequence: number,
  type: string,
  payload: Record<string, unknown>,
  proof_node_id: string | null = null,
) => ({
  event_id: `e${sequence}`,
  run_id: "run-1",
  sequence,
  type,
  payload,
  proof_node_id,
});

const EVENTS = [
  event(1, "proof.goal.created", { proof_node_id: "root" }),
  event(2, "proof.step.proposed", { step_id: "s1" }, "root"),
  event(3, "proof.step.verified", {
    step_id: "s1",
    verification_result_id: "r1",
  }),
  event(4, "proof.goal.created", { proof_node_id: "lem" }),
  event(5, "lemma.verified", {
    lemma_id: "lem",
    verification_result_id: "r2",
  }),
];

const paragraph = (text: string, ...references: [string, string?][]) => ({
  text,
  references: references.map(([kind, value]) => ({
    kind,
    value: value ?? null,
  })),
});

const CONTENT = {
  target: { lean_code: "theorem t : P" },
  lemmas: [{ name: "helper", verification_result_id: "r2" }],
  proofs: [
    {
      verification_result_id: "r1",
      derivation: {
        steps: [{ index: 0, text: "exact helper" }],
        premises: [{ name: "helper", type: "Q", module: null }],
      },
      explanations: [
        {
          explanation_id: "x1",
          depth: "BEGINNER",
          paragraphs: [
            paragraph("Wir zeigen $P$.", ["STATEMENT"]),
            paragraph(
              "Der Hilfssatz hilft.",
              ["STEP", "1"],
              ["STEP", "1"],
              ["LEMMA", "helper"],
            ),
            paragraph("Eine Vermutung."),
          ],
        },
      ],
    },
  ],
};

function server(events: unknown[] = EVENTS) {
  return vi.fn((input: RequestInfo | URL) => {
    const url = String(input);
    if (url.includes("/events"))
      return Promise.resolve(json(url.includes("after=0") ? events : []));
    if (url.includes("/steps/"))
      return Promise.resolve(
        json({
          goals: ["P"],
          status: "VERIFIED",
          hypotheses: [],
          premises: [],
          builds_on: [],
          closed_by: [],
          definitions: [],
        }),
      );
    if (url.endsWith("/reports/2"))
      return Promise.resolve(json({ content: CONTENT }));
    return Promise.resolve(new Response("", { status: 503 }));
  });
}

function open(summary: HTMLElement) {
  const details = summary.closest("details")!;
  details.open = true;
  fireEvent(details, new Event("toggle"));
  return details;
}

async function show(fetchFn: typeof fetch) {
  render(<ExplanationViewer runId="run-1" version={2} fetchFn={fetchFn} />);
  open(screen.getByText("Erklärungen Schritt für Schritt"));
  await screen.findByText("Eine Vermutung.");
  return screen.getAllByRole("listitem").filter((li) => li.querySelector("p"));
}

beforeAll(() => loadKatex(), LOAD_HOOK_MS);

describe("ExplanationViewer", () => {
  it("links every paragraph to its node in the proof graph", async () => {
    const fetchFn = server();
    await show(fetchFn);
    const links = await screen.findAllByRole("link", {
      name: "Knoten im Proof Graph",
    });
    expect(links).toHaveLength(3);
    for (const link of links)
      expect(link.getAttribute("href")).toBe(
        "#/active-runs?run=run-1&node=root&tab=graph",
      );
    expect(
      screen
        .getByRole("link", { name: "Knoten des Lemmas helper" })
        .getAttribute("href"),
    ).toContain("node=lem");
  });

  it("shows evidence, formulas and what is not proven", async () => {
    const fetchFn = server();
    const items = await show(fetchFn);
    expect(items[0]!.querySelector(".katex")).not.toBeNull();
    expect(screen.getByText("Nicht bewiesen: ohne Bezug.")).toBeTruthy();
    expect(screen.getByText(/nicht geprüft/)).toBeTruthy();
    open(screen.getByText("Beleg: Zielaussage"));
    expect(screen.getByText("theorem t : P")).toBeTruthy();
    open(screen.getByText("Beleg: Satz helper"));
    expect(screen.getByText("helper : Q")).toBeTruthy();
    const step = open(screen.getByText(/Beleg: Schritt 1/));
    await within(step).findByText("Ziel:", { exact: false });
  });

  it("links the root goal for a proof that names no node", async () => {
    await show(server([EVENTS[0]]));
    const links = await screen.findAllByRole("link");
    expect(links).toHaveLength(3);
    expect(links[0]!.getAttribute("href")).toContain("node=root");
    expect(rootGoal([])).toBeNull();
  });

  it("says when a depth has no text or no node is recorded", async () => {
    await show(server([]));
    expect(await screen.findAllByText(/keiner aufgezeichnet/)).not.toHaveLength(
      0,
    );
    expect(screen.queryByRole("link")).toBeNull();
    fireEvent.change(screen.getByLabelText("Erklärungstiefe"), {
      target: { value: "EXPERT" },
    });
    expect(screen.getByText(/keine Erklärung in dieser/)).toBeTruthy();
  });
});

describe("nodeOfResult", () => {
  it("takes the expansion of a searched step", () => {
    const events = [
      event(1, "proof.goal.created", { proof_node_id: "root" }),
      event(2, "proof.expansion.created", {
        expansion_id: "x",
        goal_node_id: "root",
        step_id: "s1",
      }),
      event(3, "proof.step.verified", {
        step_id: "s1",
        verification_result_id: "r1",
      }),
    ];
    expect(nodeOfResult(events as never, "r1")).toBe("x");
    expect(nodeOfResult(events as never, "r9")).toBeNull();
  });
});

describe("MathText", () => {
  it("leaves prices and code alone", () => {
    const { container } = render(
      <MathText text={"5$ und 6$, `$x$`, \\(y\\)\n~~~\n$z$\n~~~"} />,
    );
    expect(container.querySelectorAll(".katex")).toHaveLength(1);
    expect(container.querySelector("code")?.textContent).toBe("$x$");
  });
});
