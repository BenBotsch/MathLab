// Adaptive detail level of the run workspace (UI §14.3, §1.2; F-15.08).
//
// Overview shows top-level state, Explore subgoals and subgraphs, Inspect Lean code and full
// node cards. A level only changes how much each view shows; no view is unmounted, so
// selection, filters and expanded nodes survive every switch.

import { createContext, useContext } from "react";

export type DetailLevel = "overview" | "explore" | "inspect";

export const DETAIL_LEVELS: readonly { id: DetailLevel; label: string }[] = [
  { id: "overview", label: "Overview" },
  { id: "explore", label: "Explore" },
  { id: "inspect", label: "Inspect" },
];

export const DetailLevelContext = createContext<DetailLevel>("explore");

export const useDetailLevel = (): DetailLevel => useContext(DetailLevelContext);

/**
 * Whether a proof node shows its compact form: always in Overview, never in Inspect, and in
 * Explore when zoomed out below the compact threshold.
 */
export function compactNode(level: DetailLevel, zoomedOut: boolean): boolean {
  return level === "overview" || (level === "explore" && zoomedOut);
}
