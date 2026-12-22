import { useEffect, useState } from "react";
import {
  executionSpans,
  executionTraceIds,
  spanDurationMs,
  type ExecutionSpan,
} from "../agentTrace";
import { ApiRequestError, getTrace, type EventEnvelope } from "../api";

type State =
  | { kind: "loading" }
  | { kind: "unavailable" }
  | { kind: "failed" }
  | { kind: "loaded"; spans: ExecutionSpan[] };

/**
 * Technical trace of one agent execution (UI §17.1; F-18.05): its spans from the span archive
 * (F-23.04). A span that names a proof node opens that node in the inspector. `version` reloads
 * the spans when new events arrive.
 */
export function AgentTraceSpans({
  runId,
  executionId,
  events,
  onSelectNode,
  fetchFn = fetch,
}: {
  runId: string;
  executionId: string;
  events: readonly EventEnvelope[];
  onSelectNode: (nodeId: string) => void;
  fetchFn?: typeof fetch;
}) {
  const traceIds = executionTraceIds(events, executionId).join(",");
  const [state, setState] = useState<State>({ kind: "loading" });
  useEffect(() => {
    let active = true;
    const ids = traceIds === "" ? [] : traceIds.split(",");
    setState({ kind: "loading" });
    Promise.all(ids.map((id) => getTrace(runId, id, fetchFn)))
      .then((views) => {
        if (!active) return;
        const spans = views.flatMap((v) => v.spans);
        setState({ kind: "loaded", spans: executionSpans(spans, executionId) });
      })
      .catch((error: unknown) => {
        if (!active) return;
        setState({
          kind:
            error instanceof ApiRequestError && error.status === 503
              ? "unavailable"
              : "failed",
        });
      });
    return () => {
      active = false;
    };
  }, [runId, executionId, traceIds, fetchFn]);

  return (
    <section className="agent-trace" aria-label="Technischer Trace">
      <h4>Technischer Trace</h4>
      {state.kind === "loading" && <p>Lade Spans …</p>}
      {state.kind === "unavailable" && (
        <p className="placeholder">Span-Archiv nicht konfiguriert.</p>
      )}
      {state.kind === "failed" && <p role="alert">Spans nicht ladbar</p>}
      {state.kind === "loaded" && state.spans.length === 0 && (
        <p className="placeholder">Keine Spans erfasst.</p>
      )}
      {state.kind === "loaded" && state.spans.length > 0 && (
        <ul aria-label="Spans">
          {state.spans.map(({ span, depth, proofNodeId }) => (
            <li key={span.span_id} data-status={span.status} data-depth={depth}>
              {Array.from({ length: depth }, (_, i) => (
                <span key={i} className="agent-indent" aria-hidden="true" />
              ))}
              <code>{span.name}</code> {spanDurationMs(span)} ms
              {span.status === "ERROR" && " (fehlgeschlagen)"}
              {proofNodeId !== null && (
                <>
                  {" "}
                  <button
                    type="button"
                    onClick={() => onSelectNode(proofNodeId)}
                    aria-label={`Knoten ${proofNodeId} im Inspector öffnen`}
                  >
                    Knoten öffnen
                  </button>
                </>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
