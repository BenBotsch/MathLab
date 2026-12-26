// The tabs of the Experiment Laboratory (F-15.34). State, address and view share these ids.

export const LAB_TABS = [
  { id: "attempts", label: "Versuche" },
  { id: "symbolic", label: "Symbolik" },
  { id: "counterexamples", label: "Studien und Gegenbeispiele" },
] as const;

export type LabTab = (typeof LAB_TABS)[number]["id"];

/** The page that shows these tabs; only its address names the selected one. */
export const LAB_PAGE = "experiments";

export const DEFAULT_LAB_TAB: LabTab = "attempts";

export const isLabTab = (value: string | null): value is LabTab =>
  LAB_TABS.some((tab) => tab.id === value);
