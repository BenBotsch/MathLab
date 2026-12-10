import { useState } from "react";
import { ExperimentExplorer } from "./ExperimentExplorer";
import { SymbolicWorkspace } from "./SymbolicWorkspace";

const TABS = [
  { id: "attempts", label: "Versuche", View: ExperimentExplorer },
  { id: "symbolic", label: "Symbolik", View: SymbolicWorkspace },
] as const;

/**
 * Page "Experiments": proof attempts (F-19.10) and symbolic calculations (F-21.03) as tabs. UI
 * §2.1 puts both into the Experiment Laboratory, and UI §2.2 has no own navigation entry for
 * symbolic work.
 */
export function ExperimentLaboratory({ fetchFn }: { fetchFn: typeof fetch }) {
  const [tab, setTab] = useState<(typeof TABS)[number]["id"]>("attempts");
  return (
    <>
      <div
        className="timeline-tabs"
        role="tablist"
        aria-label="Experiment Laboratory"
      >
        {TABS.map(({ id, label }) => (
          <button
            key={id}
            type="button"
            role="tab"
            id={`laboratory-tab-${id}`}
            aria-selected={tab === id}
            onClick={() => setTab(id)}
          >
            {label}
          </button>
        ))}
      </div>
      {TABS.filter(({ id }) => id === tab).map(({ id, View }) => (
        <div key={id} role="tabpanel" aria-labelledby={`laboratory-tab-${id}`}>
          <View fetchFn={fetchFn} />
        </div>
      ))}
    </>
  );
}
