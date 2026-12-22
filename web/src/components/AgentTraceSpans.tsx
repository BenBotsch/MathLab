import {
  executionSpans,
  executionTraceIds,
  spanDurationMs,
} from "../agentTrace";
import { useLoad } from "../useLoad";
import { LoadError } from "./LoadError";
import { ApiRequestError, getTrace, type EventEnvelope } from "../api";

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
  const { data, error, reload } = useLoad(
    async (f) => {
      const ids = traceIds === "" ? [] : traceIds.split(",");
      const views = await Promise.all(ids.map((id) => getTrace(runId, id, f)));
      const spans = views.flatMap((v) => v.spans);
      return executionSpans(spans, executionId);
    },
    fetchFn,
    [runId, executionId, traceIds].join(" "),
  );
  const unavailable = error instanceof ApiRequestError && error.status === 503;

  return (
    <section className="agent-trace" aria-label="Technischer Trace">
      <h4>Technischer Trace</h4>
      {data === undefined && error === undefined && <p>Lade Spans …</p>}
      {unavailable && (
        <p className="placeholder">Span-Archiv nicht konfiguriert.</p>
      )}
      {error !== undefined && !unavailable && (
        <LoadError onRetry={reload}>Spans nicht ladbar</LoadError>
      )}
      {data?.length === 0 && (
        <p className="placeholder">Keine Spans erfasst.</p>
      )}
      {data !== undefined && data.length > 0 && (
        <ul aria-label="Spans">
          {data.map(({ span, depth, proofNodeId }) => (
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
