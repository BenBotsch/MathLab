import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { EventEnvelope } from "./api";
import { NodeInspectorView } from "./components/NodeInspector";
import { WhyValid } from "./components/nodeInspector/WhyValid";
import { verifiedResults } from "./verification";

afterEach(cleanup);

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status });

const justification = (index: number) => ({
  verification_result_id: "r1",
  index,
  tactic: "t",
  text: index === 0 ? "intro h" : "exact h",
  goals: ["P"],
  status: "VERIFIED",
  hypotheses:
    index === 0 ? [] : [{ name: "h", type: "P", status: "INTRODUCED" }],
  premises:
    index === 0
      ? []
      : [
          {
            name: "sorryAx",
            type: "T",
            module: null,
            cited: true,
            status: "NOT_VERIFIED",
          },
        ],
  builds_on:
    index === 0
      ? []
      : [{ index: 0, tactic: "t", text: "intro h", status: "VERIFIED" }],
  closed_by: [],
  definitions: [{ name: "Even", type: "Nat → Prop", doc: null }],
});

function server(proofs: unknown[], versions = [{ version: 2 }]) {
  return vi.fn((input: RequestInfo | URL) => {
    const url = String(input);
    const step = /\/steps\/(\d+)$/.exec(url);
    if (step) return Promise.resolve(json(justification(Number(step[1]))));
    if (url.endsWith("/reports"))
      return Promise.resolve(json({ run_id: "run-1", reports: versions }));
    return Promise.resolve(json({ content: { proofs } }));
  });
}

const PROOF = {
  verification_result_id: "r1",
  derivation: {
    steps: [
      { index: 0, text: "intro h" },
      { index: 1, text: "exact h" },
    ],
  },
};

const show = (fetchFn: typeof fetch, resultIds = ["r1"]) =>
  render(<WhyValid runId="run-1" resultIds={resultIds} fetchFn={fetchFn} />);

function open(summary: HTMLElement) {
  const details = summary.closest("details")!;
  details.open = true;
  fireEvent(details, new Event("toggle"));
  return details;
}

describe("WhyValid", () => {
  it("expands a step to its premises, earlier steps and definitions", async () => {
    const fetchFn = server([PROOF]);
    show(fetchFn);
    expect(fetchFn).not.toHaveBeenCalled();
    open(screen.getByText("Belege anzeigen"));
    const step = open(await screen.findByText("exact h"));
    const view = within(step);
    await view.findByText("Verwendete Sätze");
    expect(view.getByText("sorryAx : T").closest("li")?.textContent).toContain(
      "nicht verifiziert",
    );
    expect(view.getByText("h : P").closest("li")?.textContent).toContain(
      "im Beweis eingeführt",
    );
    open(view.getByText("Definitionen des ganzen Beweises"));
    expect(view.getByText("Even : Nat → Prop")).toBeTruthy();
    const earlier = open(view.getByText("intro h").closest("summary")!);
    await within(earlier).findByText("Ziel:", { exact: false });
  });

  it("marks a step without evidence as not verified", async () => {
    const unverified = server([PROOF]);
    show(unverified, []);
    expect(screen.getByText(/kein geprüfter Beweisschritt/)).toBeTruthy();
    expect(unverified).not.toHaveBeenCalled();
    cleanup();
    for (const [fetchFn, reason] of [
      [server([], []), /noch keinen Bericht/],
      [server([PROOF]), /keine\s+Herleitung/],
      [server([{ verification_result_id: "r2" }]), /keine\s+Herleitung/],
    ] as const) {
      show(fetchFn, ["r2"]);
      open(screen.getByText("Belege anzeigen"));
      expect((await screen.findByText(reason)).textContent).toContain(
        "gelten als nicht verifiziert",
      );
      cleanup();
    }
  });

  it("offers a retry when the report cannot be loaded", async () => {
    show(vi.fn(() => Promise.resolve(json({}, 500))));
    open(screen.getByText("Belege anzeigen"));
    fireEvent.click(
      await screen.findByRole("button", { name: "Erneut laden" }),
    );
    expect(
      await screen.findByRole("button", { name: "Erneut laden" }),
    ).toBeTruthy();
  });
});

describe("reloading and wiring", () => {
  it("loads a report that was written after the panel was opened", async () => {
    const versions: { version: number }[] = [];
    show(server([PROOF], versions));
    open(screen.getByText("Belege anzeigen"));
    await screen.findByText(/noch keinen Bericht/);
    versions.push({ version: 1 });
    fireEvent.click(screen.getByRole("button", { name: "Erneut laden" }));
    expect(await screen.findByText("exact h")).toBeTruthy();
  });

  it("is shown by the inspector for the verified step of the node", async () => {
    const event = (type: string, payload: Record<string, unknown>) =>
      ({
        event_id: type,
        sequence: 1,
        occurred_at: "2026-01-01T00:00:00Z",
        type,
        payload,
        proof_node_id: "goal",
      }) as unknown as EventEnvelope;
    render(
      <NodeInspectorView
        runId="run-1"
        nodeId="goal"
        fetchFn={server([PROOF])}
        onSeek={() => {}}
        events={[
          event("proof.goal.created", { proof_node_id: "goal", goal: "P" }),
          event("proof.step.proposed", { step_id: "s1" }),
          event("proof.step.verified", {
            step_id: "s1",
            verification_result_id: "r1",
          }),
        ]}
      />,
    );
    open(screen.getByText("Belege anzeigen"));
    expect(await screen.findByText("exact h")).toBeTruthy();
  });
});

describe("verifiedResults", () => {
  it("finds steps of an expansion and steps proposed at the node", () => {
    const event = (
      type: string,
      payload: Record<string, unknown>,
      node?: string,
    ) => ({ type, payload, proof_node_id: node }) as unknown as EventEnvelope;
    const events = [
      event("proof.expansion.created", { expansion_id: "x", step_id: "s1" }),
      event("proof.step.proposed", { step_id: "s2" }, "goal"),
      event("proof.step.proposed", { step_id: "s3" }, "goal"),
      event("proof.step.proposed", { step_id: "s4" }, "other"),
      event("proof.step.verified", {
        step_id: "s1",
        verification_result_id: "r1",
      }),
      event("proof.step.rejected", { step_id: "s2" }),
      event("proof.step.verified", {
        step_id: "s3",
        verification_result_id: "r3",
      }),
      event("proof.step.verified", {
        step_id: "s4",
        verification_result_id: "r4",
      }),
    ];
    expect(verifiedResults(events, "goal")).toEqual(["r3"]);
    expect(verifiedResults(events, "x")).toEqual(["r1"]);
  });
});
