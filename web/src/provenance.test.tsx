import {
  cleanup,
  fireEvent,
  render,
  screen,
  within,
} from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { waitFor } from "@testing-library/react";
import type { EventEnvelope } from "./api";
import { NodeInspectorView } from "./components/NodeInspector";
import { nodeLemmas } from "./provenance";
import { eventsUntil } from "./replay";

let sequence = 0;

function envelope(
  type: string,
  payload: Record<string, unknown>,
): EventEnvelope {
  sequence += 1;
  return {
    event_id: `e${sequence}`,
    sequence,
    timestamp: "2026-11-29T12:00:00Z",
    type,
    schema_version: 1,
    run_id: "run-1",
    trace_id: "t",
    payload,
  };
}

function events(): EventEnvelope[] {
  sequence = 0;
  return [
    envelope("proof.goal.created", {
      proof_node_id: "root",
      goal: "⊢ a + b = b + a",
    }),
    envelope("proof.expansion.created", {
      expansion_id: "x1",
      goal_node_id: "root",
      action_kind: "TACTIC",
      action: "exact Nat.add_comm a b",
      step_id: "s1",
    }),
    envelope("proof.step.proposed", {
      step_id: "s1",
      tactic: "exact Nat.add_comm a b",
      state_before_fingerprint: "fp",
      library_references: [
        { library: "Mathlib", library_version: "v4.9.0", name: "Nat.add_comm" },
      ],
      sources: [{ kind: "AGENT", identifier: "prover-1" }],
    }),
    envelope("lemma.discovered", { lemma_id: "l1", name: "helper" }),
    envelope("lemma.discovered", { lemma_id: "l2", name: "other" }),
    envelope("proof.relation.added", {
      relation: "DEPENDS_ON",
      source_id: "x1",
      target_node_id: "l1",
    }),
    envelope("lemma.verified", {
      lemma_id: "l1",
      verification_result_id: "vr",
    }),
  ];
}

afterEach(cleanup);

describe("nodeLemmas", () => {
  it("lists library theorems with version, step sources and linked lemmas", () => {
    expect(
      nodeLemmas(events(), "x1").map((e) => [
        e.kind,
        e.name,
        e.source,
        e.status,
        e.sequence,
      ]),
    ).toEqual([
      ["LIBRARY", "Nat.add_comm", "Mathlib@v4.9.0", "UNVERIFIED", 3],
      ["SOURCE", "prover-1", "AGENT", "UNVERIFIED", 3],
      ["LEMMA", "helper", null, "VERIFIED", 4],
    ]);
  });

  it("takes the verification status of a lemma only from lemma.verified", () => {
    const lemma = (evs: readonly EventEnvelope[]) =>
      nodeLemmas(evs, "x1").find((e) => e.kind === "LEMMA")!.status;
    expect(lemma(eventsUntil(events(), 6))).toBe("UNVERIFIED");
    expect(nodeLemmas(events(), "root")).toEqual([]);
  });
});

describe("LemmaProvenanceView", () => {
  it("marks every lemma with a source or as without source and jumps to the timeline", () => {
    const onSeek = vi.fn();
    render(<NodeInspectorView events={events()} nodeId="x1" onSeek={onSeek} />);
    const section = screen.getByRole("region", {
      name: "Lemmata und Provenienz",
    });
    const items = within(section)
      .getAllByRole("listitem")
      .filter((li) => li.parentElement?.classList.contains("lemma-list"));
    expect(items).toHaveLength(3);
    for (const item of items)
      expect(/Quelle |ohne Quelle/.test(item.textContent ?? "")).toBe(true);
    expect(within(section).getByText("ohne Quelle")).toBeTruthy();
    expect(within(section).getByText("Mathlib@v4.9.0")).toBeTruthy();
    fireEvent.click(within(items[2]!).getByRole("button"));
    expect(onSeek).toHaveBeenCalledWith(4);
  });
});

describe("lemma recheck (F-20.15)", () => {
  function server() {
    const sent: Record<string, unknown>[] = [];
    const fetchFn = (async (_url: string, init?: RequestInit) => {
      if (init?.method === "POST") {
        sent.push(JSON.parse(String(init.body)) as Record<string, unknown>);
        return new Response(JSON.stringify({ state_version: 8 }), {
          status: 200,
        });
      }
      return new Response(JSON.stringify({ state_version: 7 }), {
        status: 200,
      });
    }) as typeof fetch;
    return { sent, fetchFn };
  }

  const section = () =>
    screen.getByRole("region", { name: "Lemmata und Provenienz" });

  it("sends lemma.recheck and shows old and new result side by side after the event", async () => {
    const { sent, fetchFn } = server();
    const evs = events();
    const { rerender } = render(
      <NodeInspectorView
        events={evs}
        nodeId="x1"
        runId="run-1"
        fetchFn={fetchFn}
      />,
    );
    fireEvent.click(
      within(section()).getByRole("button", { name: "Erneut überprüfen" }),
    );
    await waitFor(() =>
      expect(within(section()).getByRole("status").textContent).toContain(
        "angefordert",
      ),
    );
    expect(sent).toEqual([
      expect.objectContaining({
        type: "lemma.recheck",
        expected_state_version: 7,
        parameters: { lemma_id: "l1" },
      }),
    ]);
    // The acknowledgement alone adds no result; only the following event does.
    expect(
      within(
        within(section()).getByRole("list", { name: "Prüfergebnisse" }),
      ).getAllByRole("listitem"),
    ).toHaveLength(1);
    rerender(
      <NodeInspectorView
        events={[
          ...evs,
          envelope("lemma.recheck.requested", { lemma_id: "l1" }),
          envelope("lemma.verified", {
            lemma_id: "l1",
            verification_result_id: "vr2",
          }),
        ]}
        nodeId="x1"
        runId="run-1"
        fetchFn={fetchFn}
      />,
    );
    const results = within(
      within(section()).getByRole("list", { name: "Prüfergebnisse" }),
    ).getAllByRole("listitem");
    expect(results.map((r) => r.textContent)).toEqual([
      "✓ Prüfergebnis vr (#7)",
      "✓ Prüfergebnis vr2 (#9)",
    ]);
  });

  it("shows a rejection and offers no recheck without run or verification", async () => {
    const fetchFn = (async (_url: string, init?: RequestInit) =>
      init?.method === "POST"
        ? new Response(
            JSON.stringify({ type: "CONFLICT", detail: "run has ended" }),
            { status: 409 },
          )
        : new Response(JSON.stringify({ state_version: 7 }), {
            status: 200,
          })) as typeof fetch;
    render(
      <NodeInspectorView
        events={events()}
        nodeId="x1"
        runId="run-1"
        fetchFn={fetchFn}
      />,
    );
    fireEvent.click(
      within(section()).getByRole("button", { name: "Erneut überprüfen" }),
    );
    await waitFor(() =>
      expect(within(section()).getByRole("alert")).toBeTruthy(),
    );
    cleanup();
    render(<NodeInspectorView events={events()} nodeId="x1" />);
    expect(
      within(section()).queryByRole("button", { name: "Erneut überprüfen" }),
    ).toBeNull();
    cleanup();
    render(
      <NodeInspectorView
        events={eventsUntil(events(), 6)}
        nodeId="x1"
        runId="run-1"
      />,
    );
    expect(
      within(section()).queryByRole("button", { name: "Erneut überprüfen" }),
    ).toBeNull();
  });
});
