import { NAVIGATION } from "../navigation";
import { Button } from "./ui/Button";

/** Stable left navigation (UI §2.2; F-15.02). Unimplemented pages carry a visible marker. */
export function GlobalNav({
  current,
  onSelect,
  id,
  rail = false,
}: {
  current: string;
  onSelect: (id: string) => void;
  id?: string;
  /** Icons only; the labels stay readable for assistive technology (F-15.17). */
  rail?: boolean;
}) {
  return (
    <nav
      id={id}
      className="global-nav"
      aria-label="Hauptnavigation"
      data-rail={rail || undefined}
    >
      {NAVIGATION.map((group) => (
        <section key={group.label} aria-labelledby={`nav-${group.label}`}>
          <h2
            id={`nav-${group.label}`}
            className={rail ? "nav-group visually-hidden" : "nav-group"}
          >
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
                  {rail && <span aria-hidden="true">{entry.icon}</span>}
                  <span className={rail ? "visually-hidden" : undefined}>
                    {entry.label}
                    {!entry.implemented && (
                      <>
                        {/* Outside the span, so the accessible name keeps the space. */}{" "}
                        <span className="nav-pending">(geplant)</span>
                      </>
                    )}
                  </span>
                </Button>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </nav>
  );
}
