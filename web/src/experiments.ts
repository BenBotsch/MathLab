import type { EventEnvelope } from "./api";

type Json = Record<string, unknown>;

const obj = (value: unknown): Json | null =>
  value !== null && typeof value === "object" && !Array.isArray(value)
    ? (value as Json)
    : null;

const str = (value: unknown): string | null =>
  typeof value === "string" && value !== "" ? value : null;

/** A rejected step of an attempt with its failure class (ARCH §9.3). */
export interface AttemptFailure {
  readonly stepId: string;
  readonly failureCode: string | null;
  readonly message: string;
}

/**
 * One proof attempt across runs (ARCH §14.1 Experiment Explorer; F-19.10), folded from
 * `proof.attempt.started`, its steps and `proof.attempt.finished`. `setup` and `outcome` keep
 * the payloads as stored, so every mandatory field of F-09.02 stays visible.
 */
export interface Attempt {
  readonly attemptId: string;
  readonly runId: string;
  readonly parentAttemptId: string | null;
  readonly agentId: string | null;
  readonly strategyId: string | null;
  readonly startedAt: string;
  readonly start: Json;
  readonly setup: Json | null;
  /** `proof.attempt.finished` payload; `null` while the attempt runs. */
  readonly outcome: Json | null;
  readonly tactics: readonly string[];
  readonly verifiedSteps: number;
  readonly failures: readonly AttemptFailure[];
  /** Tools the attempt's agent called while it ran. */
  readonly tools: readonly string[];
}

/** Attempts of one run in order of their start. */
export function foldAttempts(events: readonly EventEnvelope[]): Attempt[] {
  const attempts = new Map<string, Attempt>();
  const stepAttempt = new Map<string, string>();
  const running = new Map<string, string>(); // agent id -> open attempt id
  const update = (
    id: string | undefined,
    patch: (a: Attempt) => Partial<Attempt>,
  ) => {
    const old = id === undefined ? undefined : attempts.get(id);
    if (old && id !== undefined) attempts.set(id, { ...old, ...patch(old) });
  };
  for (const event of events) {
    const p = event.payload;
    switch (event.type) {
      case "proof.attempt.started": {
        const id = str(p.attempt_id);
        if (id === null) break;
        const agentId = str(p.agent_id);
        attempts.set(id, {
          attemptId: id,
          runId: event.run_id,
          parentAttemptId: str(p.parent_attempt_id),
          agentId,
          strategyId: str(p.strategy_id),
          startedAt: event.timestamp,
          start: p,
          setup: obj(p.setup),
          outcome: null,
          tactics: [],
          verifiedSteps: 0,
          failures: [],
          tools: [],
        });
        if (agentId !== null) running.set(agentId, id);
        break;
      }
      case "proof.step.proposed": {
        const step = str(p.step_id);
        const id = str(p.attempt_id);
        if (step === null || id === null) break;
        stepAttempt.set(step, id);
        const tactic = str(p.tactic);
        if (tactic !== null)
          update(id, (a) => ({ tactics: [...a.tactics, tactic] }));
        break;
      }
      case "proof.step.verified": {
        // Counted only with the checker's result (invariant "Kein VERIFIED ohne Prüfnachweis").
        const step = str(p.step_id);
        if (step !== null && str(p.verification_result_id) !== null)
          update(stepAttempt.get(step), (a) => ({
            verifiedSteps: a.verifiedSteps + 1,
          }));
        break;
      }
      case "proof.step.rejected": {
        const step = str(p.step_id);
        if (step === null) break;
        const failure: AttemptFailure = {
          stepId: step,
          failureCode: str(p.failure_code),
          message: str(p.message) ?? "",
        };
        update(stepAttempt.get(step), (a) => ({
          failures: [...a.failures, failure],
        }));
        break;
      }
      case "agent.tool.called": {
        const tool = str(p.tool);
        const agent = event.agent_id ?? str(p.agent_id);
        const id = agent === null ? undefined : running.get(agent);
        if (tool !== null)
          update(id, (a) =>
            a.tools.includes(tool) ? {} : { tools: [...a.tools, tool] },
          );
        break;
      }
      case "proof.attempt.finished": {
        const id = str(p.attempt_id);
        if (id === null) break;
        update(id, () => ({ outcome: p }));
        for (const [agent, open] of running)
          if (open === id) running.delete(agent);
        break;
      }
    }
  }
  return [...attempts.values()];
}

/**
 * Attempts matching `query`: an attempt or run ID (also a prefix), an agent, a strategy, a
 * model, a tactic or a failure class. An empty query keeps every attempt.
 */
export function searchAttempts(
  attempts: readonly Attempt[],
  query: string,
): Attempt[] {
  const q = query.trim().toLowerCase();
  if (q === "") return [...attempts];
  return attempts.filter((a) => {
    const model = obj(a.setup?.model);
    const fields = [
      a.attemptId,
      a.runId,
      a.agentId,
      a.strategyId,
      str(model?.name),
      str(model?.prompt_version),
      ...a.tactics,
      ...a.failures.map((f) => f.failureCode),
    ];
    return fields.some(
      (f) => f !== null && f !== undefined && f.toLowerCase().includes(q),
    );
  });
}
