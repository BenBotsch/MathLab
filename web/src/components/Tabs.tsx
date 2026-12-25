import { useState, type ReactNode } from "react";
import { TabList } from "./TabList";

/**
 * Tabs with their panels; the strip is `TabList`. The first panel is
 * always mounted: what it loads is needed beside the tabs too, e.g. the status cards keep the
 * run header current. Every other panel is mounted when first opened. A mounted panel is only
 * hidden, so filters and zoom survive a change of tab.
 */
export function Tabs<Id extends string>({
  label,
  idPrefix,
  tabs,
  selected,
  onSelect,
  panels,
}: {
  label: string;
  idPrefix: string;
  tabs: readonly { readonly id: Id; readonly label: string }[];
  selected: Id;
  onSelect: (id: Id) => void;
  panels: Record<Id, ReactNode>;
}) {
  const [opened, setOpened] = useState<ReadonlySet<Id>>(
    () => new Set([...tabs.slice(0, 1).map((tab) => tab.id), selected]),
  );
  if (!opened.has(selected)) setOpened(new Set([...opened, selected]));

  return (
    <>
      <TabList
        label={label}
        idPrefix={idPrefix}
        tabs={tabs}
        selected={selected}
        onSelect={onSelect}
      />
      {tabs.map((tab) => (
        <div
          key={tab.id}
          role="tabpanel"
          id={`${idPrefix}-panel-${tab.id}`}
          aria-labelledby={`${idPrefix}-tab-${tab.id}`}
          hidden={tab.id !== selected}
        >
          {opened.has(tab.id) && panels[tab.id]}
        </div>
      ))}
    </>
  );
}
