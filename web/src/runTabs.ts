// The tabs of the run view (F-15.32). State, address and view share these ids.

export const RUN_TABS = [
  { id: "overview", label: "Überblick" },
  { id: "graph", label: "Beweisgraph" },
  { id: "metrics", label: "Metriken" },
] as const;

export type RunTab = (typeof RUN_TABS)[number]["id"];

export const DEFAULT_RUN_TAB: RunTab = "overview";

export const isRunTab = (value: string | null): value is RunTab =>
  RUN_TABS.some((tab) => tab.id === value);
