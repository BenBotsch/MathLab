import type { ReactNode } from "react";
import { DEFAULT_LAB_TAB } from "../labTabs";
import { DEFAULT_PAGE } from "../navigation";
import { formatRoute } from "../route";
import { DEFAULT_RUN_TAB } from "../runTabs";
import { useClientStore } from "../state";

/**
 * Link from an entry to its run (F-15.28). A real link to the run's address, so click, keyboard
 * and "open in new tab" work without the page knowing about navigation. The address of the run
 * that is already selected keeps its node and tab, so following the link loses neither.
 */
export function RunLink({
  runId,
  title,
  children,
}: {
  runId: string;
  title?: string;
  children?: ReactNode;
}) {
  const { view } = useClientStore().state;
  const selected = view.selectedRunId === runId;
  const href = formatRoute({
    page: DEFAULT_PAGE,
    runId,
    nodeId: selected ? view.selectedNodeId : null,
    tab: selected ? view.runTab : DEFAULT_RUN_TAB,
    // Not part of this address; the laboratory keeps its tab.
    lab: DEFAULT_LAB_TAB,
  });
  return (
    <a className="run-link" href={href} title={title}>
      {children ?? <code>{runId}</code>}
    </a>
  );
}
