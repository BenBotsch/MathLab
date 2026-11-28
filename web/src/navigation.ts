/**
 * Global navigation of the research shell (UI §2.2; F-15.02). The groups and entries are fixed so
 * the navigation stays stable; views inside a run switch with tabs, not here. `implemented` marks
 * the pages that already exist, every other page renders as a recognisable placeholder.
 */
export interface NavEntry {
  id: string;
  label: string;
  implemented: boolean;
}

export interface NavGroup {
  label: string;
  entries: readonly NavEntry[];
}

export const NAVIGATION: readonly NavGroup[] = [
  {
    label: "Research",
    entries: [
      { id: "overview", label: "Overview", implemented: false },
      { id: "active-runs", label: "Active Runs", implemented: true },
      { id: "problems", label: "Problems", implemented: false },
      { id: "proof-explorer", label: "Proof Explorer", implemented: false },
    ],
  },
  {
    label: "Knowledge",
    entries: [
      { id: "theorems", label: "Theorems & Lemmas", implemented: false },
      { id: "knowledge-graph", label: "Knowledge Graph", implemented: false },
      { id: "methods", label: "Methods", implemented: false },
    ],
  },
  {
    label: "Laboratory",
    entries: [
      { id: "experiments", label: "Experiments", implemented: false },
      { id: "simulation", label: "Simulation", implemented: false },
      { id: "benchmarks", label: "Models & Benchmarks", implemented: false },
    ],
  },
  {
    label: "System",
    entries: [
      { id: "agents", label: "Agents", implemented: false },
      { id: "workflows", label: "Workflows", implemented: false },
      { id: "settings", label: "Settings", implemented: false },
    ],
  },
];

/** The page the shell opens with: the only implemented one so far. */
export const DEFAULT_PAGE = "active-runs";

export function findEntry(id: string): NavEntry | undefined {
  return NAVIGATION.flatMap((g) => g.entries).find((e) => e.id === id);
}
