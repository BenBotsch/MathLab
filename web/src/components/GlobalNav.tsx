import { NAVIGATION } from "../navigation";
import { Button } from "./ui/Button";

/** Stable left navigation (UI §2.2; F-15.02). Unimplemented pages carry a visible marker. */
export function GlobalNav({
  current,
  onSelect,
}: {
  current: string;
  onSelect: (id: string) => void;
}) {
  return (
    <nav className="global-nav" aria-label="Hauptnavigation">
      {NAVIGATION.map((group) => (
        <section key={group.label} aria-labelledby={`nav-${group.label}`}>
          <h2 id={`nav-${group.label}`} className="nav-group">
            {group.label}
          </h2>
          <ul>
            {group.entries.map((entry) => (
              <li key={entry.id}>
                <Button
                  className="nav-entry"
                  data-implemented={entry.implemented}
                  aria-current={entry.id === current ? "page" : undefined}
                  onClick={() => onSelect(entry.id)}
                >
                  {entry.label}
                  {!entry.implemented && (
                    <>
                      {/* Outside the span, so the accessible name keeps the space. */}{" "}
                      <span className="nav-pending">(geplant)</span>
                    </>
                  )}
                </Button>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </nav>
  );
}
