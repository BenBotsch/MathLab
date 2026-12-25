import { useMemo, useState } from "react";
import { getArtifactText, type EventEnvelope } from "../api";
import { consoleEntries, logLines, type ConsoleEntry } from "../console";
import { VirtualList } from "./VirtualList";
import { useLoad } from "../useLoad";
import { Button } from "./ui/Button";
import { EmptyState } from "./ui/EmptyState";
import { ErrorState } from "./ui/ErrorState";
import { Panel } from "./ui/Panel";

/** Row height of entries and log lines in pixels (geometry of the virtual list). */
const ROW_HEIGHT = 24;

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
    return <EmptyState>Keine Logs oder Toolausgaben.</EmptyState>;
  return (
    <div className="console">
      <VirtualList
        items={entries}
        rowHeight={ROW_HEIGHT}
        label="Logs und Toolausgaben"
        itemKey={(e) => e.key}
        renderRow={(entry) => (
          <Button
            className="console-entry"
            aria-pressed={entry.key === openKey}
            onClick={() => setOpenKey(entry.key === openKey ? null : entry.key)}
          >
            <span className="console-seq">#{entry.event.sequence}</span>
            <code>{entry.event.type}</code>
            <span>{entry.field}</span>
          </Button>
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
  const {
    data: lines,
    error,
    reload,
  } = useLoad(
    async (f) => logLines(await getArtifactText(entry.ref, f)),
    fetchFn,
    entry.ref,
  );
  const title = `${entry.event.type} · ${entry.field}`;
  return (
    <Panel
      className="console-log"
      label={`Log ${title}`}
      title={<>{title}</>}
      level={4}
    >
      {lines === undefined && error === undefined && <p>Lade Log …</p>}
      {error !== undefined && (
        <ErrorState onRetry={reload}>Log {entry.ref} nicht ladbar</ErrorState>
      )}
      {lines !== undefined && (
        <VirtualList
          items={lines.map((text, index) => ({ text, index }))}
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
    </Panel>
  );
}
