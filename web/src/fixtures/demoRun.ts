import type { EventEnvelope } from "../api";

/**
 * Demo run with the example history of UI §9.1 (F-19.06): problem read in, three strategies,
 * agents started, base case verified, new branch for the induction step, verification error
 * with a missing hypothesis, successful repair. `MOMENTS` maps each row of the table to the
 * last sequence of that moment.
 */
export const DEMO_RUN = "demo-run";

const START = Date.parse("2026-11-29T10:00:00Z");

const ROOT = "node-root";
const BASE = "node-base";
const STEP = "node-step";
const ATTEMPT = "attempt-1";

type Raw = [
  seconds: number,
  type: string,
  payload: Record<string, unknown>,
  extra?: Partial<EventEnvelope>,
];

const RAW: readonly Raw[] = [
  // 00:00 Problem eingelesen
  [
    0,
    "problem.created",
    { problem_id: "p1", title: "Summe der ersten n ungeraden Zahlen" },
  ],
  // 00:12 Strategien erzeugt: drei Varianten
  [12, "strategy.selected", { method: "induction" }],
  [12, "strategy.selected", { method: "telescoping" }],
  [12, "strategy.selected", { method: "direct" }],
  // 00:25 Agenten gestartet
  [
    25,
    "agent.started",
    { agent_id: "planner", execution_id: "x1", model: "claude-test" },
    { agent_id: "planner" },
  ],
  [
    25,
    "agent.started",
    { agent_id: "tactic", execution_id: "x2", model: "claude-test" },
    { agent_id: "tactic" },
  ],
  [
    25,
    "proof.goal.created",
    { proof_node_id: ROOT, goal: "∑ (2i+1) = n²" },
    { agent_id: "planner" },
  ],
  [
    25,
    "proof.goal.created",
    { proof_node_id: BASE, goal: "n = 0", parent_node_id: ROOT },
    { agent_id: "planner" },
  ],
  // 00:42 Basisfall verifiziert
  [
    42,
    "proof.step.proposed",
    { step_id: "s1", attempt_id: ATTEMPT, tactic: "simp" },
    { agent_id: "tactic", proof_node_id: BASE },
  ],
  [
    42,
    "proof.step.verified",
    { step_id: "s1", verification_result_id: "vr1" },
    { agent_id: "tactic", proof_node_id: BASE },
  ],
  // 00:44 Neuer Zweig: Induktionsschritt wird zerlegt
  [44, "proof.branch.created", { branch_id: "b2" }, { agent_id: "planner" }],
  [
    44,
    "proof.goal.created",
    { proof_node_id: STEP, goal: "n → n+1", parent_node_id: ROOT },
    { agent_id: "planner" },
  ],
  // 00:53 Verifikationsfehler: fehlende Voraussetzung
  [
    53,
    "proof.step.proposed",
    { step_id: "s2", attempt_id: ATTEMPT, tactic: "ring" },
    { agent_id: "tactic", proof_node_id: STEP },
  ],
  [
    53,
    "proof.step.rejected",
    { step_id: "s2", failure_code: "MISSING_LEMMA" },
    { agent_id: "tactic", proof_node_id: STEP },
  ],
  [
    53,
    "hypothesis.created",
    { hypothesis_id: "h1", statement: "Induktionsvoraussetzung fehlt" },
    { agent_id: "planner" },
  ],
  // 01:05 Reparatur erfolgreich: Ziel formal geprüft
  [
    65,
    "proof.step.proposed",
    { step_id: "s3", attempt_id: ATTEMPT, tactic: "rw [ih]; ring" },
    { agent_id: "tactic", proof_node_id: STEP },
  ],
  [
    65,
    "proof.step.verified",
    { step_id: "s3", verification_result_id: "vr2" },
    { agent_id: "tactic", proof_node_id: STEP },
  ],
  [
    65,
    "proof.step.proposed",
    { step_id: "s4", attempt_id: ATTEMPT, tactic: "induction n" },
    { agent_id: "tactic", proof_node_id: ROOT },
  ],
  [
    65,
    "proof.step.verified",
    { step_id: "s4", verification_result_id: "vr3" },
    { agent_id: "tactic", proof_node_id: ROOT },
  ],
  [
    65,
    "proof.completed",
    { attempt_id: ATTEMPT, verification_result_id: "vr3" },
  ],
];

export const DEMO_EVENTS: readonly EventEnvelope[] = RAW.map(
  ([seconds, type, payload, extra], i) => ({
    event_id: `demo-${i + 1}`,
    sequence: i + 1,
    timestamp: new Date(START + seconds * 1000).toISOString(),
    type,
    schema_version: 1,
    run_id: DEMO_RUN,
    trace_id: "demo-trace",
    payload,
    ...extra,
  }),
);

/** Last sequence of each moment of the UI §9.1 table. */
export const MOMENTS = {
  problemRead: 1,
  strategies: 4,
  agentsStarted: 8,
  baseVerified: 10,
  newBranch: 12,
  verificationError: 15,
  repaired: 20,
} as const;

export const NODES = { ROOT, BASE, STEP } as const;
