import { useState } from "react";
import { Breadcrumbs } from "./components/Breadcrumbs";
import { CommandPalette } from "./components/CommandPalette";
import { GlobalNav } from "./components/GlobalNav";
import { ThemeSelect } from "./components/ThemeSelect";
import { DEFAULT_PAGE, findEntry } from "./navigation";
import { PAGES } from "./pages";
import { parseRoute } from "./route";
import { ClientStateProvider, initialState, useClientStore } from "./state";
import { useUrlSync } from "./useUrlSync";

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
      },
    };
  });
  return (
    <ClientStateProvider initial={initial}>
      <Shell fetchFn={fetchFn} />
    </ClientStateProvider>
  );
}

function Shell({ fetchFn }: { fetchFn: typeof fetch }) {
  const [page, setPage] = useState(() => parseRoute(window.location.hash).page);
  const { state, dispatch } = useClientStore();
  const { selectedRunId: runId, selectedNodeId: nodeId } = state.view;
  useUrlSync({ page, runId, nodeId }, setPage, dispatch);
  const render = PAGES[page];
  return (
    <div className="shell">
      <header className="shell-header">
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
            setPage(DEFAULT_PAGE);
          }
        }}
      />
      <div className="shell-body">
        <GlobalNav current={page} onSelect={setPage} />
        <main className="workspace">
          {render === undefined ? (
            <>
              <h2>{findEntry(page)?.label}</h2>
              <p className="placeholder">
                Diese Ansicht ist noch nicht umgesetzt.
              </p>
            </>
          ) : (
            render({ fetchFn, openPage: setPage, state, dispatch })
          )}
        </main>
      </div>
    </div>
  );
}
