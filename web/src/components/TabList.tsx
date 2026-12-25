import type { KeyboardEvent } from "react";
import { Button } from "./ui/Button";

/**
 * A tab strip by mouse and keyboard: arrow keys, Home and End move and select (F-15.32,
 * F-15.34). The panel of tab `x` has the ids `<idPrefix>-panel-x` and `<idPrefix>-tab-x`.
 */
export function TabList<Id extends string>({
  label,
  idPrefix,
  tabs,
  selected,
  onSelect,
}: {
  label: string;
  idPrefix: string;
  tabs: readonly { readonly id: Id; readonly label: string }[];
  selected: Id;
  onSelect: (id: Id) => void;
}) {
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
    <div className="timeline-tabs" role="tablist" aria-label={label}>
      {tabs.map((tab) => (
        <Button
          key={tab.id}
          role="tab"
          id={`${idPrefix}-tab-${tab.id}`}
          aria-selected={tab.id === selected}
          aria-controls={`${idPrefix}-panel-${tab.id}`}
          tabIndex={tab.id === selected ? 0 : -1}
          onClick={() => onSelect(tab.id)}
          onKeyDown={onKeyDown}
        >
          {tab.label}
        </Button>
      ))}
    </div>
  );
}
