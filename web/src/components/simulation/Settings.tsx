import type { Simulation } from "../../simulation";
import { MISSING } from "./names";

const show = (value: unknown): string =>
  typeof value === "string" ? value : JSON.stringify(value);

export function Settings({ simulation: s }: { simulation: Simulation }) {
  const settings = s.settings;
  const rows: [string, string][] = [
    [
      "Modell",
      settings === null
        ? MISSING
        : (settings.modelVersion ?? "kein Modell beteiligt"),
    ],
    ["Werkzeug", settings?.toolVersion ?? MISSING],
    ["Seed", settings?.seed?.toString() ?? MISSING],
    ["Präzision", settings?.precision ?? MISSING],
    ["Toleranz", settings?.tolerance?.toString() ?? MISSING],
    ["Ausgewertete Punkte", s.count?.toString() ?? MISSING],
  ];
  return (
    <dl className="simulation-settings">
      {rows.map(([label, value]) => (
        <div key={label}>
          <dt>{label}</dt>
          <dd>{value}</dd>
        </div>
      ))}
      <div>
        <dt>Parameter und Bedingungen</dt>
        <dd>
          {settings === null ? (
            MISSING
          ) : (
            <ul>
              {Object.entries(settings.parameters).map(([name, value]) => (
                <li key={name}>
                  <code>
                    {name}: {show(value)}
                  </code>
                </li>
              ))}
            </ul>
          )}
        </dd>
      </div>
    </dl>
  );
}
