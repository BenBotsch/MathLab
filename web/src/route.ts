// The address of a view (F-15.26). It lives in the URL fragment, e.g.
// `#/active-runs?run=r1&node=n2`, so a reload needs no server support.
import { DEFAULT_PAGE, findEntry } from "./navigation";

export interface Route {
  readonly page: string;
  readonly runId: string | null;
  readonly nodeId: string | null;
}

/** Read a URL fragment; an unknown or missing page becomes the start page. */
export function parseRoute(hash: string): Route {
  const [path = "", query = ""] = hash.replace(/^#\/?/, "").split("?", 2);
  const params = new URLSearchParams(query);
  return {
    page: findEntry(path) === undefined ? DEFAULT_PAGE : path,
    runId: params.get("run") || null,
    nodeId: params.get("node") || null,
  };
}

export function formatRoute({ page, runId, nodeId }: Route): string {
  const params = new URLSearchParams();
  if (runId !== null) params.set("run", runId);
  if (nodeId !== null) params.set("node", nodeId);
  const query = params.toString();
  return query === "" ? `#/${page}` : `#/${page}?${query}`;
}
