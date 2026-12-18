import { NAVIGATION, findEntry } from "./navigation";

/**
 * Pure parts of the breadcrumbs and the command palette (F-15.21). The palette navigates: it
 * opens a page or jumps to a node. It does not filter a view; the search and filter fields of
 * the views (F-15.10) narrow what one view shows and stay where they are.
 */
export interface Crumb {
  kind: "page" | "run" | "node";
  label: string;
}

/** Breadcrumbs of the view state: page, then the selected run, then the selected node. */
export function breadcrumbs(
  page: string,
  runId: string | null,
  nodeId: string | null,
): Crumb[] {
  const crumbs: Crumb[] = [
    { kind: "page", label: findEntry(page)?.label ?? page },
  ];
  if (runId !== null) {
    crumbs.push({ kind: "run", label: `Run ${runId.slice(0, 8)}` });
    if (nodeId !== null)
      crumbs.push({ kind: "node", label: `Knoten ${nodeId}` });
  }
  return crumbs;
}

export type CommandTarget =
  | { kind: "page"; pageId: string }
  | { kind: "node"; nodeId: string };

export interface PaletteCommand {
  id: string;
  label: string;
  hint: string;
  target: CommandTarget;
}

/** One command per navigation entry and one per proof node of the selected run. */
export function paletteCommands(
  nodes: Readonly<Record<string, { goal: string }>>,
): PaletteCommand[] {
  const pages = NAVIGATION.flatMap((group) =>
    group.entries.map(
      (entry): PaletteCommand => ({
        id: `page:${entry.id}`,
        label: entry.label,
        hint: group.label,
        target: { kind: "page", pageId: entry.id },
      }),
    ),
  );
  const found = Object.entries(nodes).map(
    ([nodeId, node]): PaletteCommand => ({
      id: `node:${nodeId}`,
      label: node.goal === "" ? nodeId : node.goal,
      hint: `Knoten ${nodeId}`,
      target: { kind: "node", nodeId },
    }),
  );
  return [...pages, ...found];
}

/** Case-insensitive match of every word of the query against label and hint. */
export function filterCommands(
  commands: readonly PaletteCommand[],
  query: string,
): PaletteCommand[] {
  const words = query.toLowerCase().split(/\s+/).filter(Boolean);
  return commands.filter((c) => {
    const text = `${c.label} ${c.hint}`.toLowerCase();
    return words.every((w) => text.includes(w));
  });
}
