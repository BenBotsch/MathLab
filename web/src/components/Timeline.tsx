import { useMemo, useState, type ReactNode } from "react";
import type { EventEnvelope } from "../api";
import {
  chronological,
  describeEvent,
  eventNodes,
  SEVERITY_LABEL,
  type Severity,
} from "../timeline";
import {
  EMPTY_FILTER,
  filterEvents,
  filterOptions,
  type FilterOptions,
  type TimelineFilter,
} from "../timelineFilter";
import { eventsUntil } from "../replay";
import { lanes, TIMELINE_VIEWS, type TimelineViewKind } from "../timelineViews";
import { useRunEvents } from "../useRunEvents";
import { TabList } from "./TabList";
import { ConsoleView } from "./Console";
import { ForkControl } from "./ForkControl";
import { ReplayControl } from "./ReplayControl";
import { VirtualList } from "./VirtualList";

/** Row height of the timeline in pixels (geometry of the virtual list). */
const ROW_HEIGHT = 28;
/** Below this list width (pixels) a row stacks into two lines (F-15.18). */
const STACK_BELOW = 704;
const STACKED_ROW_HEIGHT = 56;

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

type ChoiceKey = keyof FilterOptions;

const CHOICES: readonly (readonly [ChoiceKey, string])[] = [
  ["agentId", "Agent"],
  ["type", "Eventtyp"],
  ["proofNode", "Proof Node"],
  ["method", "Methode"],
  ["model", "Modellversion"],
  ["failureCode", "Fehlerklasse"],
];

/** Filter bar of UI §8.3: nine combinable filters and a full-text search (F-19.02). */
export function TimelineFilterBar({
  filter,
  options,
  onChange,
}: {
  filter: TimelineFilter;
  options: FilterOptions;
  onChange: (filter: TimelineFilter) => void;
}) {
  const set = <K extends keyof TimelineFilter>(
    key: K,
    value: TimelineFilter[K],
  ) => onChange({ ...filter, [key]: value });
  return (
    <form
      className="timeline-filter"
      aria-label="Timeline filtern"
      onSubmit={(e) => e.preventDefault()}
    >
      <label>
        Suche
        <input
          type="search"
          value={filter.text}
          onChange={(e) => set("text", e.target.value)}
        />
      </label>
      {CHOICES.map(([key, label]) => (
        <label key={key}>
          {label}
          <select
            value={filter[key]}
            onChange={(e) => set(key, e.target.value)}
          >
            <option value="">Alle</option>
            {options[key].map((value) => (
              <option key={value} value={value}>
                {value}
              </option>
            ))}
          </select>
        </label>
      ))}
      <label>
        Severity
        <select
          value={filter.severity}
          onChange={(e) =>
            set("severity", e.target.value as TimelineFilter["severity"])
          }
        >
          <option value="">Alle</option>
          {(Object.keys(SEVERITY_LABEL) as Severity[]).map((s) => (
            <option key={s} value={s}>
              {SEVERITY_LABEL[s]}
            </option>
          ))}
        </select>
      </label>
      <label>
        Verifikationsstatus
        <select
          value={filter.verification}
          onChange={(e) =>
            set(
              "verification",
              e.target.value as TimelineFilter["verification"],
            )
          }
        >
          <option value="">Alle</option>
          <option value="OPEN">Offen</option>
          <option value="VERIFIED">Verifiziert</option>
          <option value="REJECTED">Abgelehnt</option>
        </select>
      </label>
      <label>
        Von
        <input
          type="datetime-local"
          value={filter.from}
          onChange={(e) => set("from", e.target.value)}
        />
      </label>
      <label>
        Bis
        <input
          type="datetime-local"
          value={filter.to}
          onChange={(e) => set("to", e.target.value)}
        />
      </label>
      <button type="button" onClick={() => onChange(EMPTY_FILTER)}>
        Filter zurücksetzen
      </button>
    </form>
  );
}

/**
 * Timeline of the given events (UI §8.1, §8.2). The chronological view is one list; the views
 * by agent, search branch, verification and tool split the same filtered events into
 * swimlanes, each in chronological order (F-19.03).
 */
export function TimelineView({
  events,
  selectedNodeId = null,
  onSelectNode,
  controls,
}: {
  events: readonly EventEnvelope[];
  /** Further controls of the toolbar above the list, e.g. replay and fork. */
  controls?: ReactNode;
  /** Node selected in any view; its events are marked (F-19.04). */
  selectedNodeId?: string | null;
  /** With it, a click on an event selects its node in all views (UI §8.3; F-19.04). */
  onSelectNode?: ((nodeId: string) => void) | undefined;
}) {
  const [filter, setFilter] = useState(EMPTY_FILTER);
  const [view, setView] = useState<TimelineViewKind>("chronological");
  const nodes = useMemo(() => eventNodes(events), [events]);
  const options = useMemo(() => filterOptions(events), [events]);
  const shown = useMemo(
    () => chronological(filterEvents(events, filter)),
    [events, filter],
  );
  const shownLanes = useMemo(() => lanes(view, shown), [view, shown]);
  const active = Object.values(filter).filter((value) => value !== "").length;
  // One wrapping row, so the list keeps the height of the bottom zone (F-19.15). The controls
  // stay at the same place in the tree without events, or the replay slider would lose focus.
  const empty = events.length === 0;
  return (
    <>
      <div className="timeline-toolbar">
        {!empty && (
          <>
            <details className="timeline-filters">
              <summary>
                {active === 0 ? "Filter" : `Filter (${active} aktiv)`}
              </summary>
              <TimelineFilterBar
                filter={filter}
                options={options}
                onChange={setFilter}
              />
            </details>
            <label className="timeline-view">
              Ansicht
              <select
                value={view}
                onChange={(e) => setView(e.target.value as TimelineViewKind)}
              >
                {TIMELINE_VIEWS.map(([kind, label]) => (
                  <option key={kind} value={kind}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
            <p className="timeline-count" aria-live="polite">
              {shown.length} von {events.length} Ereignissen
            </p>
          </>
        )}
        {controls}
      </div>
      {empty ? (
        <p className="placeholder">Noch keine Ereignisse.</p>
      ) : shown.length === 0 ? (
        <p className="placeholder">Keine Ereignisse für diese Filter.</p>
      ) : view === "chronological" ? (
        <EventList
          events={shown}
          nodes={nodes}
          selectedNodeId={selectedNodeId}
          onSelectNode={onSelectNode}
        />
      ) : shownLanes.length === 0 ? (
        <p className="placeholder">Keine Ereignisse in dieser Ansicht.</p>
      ) : (
        <div className="timeline-lanes">
          {shownLanes.map((lane) => (
            <section
              key={lane.key}
              className="timeline-lane"
              aria-label={`Spur ${lane.key}`}
            >
              <h4>
                {lane.key} ({lane.events.length})
              </h4>
              <EventList
                events={lane.events}
                nodes={nodes}
                selectedNodeId={selectedNodeId}
                onSelectNode={onSelectNode}
              />
            </section>
          ))}
        </div>
      )}
    </>
  );
}

function EventList({
  events,
  nodes,
  selectedNodeId,
  onSelectNode,
}: {
  events: readonly EventEnvelope[];
  nodes: ReadonlyMap<string, string>;
  selectedNodeId: string | null;
  onSelectNode: ((nodeId: string) => void) | undefined;
}) {
  return (
    <VirtualList
      items={events}
      rowHeight={ROW_HEIGHT}
      stacked={{ below: STACK_BELOW, rowHeight: STACKED_ROW_HEIGHT }}
      label="Ereignisse"
      itemKey={(e) => e.event_id}
      renderRow={(event) => {
        const entry = describeEvent(event);
        const node = nodes.get(event.event_id);
        const cells = (
          <>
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
          </>
        );
        return node !== undefined && onSelectNode ? (
          <button
            type="button"
            className="timeline-row timeline-row-node"
            data-type={event.type}
            data-selected={node === selectedNodeId || undefined}
            aria-label={`${event.type}: Knoten ${node} auswählen`}
            onClick={() => onSelectNode(node)}
          >
            {cells}
          </button>
        ) : (
          <div className="timeline-row" data-type={event.type}>
            {cells}
          </div>
        );
      }}
    />
  );
}

const ZONE_TABS = [
  { id: "events", label: "Timeline" },
  { id: "console", label: "Console" },
] as const;

/**
 * Live timeline of a run: stored events first, then the event stream (F-19.01). With `onSeek`
 * it carries the replay slider (F-19.06) and lists only the events up to `at`.
 */
export function Timeline({
  runId,
  fetchFn = fetch,
  retryMs,
  at = null,
  onSeek,
  selectedNodeId = null,
  onSelectNode,
  onForked,
}: {
  runId: string;
  fetchFn?: typeof fetch;
  retryMs?: number;
  at?: number | null;
  onSeek?: (sequence: number | null) => void;
  selectedNodeId?: string | null;
  onSelectNode?: ((nodeId: string) => void) | undefined;
  /** With it, a fork or re-run of this run can be started from the replay (F-19.08). */
  onForked?: ((runId: string) => void) | undefined;
}) {
  const state = useRunEvents(runId, fetchFn, retryMs);
  const [tab, setTab] = useState<(typeof ZONE_TABS)[number]["id"]>("events");
  return (
    <section className="timeline" aria-label="Timeline">
      <TabList
        label="Untere Zone"
        idPrefix="timeline"
        tabs={ZONE_TABS}
        selected={tab}
        onSelect={setTab}
      />
      {state.kind === "loading" && <p>Lade Ereignisse …</p>}
      {state.kind === "failed" && <p role="alert">Timeline nicht ladbar</p>}
      {/* Both panels always exist, so each tab's `aria-controls` has its target. */}
      <div
        className="timeline-panel"
        role="tabpanel"
        id="timeline-panel-events"
        aria-labelledby="timeline-tab-events"
        hidden={tab !== "events"}
      >
        {state.kind === "loaded" && (
          <TimelineView
            events={eventsUntil(state.events, at)}
            selectedNodeId={selectedNodeId}
            onSelectNode={onSelectNode}
            controls={
              <>
                {onForked && (
                  <ForkControl
                    runId={runId}
                    at={at}
                    fetchFn={fetchFn}
                    onForked={onForked}
                  />
                )}
                {onSeek && (
                  <ReplayControl
                    runId={runId}
                    events={state.events}
                    at={at}
                    onSeek={onSeek}
                  />
                )}
              </>
            }
          />
        )}
      </div>
      <div
        className="timeline-panel"
        role="tabpanel"
        id="timeline-panel-console"
        aria-labelledby="timeline-tab-console"
        hidden={tab !== "console"}
      >
        {state.kind === "loaded" && tab === "console" && (
          <ConsoleView
            events={eventsUntil(state.events, at)}
            fetchFn={fetchFn}
          />
        )}
      </div>
    </section>
  );
}
