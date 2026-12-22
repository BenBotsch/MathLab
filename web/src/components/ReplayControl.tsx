import { useMemo } from "react";
import type { EventEnvelope } from "../api";
import { AGENT_STATUS_LABEL } from "../agents";
import { reconstruct } from "../replay";
import { describeEvent } from "../timeline";
import { Button } from "./ui/Button";
import { Field } from "./ui/Field";

/**
 * Time slider of UI §9.1 (F-19.06). It moves through the stored events of a run; `at` is the
 * shown sequence, `null` follows the live run. Below the slider the reconstructed state of
 * UI §9.2 at that point is listed. Changing the point only reports it through `onSeek`; the
 * workspace passes it to every view, so all views show the same point in time.
 */
export function ReplayControl({
  runId,
  events,
  at,
  onSeek,
}: {
  runId: string;
  events: readonly EventEnvelope[];
  at: number | null;
  onSeek: (sequence: number | null) => void;
}) {
  const last = events.at(-1)?.sequence ?? 0;
  const shown = at ?? last;
  const state = useMemo(
    () => reconstruct(runId, events, at),
    [runId, events, at],
  );
  const current = events.find((e) => e.sequence === state.sequence);
  const position = `${at === null ? "Live" : "Historisch"} · Sequenz ${shown} von ${last}${
    current ? ` · ${describeEvent(current).text}` : ""
  }`;
  return (
    <section className="replay" aria-label="Replay">
      <div className="replay-bar">
        <Field label="Zeitpunkt">
          <input
            type="range"
            min={0}
            max={last}
            step={1}
            value={shown}
            aria-valuetext={`Sequenz ${shown} von ${last}`}
            onChange={(e) => {
              const value = Number(e.target.value);
              onSeek(value >= last ? null : value);
            }}
          />
        </Field>
        <span className="replay-position" aria-live="polite" title={position}>
          {position}
        </span>
        <Button disabled={at === null} onClick={() => onSeek(null)}>
          Live
        </Button>
      </div>
      {at !== null && (
        <details className="replay-details">
          <summary>Rekonstruierter Zustand</summary>
          <dl className="replay-state" aria-label="Rekonstruierter Zustand">
            <dt>Agenten</dt>
            <dd>
              {state.agents.length === 0
                ? "–"
                : state.agents
                    .map((a) => `${a.agentId}: ${AGENT_STATUS_LABEL[a.status]}`)
                    .join(", ")}
            </dd>
            <dt>Offene Teilziele</dt>
            <dd>{state.openGoals.length}</dd>
            <dt>Verifizierte Teilziele</dt>
            <dd>{state.verifiedGoals.length}</dd>
            <dt>Hypothesen</dt>
            <dd>{state.hypotheses.join("; ") || "–"}</dd>
            <dt>Fehler</dt>
            <dd>{state.failures.map((f) => f.text).join("; ") || "–"}</dd>
            <dt>Gegenbeispiele</dt>
            <dd>
              {state.counterexamples.map((c) => c.text).join("; ") || "–"}
            </dd>
            <dt>Modelle und Tools</dt>
            <dd>
              {[...Object.values(state.models), ...state.tools].join(", ") ||
                "–"}
            </dd>
            <dt>Ressourcen</dt>
            <dd>
              {state.budget === null
                ? "–"
                : `${state.budget.modelCalls} Modellaufrufe, ${
                    state.budget.tokens ?? "–"
                  } Tokens, ${state.budget.runtimeSeconds} s`}
            </dd>
          </dl>
        </details>
      )}
    </section>
  );
}
