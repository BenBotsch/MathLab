import { useEffect, useRef, type Dispatch } from "react";
import { LAB_PAGE } from "./labTabs";
import { formatRoute, parseRoute, type Route } from "./route";
import type { ClientAction } from "./state";

/**
 * Keep the URL and the view in step (F-15.26). Another page or run adds a history entry. Another
 * node or tab only rewrites the current one, so "back" leaves a view instead of replaying clicks.
 */
export function useUrlSync(
  route: Route,
  setPage: (page: string) => void,
  dispatch: Dispatch<ClientAction>,
): void {
  const { page, runId, nodeId, tab, lab } = route;
  const written = useRef<Route | null>(null);

  useEffect(() => {
    const next = { page, runId, nodeId, tab, lab };
    const hash = formatRoute(next);
    const last = written.current;
    written.current = next;
    if (window.location.hash === hash) return;
    if (last !== null && (last.page !== page || last.runId !== runId))
      window.history.pushState(null, "", hash);
    else window.history.replaceState(null, "", hash);
  }, [page, runId, nodeId, tab, lab]);

  useEffect(() => {
    const follow = () => {
      const { hash } = window.location;
      // Another fragment, e.g. an anchor inside the page, is not an address of a view.
      if (hash !== "" && !hash.startsWith("#/")) {
        const current = written.current;
        if (current !== null)
          window.history.replaceState(null, "", formatRoute(current));
        return;
      }
      const target = parseRoute(hash);
      // A typed address is put into canonical form without a new history entry.
      window.history.replaceState(null, "", formatRoute(target));
      written.current = target;
      setPage(target.page);
      dispatch({ kind: "view/select-run", runId: target.runId });
      dispatch({ kind: "view/select-node", nodeId: target.nodeId });
      dispatch({ kind: "view/run-tab", tab: target.tab });
      // Other pages do not name it, so it stays as it was.
      if (target.page === LAB_PAGE)
        dispatch({ kind: "view/lab-tab", tab: target.lab });
    };
    window.addEventListener("popstate", follow);
    window.addEventListener("hashchange", follow);
    return () => {
      window.removeEventListener("popstate", follow);
      window.removeEventListener("hashchange", follow);
    };
  }, [setPage, dispatch]);
}
