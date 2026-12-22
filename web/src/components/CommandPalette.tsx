import { useEffect, useMemo, useRef, useState } from "react";
import { getProofGraph } from "../api";
import {
  filterCommands,
  paletteCommands,
  type CommandTarget,
} from "../commands";
import { useLoad } from "../useLoad";
import { EmptyState } from "./ui/EmptyState";

const NO_NODES: Record<string, { goal: string }> = {};

/**
 * Command palette (F-15.21): Ctrl+K opens it, typing narrows the list, the arrow keys move,
 * Enter runs the active command and Escape closes it. Commands are the navigation pages and,
 * once a run is selected, its proof nodes. Opening reads the nodes of the run again.
 */
export function CommandPalette({
  runId,
  fetchFn,
  onRun,
}: {
  runId: string | null;
  fetchFn: typeof fetch;
  onRun: (target: CommandTarget) => void;
}) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [active, setActive] = useState(0);
  // Without the graph the palette still offers its other entries, so no error is shown.
  const { data } = useLoad(
    (f) => getProofGraph(runId ?? "", f),
    fetchFn,
    open ? runId : null,
  );
  const nodes: Record<string, { goal: string }> = data?.graph.nodes ?? NO_NODES;
  const input = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === "k") {
        event.preventDefault();
        setQuery("");
        setActive(0);
        setOpen((was) => !was);
      }
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);

  useEffect(() => {
    if (!open) return;
    input.current?.focus();
  }, [open]);

  const commands = useMemo(() => paletteCommands(nodes), [nodes]);
  const shown = useMemo(
    () => filterCommands(commands, query),
    [commands, query],
  );

  if (!open) return null;

  const run = (index: number) => {
    const command = shown[index];
    if (command === undefined) return;
    setOpen(false);
    onRun(command.target);
  };

  return (
    // The dialog handles keys that bubble up from the focused search field.
    // eslint-disable-next-line jsx-a11y/no-noninteractive-element-interactions
    <div
      className="command-palette"
      role="dialog"
      aria-modal="true"
      aria-label="Befehlspalette"
      onKeyDown={(event) => {
        if (event.key === "Escape") setOpen(false);
        else if (event.key === "Enter") {
          event.preventDefault();
          run(active);
        } else if (event.key === "ArrowDown") {
          event.preventDefault();
          setActive((i) => Math.min(i + 1, shown.length - 1));
        } else if (event.key === "ArrowUp") {
          event.preventDefault();
          setActive((i) => Math.max(i - 1, 0));
        }
      }}
    >
      <input
        ref={input}
        type="search"
        aria-label="Befehl oder Knoten suchen"
        placeholder="Seite oder Knoten suchen"
        value={query}
        onChange={(event) => {
          setQuery(event.target.value);
          setActive(0);
        }}
      />
      {shown.length === 0 ? (
        <EmptyState>Kein Treffer.</EmptyState>
      ) : (
        <ul role="listbox" aria-label="Treffer">
          {shown.map((command, index) => (
            <li
              key={command.id}
              role="option"
              aria-selected={index === active}
              onMouseDown={(event) => {
                event.preventDefault();
                run(index);
              }}
            >
              <span>{command.label}</span>
              <span className="command-hint">{command.hint}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
