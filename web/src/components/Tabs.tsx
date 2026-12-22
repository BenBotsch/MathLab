import { useState, type KeyboardEvent, type ReactNode } from "react";

/**
 * Tabs by mouse and keyboard: arrow keys, Home and End move and select. The first panel is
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

  const onKeyDown = (event: KeyboardEvent<HTMLButtonElement>) => {
    if (event.altKey || event.ctrlKey || event.metaKey) return;
    const at = tabs.findIndex((tab) => tab.id === selected);
    const to = {
      ArrowRight: (at + 1) % tabs.length,
      ArrowLeft: (at + tabs.length - 1) % tabs.length,
      Home: 0,
      End: tabs.length - 1,
    }[event.key];
    const target = to === undefined ? undefined : tabs[to];
    if (target === undefined) return;
    event.preventDefault();
    onSelect(target.id);
    document.getElementById(`${idPrefix}-tab-${target.id}`)?.focus();
  };

  return (
    <>
      <div className="timeline-tabs" role="tablist" aria-label={label}>
        {tabs.map((tab) => (
          <button
            key={tab.id}
            type="button"
            role="tab"
            id={`${idPrefix}-tab-${tab.id}`}
            aria-selected={tab.id === selected}
            aria-controls={`${idPrefix}-panel-${tab.id}`}
            tabIndex={tab.id === selected ? 0 : -1}
            onClick={() => onSelect(tab.id)}
            onKeyDown={onKeyDown}
          >
            {tab.label}
          </button>
        ))}
      </div>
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
