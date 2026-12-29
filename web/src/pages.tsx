import type { ReactNode } from "react";
import { lazyView } from "./lazyView";
import { DEFAULT_PAGE } from "./navigation";
import type { ClientStore } from "./state";

// Each page is a chunk of its own, loaded when it is first opened (F-26.23).
const ActiveRuns = lazyView(() =>
  import("./components/ActiveRuns").then((m) => m.ActiveRuns),
);
const AgentsPage = lazyView(() =>
  import("./components/AgentsPage").then((m) => m.AgentsPage),
);
const BenchmarkLaboratory = lazyView(() =>
  import("./components/BenchmarkLaboratory").then((m) => m.BenchmarkLaboratory),
);
const ExperimentLaboratory = lazyView(() =>
  import("./components/ExperimentLaboratory").then(
    (m) => m.ExperimentLaboratory,
  ),
);
const KnowledgeGraph = lazyView(() =>
  import("./components/KnowledgeGraph").then((m) => m.KnowledgeGraph),
);
const KnowledgeLists = lazyView(() =>
  import("./components/KnowledgeLists").then((m) => m.KnowledgeLists),
);
const ProblemExplorer = lazyView(() =>
  import("./components/ProblemExplorer").then((m) => m.ProblemExplorer),
);
const ProofExplorer = lazyView(() =>
  import("./components/ProofExplorer").then((m) => m.ProofExplorer),
);
const ResearchReports = lazyView(() =>
  import("./components/ResearchReports").then((m) => m.ResearchReports),
);
const ResearchOverview = lazyView(() =>
  import("./components/ResearchOverview").then((m) => m.ResearchOverview),
);
const SimulationWorkspace = lazyView(() =>
  import("./components/SimulationWorkspace").then((m) => m.SimulationWorkspace),
);
const SystemConfiguration = lazyView(() =>
  import("./components/SystemConfiguration").then((m) => m.SystemConfiguration),
);

export interface PageContext extends ClientStore {
  readonly fetchFn: typeof fetch;
  readonly openPage: (page: string) => void;
}

/** Select a run and show it in the workspace. */
function openRun({ dispatch, openPage }: PageContext, runId: string) {
  dispatch({ kind: "view/select-run", runId });
  openPage(DEFAULT_PAGE);
}

/** Every implemented page of the navigation (F-15.26). */
export const PAGES: Readonly<
  Record<string, (context: PageContext) => ReactNode>
> = {
  overview: (context) => (
    <ResearchOverview
      fetchFn={context.fetchFn}
      onOpenRun={(runId) => openRun(context, runId)}
    />
  ),
  "active-runs": ({ fetchFn, openPage }) => (
    <ActiveRuns fetchFn={fetchFn} openPage={openPage} />
  ),
  problems: (context) => (
    <ProblemExplorer
      fetchFn={context.fetchFn}
      onRunStarted={(runId) => openRun(context, runId)}
    />
  ),
  "proof-explorer": ({ fetchFn }) => <ProofExplorer fetchFn={fetchFn} />,
  reports: ({ fetchFn, state, dispatch }) => (
    <ResearchReports
      fetchFn={fetchFn}
      initialRunId={state.view.selectedRunId}
      onSelectRun={(runId) => dispatch({ kind: "view/select-run", runId })}
    />
  ),
  // The key keeps the two lists from sharing filters and loaded entries.
  theorems: ({ fetchFn }) => (
    <KnowledgeLists key="theorems" kind="theorems" fetchFn={fetchFn} />
  ),
  "knowledge-graph": ({ fetchFn, state, dispatch, openPage }) => (
    <KnowledgeGraph
      fetchFn={fetchFn}
      selectedId={state.view.selectedNodeId}
      onSelect={(nodeId) => dispatch({ kind: "view/select-node", nodeId })}
      onOpenInProofGraph={(lemma) => {
        // The lemma's source is its run and its ID is the proof node's ID (F-10.03).
        dispatch({ kind: "view/select-run", runId: lemma.source_id });
        dispatch({ kind: "view/select-node", nodeId: lemma.object_id });
        dispatch({ kind: "view/run-tab", tab: "graph" });
        openPage(DEFAULT_PAGE);
      }}
    />
  ),
  methods: ({ fetchFn }) => (
    <KnowledgeLists key="methods" kind="methods" fetchFn={fetchFn} />
  ),
  experiments: ({ fetchFn, state, dispatch }) => (
    <ExperimentLaboratory
      tab={state.view.labTab}
      onSelect={(tab) => dispatch({ kind: "view/lab-tab", tab })}
      fetchFn={fetchFn}
    />
  ),
  simulation: ({ fetchFn, state, dispatch }) => (
    <SimulationWorkspace
      fetchFn={fetchFn}
      initialRunId={state.view.selectedRunId}
      onSelectRun={(runId) => dispatch({ kind: "view/select-run", runId })}
      replayAt={state.replay.atSequence}
    />
  ),
  benchmarks: ({ fetchFn }) => <BenchmarkLaboratory fetchFn={fetchFn} />,
  agents: ({ fetchFn }) => <AgentsPage fetchFn={fetchFn} />,
  settings: ({ fetchFn }) => <SystemConfiguration fetchFn={fetchFn} />,
};
