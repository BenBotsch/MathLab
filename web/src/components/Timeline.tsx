import type { EventEnvelope } from "../api";
import {
  chronological,
  describeEvent,
  SEVERITY_LABEL,
  type Severity,
} from "../timeline";
import { useRunEvents } from "../useRunEvents";
import { VirtualList } from "./VirtualList";

/** Row height of the timeline in pixels (geometry of the virtual list). */
const ROW_HEIGHT = 28;

const SEVERITY_ROLE: Record<Severity, string> = {
  info: "neutral",
  success: "success",
  warning: "warning",
  error: "danger",
};

/** Time of day of an ISO timestamp in the browser's time zone. */
function timeOf(timestamp: string): string {
  const date = new Date(timestamp);
  return Number.isNaN(date.getTime())
    ? timestamp
    : date.toLocaleTimeString("de-DE");
}

/** Chronological timeline of the given events (UI §8.1, §8.2 chronological view). */
export function TimelineView({ events }: { events: readonly EventEnvelope[] }) {
  if (events.length === 0)
    return <p className="placeholder">Noch keine Ereignisse.</p>;
  return (
    <VirtualList
      items={chronological(events)}
      rowHeight={ROW_HEIGHT}
      label="Ereignisse"
      itemKey={(e) => e.event_id}
      renderRow={(event) => {
        const entry = describeEvent(event);
        return (
          <div className="timeline-row" data-type={event.type}>
            <time dateTime={event.timestamp}>{timeOf(event.timestamp)}</time>
            <span
              className="timeline-severity"
              data-role={SEVERITY_ROLE[entry.severity]}
            >
              {SEVERITY_LABEL[entry.severity]}
            </span>
            <code className="timeline-type">{event.type}</code>
            <span className="timeline-agent">{event.agent_id ?? "–"}</span>
            <span className="timeline-text" title={entry.text}>
              {entry.text}
            </span>
          </div>
        );
      }}
    />
  );
}

/** Live timeline of a run: stored events first, then the event stream (F-19.01). */
export function Timeline({
  runId,
  fetchFn = fetch,
  retryMs,
}: {
  runId: string;
  fetchFn?: typeof fetch;
  retryMs?: number;
}) {
  const state = useRunEvents(runId, fetchFn, retryMs);
  return (
    <section className="timeline" aria-label="Timeline">
      <h3>Timeline</h3>
      {state.kind === "loading" && <p>Lade Ereignisse …</p>}
      {state.kind === "failed" && <p role="alert">Timeline nicht ladbar</p>}
      {state.kind === "loaded" && <TimelineView events={state.events} />}
    </section>
  );
}
