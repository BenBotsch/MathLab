/**
 * Global navigation of the research shell (UI §2.2; F-15.02). The groups and entries are fixed so
 * the navigation stays stable; views inside a run switch with tabs, not here. `implemented` marks
 * the pages that already exist, every other page renders as a recognisable placeholder.
 */
export interface NavEntry {
  id: string;
  label: string;
  /** Stands for the entry in the icon rail (F-15.17); the label stays its accessible name. */
  icon: string;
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
      { id: "overview", icon: "⌂", label: "Overview", implemented: true },
      {
        id: "active-runs",
        icon: "▶",
        label: "Active Runs",
        implemented: true,
      },
      { id: "problems", icon: "?", label: "Problems", implemented: true },
      {
        id: "proof-explorer",
        icon: "⊢",
        label: "Proof Explorer",
        implemented: true,
      },
      // UI §2.1 lists it as a main page; the list of §2.2 predates it (F-21.08).
      {
        id: "reports",
        icon: "¶",
        label: "Research Reports",
        implemented: true,
      },
    ],
  },
  {
    label: "Knowledge",
    entries: [
      {
        id: "theorems",
        icon: "∴",
        label: "Theorems & Lemmas",
        implemented: true,
      },
      {
        id: "knowledge-graph",
        icon: "⋈",
        label: "Knowledge Graph",
        implemented: true,
      },
      { id: "methods", icon: "ƒ", label: "Methods", implemented: true },
    ],
  },
  {
    label: "Laboratory",
    entries: [
      {
        id: "experiments",
        icon: "⚗",
        label: "Experiments",
        implemented: true,
      },
      { id: "simulation", icon: "∿", label: "Simulation", implemented: true },
      {
        id: "benchmarks",
        icon: "≡",
        label: "Models & Benchmarks",
        implemented: false,
      },
    ],
  },
  {
    label: "System",
    entries: [
      { id: "agents", icon: "◉", label: "Agents", implemented: true },
      { id: "workflows", icon: "⇄", label: "Workflows", implemented: false },
      { id: "settings", icon: "⚙", label: "Settings", implemented: true },
    ],
  },
];

/** The page the shell opens with. */
export const DEFAULT_PAGE = "active-runs";

export function findEntry(id: string): NavEntry | undefined {
  return NAVIGATION.flatMap((g) => g.entries).find((e) => e.id === id);
}
