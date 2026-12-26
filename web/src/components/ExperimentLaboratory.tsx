import { LAB_TABS, type LabTab } from "../labTabs";
import { CounterexampleLaboratory } from "./CounterexampleLaboratory";
import { ExperimentExplorer } from "./ExperimentExplorer";
import { SymbolicWorkspace } from "./SymbolicWorkspace";
import { TabList } from "./TabList";

const VIEWS = {
  attempts: ExperimentExplorer,
  symbolic: SymbolicWorkspace,
  counterexamples: CounterexampleLaboratory,
};

/**
 * Page "Experiments": proof attempts (F-19.10), symbolic calculations (F-21.03) and parameter
 * studies with counterexamples (F-21.10) as tabs. UI §2.1 puts them into the Experiment
 * Laboratory, and UI §2.2 has no own navigation entries for them. The selected tab belongs to
 * the shell, which puts it into the URL (F-15.34).
 */
export function ExperimentLaboratory({
  tab,
  onSelect,
  fetchFn,
}: {
  tab: LabTab;
  onSelect: (tab: LabTab) => void;
  fetchFn: typeof fetch;
}) {
  return (
    <>
      <TabList
        label="Experiment Laboratory"
        idPrefix="laboratory"
        tabs={LAB_TABS}
        selected={tab}
        onSelect={onSelect}
      />
      {LAB_TABS.map(({ id }) => {
        const View = VIEWS[id];
        return (
          <div
            key={id}
            role="tabpanel"
            id={`laboratory-panel-${id}`}
            aria-labelledby={`laboratory-tab-${id}`}
            hidden={id !== tab}
          >
            {id === tab && <View fetchFn={fetchFn} />}
          </div>
        );
      })}
    </>
  );
}
