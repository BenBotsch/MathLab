import { describe, expect, it } from "vitest";
import type { EventEnvelope, ProofGraphResponse } from "./api";
import { applyGraphDelta } from "./proofGraph";
import { emptyProjection, project } from "./state";
import { describeEvent } from "./timeline";

const RUN = "00000000-0000-4000-8000-000000000001";

function envelope(
  sequence: number,
  type: string,
  payload: Record<string, unknown> = {},
  proofNodeId: string | null = null,
): EventEnvelope {
  return {
    event_id: `00000000-0000-4000-8000-${String(sequence).padStart(12, "0")}`,
    sequence,
    timestamp: "2026-12-28T12:00:00Z",
    type,
    schema_version: 1,
    run_id: RUN,
    trace_id: "00000000-0000-4000-8000-0000000000ff",
    proof_node_id: proofNodeId,
    payload,
  };
}

const HISTORY: EventEnvelope[] = [
  envelope(1, "proof.goal.created", { proof_node_id: "n1", goal: "g" }),
  envelope(2, "proof.step.proposed", { step_id: "s1", tactic: "simp" }, "n1"),
  envelope(3, "proof.step.verified", {
    step_id: "s1",
    verification_result_id: "r1",
  }),
  envelope(4, "lemma.verified", {
    lemma_id: "l1",
    verification_result_id: "r2",
  }),
  envelope(5, "proof.completed", { verification_result_id: "r1" }),
  envelope(6, "agent.result.reported", {
    message: {
      verification: { base: "VERIFIED" },
      verification_result_ids: { base: "r1" },
    },
  }),
];

const REVOCATION = envelope(7, "proof.verification.revoked", {
  verification_result_id: "r1",
  reason: "the recheck rejects the proof",
});

const start = () => emptyProjection(RUN);

describe("withdrawn verification results", () => {
  it.each([
    ["one batch", [[...HISTORY, REVOCATION]]],
    ["a later batch", [HISTORY, [REVOCATION]]],
  ])("takes the verdicts back when they arrive in %s", (_, batches) => {
    const projection = batches.reduce(project, start());

    expect(projection.events.map((e) => e.type)).toEqual([
      "proof.goal.created",
      "proof.step.proposed",
      "proof.step.verified.withdrawn",
      "lemma.verified",
      "proof.completed.withdrawn",
      "agent.result.reported",
      "proof.verification.revoked",
    ]);
    expect(projection.steps).toEqual({ s1: "OPEN" });
    expect(projection.lastSequence).toBe(7);
    expect(projection.events[5]?.payload).toMatchObject({
      message: { verification: { base: "UNRESOLVED" } },
    });
  });

  it("opens the goal of a live proof graph", () => {
    const empty: ProofGraphResponse = {
      run_id: RUN,
      sequence: 0,
      graph: { nodes: {}, steps: {}, attempts: {} },
    };
    const before = HISTORY.reduce(applyGraphDelta, empty);
    expect(before.graph.nodes?.["n1"]?.status).toBe("VERIFIED");

    const after = applyGraphDelta(before, REVOCATION);

    expect(after.graph.nodes?.["n1"]?.status).toBe("WAITING");
    expect(after.graph.steps?.["s1"]).toMatchObject({
      verification: "OPEN",
      verification_result_id: null,
    });
  });

  it("keeps a step that another result still verifies", () => {
    const empty: ProofGraphResponse = {
      run_id: RUN,
      sequence: 0,
      graph: { nodes: {}, steps: {}, attempts: {} },
    };
    const twice = [
      ...HISTORY,
      envelope(7, "proof.step.verified", {
        step_id: "s1",
        verification_result_id: "r3",
      }),
      envelope(8, "proof.verification.revoked", {
        verification_result_id: "r3",
      }),
    ];

    const after = twice.reduce(applyGraphDelta, empty);

    expect(after.graph.nodes?.["n1"]?.status).toBe("VERIFIED");
    expect(after.graph.steps?.["s1"]).toMatchObject({
      verification: "VERIFIED",
      verification_result_id: "r1",
      verified_by: ["r1"],
    });
  });

  it("keeps the verdict in the timeline as withdrawn", () => {
    const { events } = project(start(), [...HISTORY, REVOCATION]);

    expect(events[2] && describeEvent(events[2])).toEqual({
      severity: "warning",
      text: "Zurückgenommen: Schritt formal bestätigt",
    });
    expect(describeEvent(REVOCATION).text).toBe(
      "Prüfergebnis zurückgenommen: the recheck rejects the proof",
    );
  });
});
