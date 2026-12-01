import { useEffect, useMemo, useState } from "react";
import { getArtifactText, type EventEnvelope } from "../api";
import { consoleEntries, logLines, type ConsoleEntry } from "../console";
import { VirtualList } from "./VirtualList";

/** Row height of entries and log lines in pixels (geometry of the virtual list). */
const ROW_HEIGHT = 24;

type Loaded =
  | { kind: "loading" }
  | { kind: "failed" }
  | { kind: "loaded"; lines: readonly string[] };

/**
 * Console of the bottom zone (UI §3.1, F-19.05): logs and tool output referenced by artifact ID.
 * A log is fetched only when its entry is opened and is shown line by line in a virtual list.
 * The console only displays; commands run through the Control API (E20).
 */
export function ConsoleView({
  events,
  fetchFn = fetch,
}: {
  events: readonly EventEnvelope[];
  fetchFn?: typeof fetch;
}) {
  const entries = useMemo(() => consoleEntries(events), [events]);
  const [openKey, setOpenKey] = useState<string | null>(null);
  const open = entries.find((e) => e.key === openKey) ?? null;
  if (entries.length === 0)
    return <p className="placeholder">Keine Logs oder Toolausgaben.</p>;
  return (
    <div className="console">
      <VirtualList
        items={entries}
        rowHeight={ROW_HEIGHT}
        label="Logs und Toolausgaben"
        itemKey={(e) => e.key}
        renderRow={(entry) => (
          <button
            type="button"
            className="console-entry"
            aria-pressed={entry.key === openKey}
            onClick={() => setOpenKey(entry.key === openKey ? null : entry.key)}
          >
            <span className="console-seq">#{entry.event.sequence}</span>
            <code>{entry.event.type}</code>
            <span>{entry.field}</span>
          </button>
        )}
      />
      {open && <ConsoleLog key={open.key} entry={open} fetchFn={fetchFn} />}
    </div>
  );
}

function ConsoleLog({
  entry,
  fetchFn,
}: {
  entry: ConsoleEntry;
  fetchFn: typeof fetch;
}) {
  const [state, setState] = useState<Loaded>({ kind: "loading" });
  useEffect(() => {
    let active = true;
    getArtifactText(entry.ref, fetchFn).then(
      (text) => active && setState({ kind: "loaded", lines: logLines(text) }),
      () => active && setState({ kind: "failed" }),
    );
    return () => {
      active = false;
    };
  }, [entry.ref, fetchFn]);
  const title = `${entry.event.type} · ${entry.field}`;
  return (
    <section className="console-log" aria-label={`Log ${title}`}>
      <h4>{title}</h4>
      {state.kind === "loading" && <p>Lade Log …</p>}
      {state.kind === "failed" && (
        <p role="alert">Log {entry.ref} nicht ladbar</p>
      )}
      {state.kind === "loaded" && (
        <VirtualList
          items={state.lines.map((text, index) => ({ text, index }))}
          rowHeight={ROW_HEIGHT}
          label="Logzeilen"
          itemKey={(line) => String(line.index)}
          renderRow={(line) => (
            <pre className="console-line">
              <span className="console-lineno" aria-hidden="true">
                {line.index + 1}
              </span>
              {line.text}
            </pre>
          )}
        />
      )}
    </section>
  );
}
