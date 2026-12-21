// Model of the Research Overview (UI §13.1, F-15.11): the columns of the problem table, how each
// cell is shown, the per-column filter and the grouping by research project (F-15.16). A filter
// matches the shown text of its column, case insensitive, so what the user reads is what the filter
// searches.

import type { ProblemRow } from "./api";

export interface OverviewColumn {
  key: string;
  label: string;
  text: (row: ProblemRow) => string;
}

const STATUS_LABEL: Record<ProblemRow["status"], string> = {
  PROVED: "bewiesen",
  IN_PROGRESS: "in Arbeit",
  OPEN: "offen",
  NOT_STARTED: "nicht begonnen",
};

const INSIGHT_LABEL = {
  PROOF: "Beweis",
  LEMMA: "Lemma",
  COUNTEREXAMPLE: "Gegenbeispiel",
} as const;

/** Cost as shown: calls always, tokens and cost only when measured; never a fake 0. */
export function costText(row: ProblemRow): string {
  const { model_calls, tokens, cost } = row.cost;
  const parts = [`${model_calls} Aufrufe`];
  parts.push(tokens == null ? "Tokens n. gemessen" : `${tokens} Tokens`);
  parts.push(cost == null ? "Kosten n. gemessen" : `${cost.toFixed(2)} $`);
  return parts.join(" · ");
}

/** The project names of the problem's runs (ADR-0014). */
export function projectText(row: ProblemRow): string {
  return row.projects.length === 0 ? "nicht erfasst" : row.projects.join(", ");
}

/** The columns of UI §13.1 plus the project, in the order of the table. */
export const COLUMNS: readonly OverviewColumn[] = [
  { key: "title", label: "Problem", text: (r) => r.title },
  { key: "project", label: "Projekt", text: projectText },
  { key: "status", label: "Status", text: (r) => STATUS_LABEL[r.status] },
  {
    key: "last_activity",
    label: "Datum",
    text: (r) => r.last_activity?.slice(0, 16).replace("T", " ") ?? "—",
  },
  {
    key: "agents",
    label: "Agentenaktivität",
    text: (r) =>
      `${r.agents_active} Agenten aktiv · ${r.active_runs}/${r.runs} Runs aktiv`,
  },
  {
    key: "insight",
    label: "Letzte Erkenntnis",
    text: (r) =>
      r.last_insight === null
        ? "—"
        : `${INSIGHT_LABEL[r.last_insight.kind]}: ${r.last_insight.label}`,
  },
  { key: "cost", label: "Kosten", text: costText },
  {
    key: "benchmark",
    label: "Benchmark",
    text: (r) =>
      r.benchmark === null ? "—" : `${r.benchmark.list}/${r.benchmark.task_id}`,
  },
  {
    key: "recommendation",
    label: "Empfohlene Aktion (Regel)",
    text: (r) => r.recommendation.reason,
  },
];

/** Rows whose shown text contains every non-empty column filter. */
export function filterRows(
  rows: readonly ProblemRow[],
  filters: Readonly<Record<string, string>>,
): ProblemRow[] {
  const active = COLUMNS.filter((c) => (filters[c.key] ?? "").trim() !== "");
  return rows.filter((row) =>
    active.every((c) =>
      c.text(row).toLowerCase().includes(filters[c.key]!.trim().toLowerCase()),
    ),
  );
}

export interface ProjectGroup {
  /** Unique per set of names, also if a project is literally called "nicht erfasst". */
  key: string;
  label: string;
  rows: ProblemRow[];
}

/**
 * Rows by research project. A problem whose runs carry several names belongs to the group of that
 * combination, so it appears once. Named groups come first, sorted by name; the rows keep their
 * order within a group.
 */
export function groupByProject(rows: readonly ProblemRow[]): ProjectGroup[] {
  const groups = new Map<string, ProjectGroup>();
  for (const row of rows) {
    const key = JSON.stringify(row.projects);
    const group = groups.get(key);
    if (group === undefined) {
      groups.set(key, { key, label: projectText(row), rows: [row] });
    } else {
      group.rows.push(row);
    }
  }
  const unnamed = JSON.stringify([]);
  return [...groups.values()].sort(
    (a, b) =>
      Number(a.key === unnamed) - Number(b.key === unnamed) ||
      a.label.localeCompare(b.label, "de"),
  );
}
