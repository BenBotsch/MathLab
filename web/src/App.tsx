import { Suspense, useCallback, useState } from "react";
import { Breadcrumbs } from "./components/Breadcrumbs";
import { CommandPalette } from "./components/CommandPalette";
import { ErrorBoundary } from "./components/ErrorBoundary";
import { GlobalNav } from "./components/GlobalNav";
import { NavDrawer } from "./components/NavDrawer";
import { Notices } from "./components/Notices";
import { ThemeSelect } from "./components/ThemeSelect";
import { DEFAULT_PAGE, findEntry } from "./navigation";
import { PAGES } from "./pages";
import { parseRoute } from "./route";
import { ClientStateProvider, initialState, useClientStore } from "./state";
import { useUrlSync } from "./useUrlSync";
import { EmptyState } from "./components/ui/EmptyState";
import { useViewport } from "./viewport";

/**
 * Research shell: a thin header, the global navigation and the workspace (F-15.01, F-15.02,
 * F-15.03, F-15.06). The selected run and proof node live in the view state of the shell, not in a
 * view, so they survive a change of view and every view marks the same node (F-16.06). Page, run
 * and node are also the URL (F-15.26).
 */
export function App({ fetchFn = fetch }: { fetchFn?: typeof fetch }) {
  const [initial] = useState(() => {
    const route = parseRoute(window.location.hash);
    return {
      ...initialState,
      view: {
        ...initialState.view,
        selectedRunId: route.runId,
        selectedNodeId: route.nodeId,
        runTab: route.tab,
        labTab: route.lab,
      },
    };
  });
  return (
    <ClientStateProvider initial={initial}>
      <Shell fetchFn={fetchFn} />
    </ClientStateProvider>
  );
}

function Shell({ fetchFn: baseFetch }: { fetchFn: typeof fetch }) {
  const [page, setPage] = useState(() => parseRoute(window.location.hash).page);
  const { state, dispatch } = useClientStore();
  const {
    selectedRunId: runId,
    selectedNodeId: nodeId,
    runTab,
    labTab,
  } = state.view;
  useUrlSync(
    { page, runId, nodeId, tab: runTab, lab: labTab },
    setPage,
    dispatch,
  );
  const render = PAGES[page];
  // The load effects depend on `fetchFn`: a new identity repeats their requests without
  // mounting the views again, so what the user has typed stays (F-15.29).
  const [reloads, setReloads] = useState(0);
  const fetchFn = useCallback<typeof fetch>(
    (input, init) => baseFetch(input, init),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [baseFetch, reloads],
  );
  const viewport = useViewport();
  const [drawerOpen, setDrawerOpen] = useState(false);
  return (
    <div className="shell" data-viewport={viewport}>
      <header className="shell-header">
        {viewport === "phone" && (
          <NavDrawer
            current={page}
            onSelect={setPage}
            onOpenChange={setDrawerOpen}
          />
        )}
        <h1>MathLab</h1>
        <Breadcrumbs page={page} runId={runId} nodeId={nodeId} />
        <ThemeSelect />
      </header>
      <CommandPalette
        runId={runId}
        fetchFn={fetchFn}
        onRun={(target) => {
          if (target.kind === "page") setPage(target.pageId);
          else {
            dispatch({ kind: "view/select-node", nodeId: target.nodeId });
            // The chosen node is shown where it is: in the proof graph.
            dispatch({ kind: "view/run-tab", tab: "graph" });
            setPage(DEFAULT_PAGE);
          }
        }}
      />
      <div className="shell-body">
        {viewport !== "phone" && (
          <GlobalNav
            current={page}
            onSelect={setPage}
            rail={viewport !== "full"}
          />
        )}
        <main className="workspace" inert={drawerOpen}>
          <ErrorBoundary resetKey={page} label="Diese Ansicht">
            {render === undefined ? (
              <>
                <h2>{findEntry(page)?.label}</h2>
                <EmptyState>Diese Ansicht ist noch nicht umgesetzt.</EmptyState>
              </>
            ) : (
              <Suspense fallback={<p role="status">Lade Ansicht …</p>}>
                {render({ fetchFn, openPage: setPage, state, dispatch })}
              </Suspense>
            )}
          </ErrorBoundary>
        </main>
      </div>
      <Notices onReload={() => setReloads((n) => n + 1)} />
    </div>
  );
}
