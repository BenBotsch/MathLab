// The address of a view (F-15.26). It lives in the URL fragment, e.g.
// `#/active-runs?run=r1&node=n2&tab=graph` or `#/experiments?lab=symbolic`, so a reload needs no server support.
import { DEFAULT_LAB_TAB, isLabTab, LAB_PAGE, type LabTab } from "./labTabs";
import { DEFAULT_PAGE, findEntry } from "./navigation";
import { DEFAULT_RUN_TAB, isRunTab, type RunTab } from "./runTabs";

export interface Route {
  readonly page: string;
  readonly runId: string | null;
  readonly nodeId: string | null;
  readonly tab: RunTab;
  readonly lab: LabTab;
}

/** Read a URL fragment; an unknown or missing page becomes the start page. */
export function parseRoute(hash: string): Route {
  const [path = "", query = ""] = hash.replace(/^#\/?/, "").split("?", 2);
  const params = new URLSearchParams(query);
  const tab = params.get("tab");
  const lab = params.get("lab");
  const page = findEntry(path) === undefined ? DEFAULT_PAGE : path;
  return {
    page,
    runId: params.get("run") || null,
    nodeId: params.get("node") || null,
    tab: isRunTab(tab) ? tab : DEFAULT_RUN_TAB,
    lab: page === LAB_PAGE && isLabTab(lab) ? lab : DEFAULT_LAB_TAB,
  };
}

export function formatRoute({ page, runId, nodeId, tab, lab }: Route): string {
  const params = new URLSearchParams();
  if (runId !== null) params.set("run", runId);
  if (nodeId !== null) params.set("node", nodeId);
  if (tab !== DEFAULT_RUN_TAB) params.set("tab", tab);
  if (page === LAB_PAGE && lab !== DEFAULT_LAB_TAB) params.set("lab", lab);
  const query = params.toString();
  return query === "" ? `#/${page}` : `#/${page}?${query}`;
}
