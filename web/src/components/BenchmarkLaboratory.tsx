import { useState } from "react";
import {
  getLabComparison,
  getLabConfigurations,
  type LabComparison,
  type LabConfiguration,
  type LabConfigurationKind,
} from "../api";
import { errorText } from "../errorText";
import { useLoad } from "../useLoad";
import { percent } from "./MetricsDashboard";
import { formatDuration } from "./RunHeader";
import { DataTable } from "./ui/DataTable";
import { EmptyState } from "./ui/EmptyState";
import { ErrorState } from "./ui/ErrorState";
import { Field } from "./ui/Field";
import { Panel } from "./ui/Panel";

const KINDS: readonly (readonly [LabConfigurationKind, string])[] = [
  ["MODEL", "Modellversionen"],
  ["ABLATION", "Ablationen"],
  ["STRATEGY", "Strategien"],
  ["TRAINING", "Trainingsläufe"],
];
const NOT_MEASURED = "nicht erfasst";

/** Seeds as `1, 2` or, for more than two in a row, `0–9`. */
export function seedText(configuration: LabConfiguration): string {
  const seeds = configuration.runs
    .flatMap((run) => (run.seed === null ? [] : [run.seed]))
    .sort((a, b) => a - b);
  const [first, last] = [seeds[0], seeds[seeds.length - 1]];
  if (first === undefined || last === undefined)
    return "ein Lauf, ohne Wiederholung";
  return seeds.length > 2 && last - first === seeds.length - 1
    ? `${first}–${last}`
    : seeds.join(", ");
}

/** Recorded verdicts were replayed: no model ran and no time passed. */
const replayed = ({ budget }: LabConfiguration) => budget.runtime_seconds === 0;

/** The t interval of F-11.12 knows no bounds, a success rate does. */
const interval = ({ ci_low, ci_high }: { ci_low: number; ci_high: number }) =>
  `${percent(Math.max(0, ci_low))} bis ${percent(Math.min(1, ci_high))}`;

export function budgetText(configuration: LabConfiguration): string {
  const { budget } = configuration;
  return [
    `${replayed(configuration) ? "Taktikversuche" : "Modellaufrufe"} je Aufgabe: ${budget.model_calls}`,
    budget.tokens === null
      ? "Tokens: unbegrenzt"
      : `Tokens: ${budget.tokens.toLocaleString("de-DE")}`,
    replayed(configuration)
      ? "Laufzeit: entfällt"
      : `Laufzeit: ${formatDuration(budget.runtime_seconds)}`,
  ].join(", ");
}

const points = (value: number) =>
  `${value > 0 ? "+" : ""}${(value * 100).toFixed(1)}`;

function costText(configuration: LabConfiguration): string {
  const cost = configuration.cost_per_run;
  if (cost === null) return NOT_MEASURED;
  if (replayed(configuration))
    return `Taktikversuche: ${cost.model_calls.toFixed(1)}, sonst nichts verbraucht`;
  return [
    `Modellaufrufe: ${cost.model_calls.toFixed(1)}`,
    `Tokens: ${cost.tokens === null ? NOT_MEASURED : Math.round(cost.tokens).toLocaleString("de-DE")}`,
    `Laufzeit: ${formatDuration(cost.runtime_seconds)}`,
  ].join(", ");
}

function verdict({ report, significant }: LabComparison): string {
  if (report.a.std === 0 && report.b.std === 0)
    return "Auf beiden Seiten liefert jeder Seed denselben Wert. Die Intervalle fallen auf einen Punkt zusammen und belegen weder einen Unterschied noch Gleichstand. Meist wurden zu wenige Aufgaben oder Seeds gemessen.";
  if (!significant)
    return "Kein Unterschied belegt: Das Intervall der Differenz enthält 0.";
  return `${report.difference_mean > 0 ? "A" : "B"} löst mehr Aufgaben: Das Intervall der Differenz enthält 0 nicht.`;
}

function Comparison({
  a,
  b,
  fetchFn,
}: {
  a: string;
  b: string;
  fetchFn: typeof fetch;
}) {
  const { data, error, reload } = useLoad(
    (f) => getLabComparison(a, b, f),
    fetchFn,
    JSON.stringify([a, b]),
  );
  if (error !== undefined)
    return (
      <ErrorState onRetry={reload}>
        Vergleich nicht ladbar: {errorText(error)}
      </ErrorState>
    );
  if (data === undefined) return <p role="status">Vergleich laden …</p>;
  const { report } = data;
  const level = `${(report.confidence * 100).toFixed(0)}-%-Intervall`;
  const sides = [data.a, data.b] as const;
  const spreads = [report.a, report.b] as const;
  const settings = [
    ...new Set(sides.flatMap((side) => Object.keys(side.settings))),
  ].filter((name) => data.a.settings[name] !== data.b.settings[name]);
  const rows: readonly (readonly [string, string, string])[] = [
    ["Benchmark", data.a.benchmark, data.b.benchmark],
    ["Budget", budgetText(data.a), budgetText(data.b)],
    ["Seeds", seedText(data.a), seedText(data.b)],
    [
      "Gelöst je Seed",
      ...(sides.map((side) =>
        side.runs.map((run) => `${run.solved}/${run.problems}`).join(", "),
      ) as [string, string]),
    ],
    [
      "Erfolgsquote, Mittel",
      percent(spreads[0].mean),
      percent(spreads[1].mean),
    ],
    [`Erfolgsquote, ${level}`, ...(spreads.map(interval) as [string, string])],
    [
      "Standardabweichung",
      ...(spreads.map((s) => `${(s.std * 100).toFixed(1)} Prozentpunkte`) as [
        string,
        string,
      ]),
    ],
    ["Ressourcen je Lauf", costText(data.a), costText(data.b)],
    [
      "Code-Commit",
      data.a.code_commit?.slice(0, 12) ?? NOT_MEASURED,
      data.b.code_commit?.slice(0, 12) ?? NOT_MEASURED,
    ],
    ["Quelle", data.a.source, data.b.source],
    ...settings.map(
      (name) =>
        [
          `Abweichung: ${name}`,
          data.a.settings[name] ?? "–",
          data.b.settings[name] ?? "–",
        ] as const,
    ),
  ];
  return (
    <Panel label="Ergebnis des Vergleichs" level={3}>
      <p>
        <strong>
          Differenz A − B: {points(report.difference_mean)} Prozentpunkte
        </strong>{" "}
        ({level}: {points(report.difference_ci_low)} bis{" "}
        {points(report.difference_ci_high)})
      </p>
      <p>{verdict(data)}</p>
      <DataTable
        aria-label="A/B-Vergleich"
        columns={["Größe", `A: ${data.a.name}`, `B: ${data.b.name}`]}
      >
        <tbody>
          {rows.map(([name, left, right]) => (
            <tr key={name}>
              <th scope="row">{name}</th>
              <td>{left}</td>
              <td>{right}</td>
            </tr>
          ))}
        </tbody>
      </DataTable>
      <p>
        Die Intervalle erfassen nur die Streuung zwischen den Seeds, nicht die
        Auswahl der Aufgaben. Grenzen einer Erfolgsquote sind auf 0 bis 100 %
        gekappt.
        {sides.some(replayed) &&
          " Gemessen wurde an aufgezeichneten Lean-Urteilen, nicht mit einer neuen Prüfung. Verschiedene Datensatzversionen können zu derselben Aufgabe verschiedene Urteile enthalten."}
      </p>
    </Panel>
  );
}

function Choice({
  label,
  value,
  choices,
  onChange,
}: {
  label: string;
  value: string;
  choices: readonly LabConfiguration[];
  onChange: (id: string) => void;
}) {
  return (
    <Field label={`${label} `}>
      <select value={value} onChange={(event) => onChange(event.target.value)}>
        <option value="">bitte wählen</option>
        {KINDS.map(([kind, title]) => {
          const entries = choices.filter((c) => c.kind === kind);
          return (
            entries.length > 0 && (
              <optgroup key={kind} label={title}>
                {entries.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                    {c.active ? " (aktiv)" : ""} · Seeds {seedText(c)}
                  </option>
                ))}
              </optgroup>
            )
          );
        })}
      </select>
    </Field>
  );
}

/**
 * Model and Benchmark Laboratory (UI §2.1, §13.3; F-21.06): stored measurements of models,
 * strategies, ablations and training runs, and two of them side by side with budget, seeds and
 * confidence intervals. It starts no measurement.
 */
export function BenchmarkLaboratory({ fetchFn }: { fetchFn: typeof fetch }) {
  const { data, error, reload } = useLoad(getLabConfigurations, fetchFn, "");
  const [a, setA] = useState("");
  const [b, setB] = useState("");
  if (data === undefined)
    return error === undefined ? (
      <p role="status">Messungen laden …</p>
    ) : (
      <ErrorState onRetry={reload}>
        Messungen nicht ladbar: {errorText(error)}
      </ErrorState>
    );
  const all = data.configurations;
  const inGroup = (group: string | null) =>
    group === null ? [] : all.filter((c) => c.group === group);
  const choicesA = all.filter((c) => inGroup(c.group).length > 1);
  const chosen = choicesA.find((c) => c.id === a);
  const choicesB = inGroup(chosen?.group ?? null).filter((c) => c.id !== a);
  const other = choicesB.find((c) => c.id === b);

  return (
    <Panel
      className="benchmark-laboratory"
      label="Models & Benchmarks"
      level={2}
    >
      {all.length === 0 ? (
        <EmptyState>Keine Messungen gespeichert.</EmptyState>
      ) : (
        <>
          <Panel label="A/B-Vergleich wählen" level={3}>
            <p>
              Für B stehen nur Messungen zur Wahl, die dieselben Aufgaben und
              dasselbe Budget haben wie A und mit mindestens zwei Seeds
              wiederholt wurden.
            </p>
            {choicesA.length === 0 ? (
              <EmptyState>Keine zwei Messungen sind vergleichbar.</EmptyState>
            ) : (
              <div className="lab-choices">
                <Choice
                  label="Konfiguration A"
                  value={chosen?.id ?? ""}
                  choices={choicesA}
                  onChange={setA}
                />
                <Choice
                  label="Konfiguration B"
                  value={other?.id ?? ""}
                  choices={choicesB}
                  onChange={setB}
                />
              </div>
            )}
          </Panel>
          {chosen && other && (
            <Comparison a={chosen.id} b={other.id} fetchFn={fetchFn} />
          )}
          {KINDS.map(([kind, title]) => {
            const entries = all.filter((c) => c.kind === kind);
            return (
              entries.length > 0 && (
                <Panel key={kind} label={title} level={3}>
                  <DataTable
                    aria-label={title}
                    columns={[
                      "Konfiguration",
                      "Benchmark",
                      "Budget",
                      "Seeds",
                      "Erfolgsquote",
                      "95-%-Intervall",
                      "Ressourcen je Lauf",
                    ]}
                  >
                    <tbody>
                      {entries.map((c) => (
                        <tr key={c.id}>
                          <th scope="row">
                            {c.name}
                            {c.active && " (aktiv)"}
                            {c.description !== null && ` – ${c.description}`}
                          </th>
                          <td>{c.benchmark}</td>
                          <td>{budgetText(c)}</td>
                          <td>{seedText(c)}</td>
                          <td>
                            {percent(
                              c.spread?.mean ?? c.runs[0]?.success_rate ?? 0,
                            )}
                          </td>
                          <td>
                            {c.spread === null
                              ? "keines, nicht wiederholt"
                              : interval(c.spread)}
                          </td>
                          <td>{costText(c)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </DataTable>
                </Panel>
              )
            );
          })}
        </>
      )}
    </Panel>
  );
}
