import { useState } from "react";
import {
  applyPreference,
  loadPreference,
  savePreference,
  type ThemePreference,
} from "../theme/theme";
import { Field } from "./ui/Field";

const OPTIONS: { value: ThemePreference; label: string }[] = [
  { value: "system", label: "System" },
  { value: "light", label: "Hell" },
  { value: "dark", label: "Dunkel" },
];

/** Choice between light, dark and the system setting (UI §14.1; F-15.06). */
export function ThemeSelect({
  root = document.documentElement,
}: {
  root?: HTMLElement;
}) {
  const [preference, setPreference] = useState<ThemePreference>(() =>
    loadPreference(),
  );

  function choose(next: ThemePreference) {
    setPreference(next);
    savePreference(next);
    applyPreference(next, root);
  }

  return (
    <Field className="theme-select" label="Darstellung">
      <select
        value={preference}
        onChange={(event) => choose(event.target.value as ThemePreference)}
      >
        {OPTIONS.map((option) => (
          <option key={option.value} value={option.value}>
            {option.label}
          </option>
        ))}
      </select>
    </Field>
  );
}
