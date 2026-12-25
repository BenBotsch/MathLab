import { Fragment, useState } from "react";
import { getMethodExperience, type MethodStats } from "../api";
import { errorText } from "../errorText";
import { useLoad } from "../useLoad";
import { percent } from "./MetricsDashboard";
import { formatDuration } from "./RunHeader";
import { EmptyState } from "./ui/EmptyState";
import { ErrorState } from "./ui/ErrorState";
import { Field } from "./ui/Field";
import { Panel } from "./ui/Panel";

const rate = (value: number | null | undefined) =>
  value == null ? "kein Versuch beendet" : percent(value);

const list = (items: readonly string[], empty = "keine") =>
  items.length === 0 ? empty : items.join(", ");

function Statistics({ stats }: { stats: MethodStats }) {
  const fields: readonly (readonly [string, string])[] = [
    [
      "Anwendungsfälle",
      `Versuche: ${stats.attempts}, Probleme: ${stats.problems}`,
    ],
    [
      "Erfolg",
      `verifiziert: ${stats.verified} von ${stats.finished} beendeten (${rate(stats.success_rate)})`,
    ],
    [
      "Erfolg nach Problemklasse",
      list(
        Object.entries(stats.success_by_class).map(
          ([name, value]) => `${name}: ${rate(value)}`,
        ),
      ),
    ],
    [
      "Beobachtet gültig in",
      list(stats.observed_valid_classes, "noch keiner Klasse"),
    ],
    [
      "Durchschnittliche Suche",
      [
        stats.mean_model_calls == null
          ? "Modellaufrufe nicht erfasst"
          : `Modellaufrufe: ${stats.mean_model_calls.toFixed(1)}`,
        stats.mean_duration_ms == null
          ? "Dauer nicht erfasst"
          : `Dauer: ${formatDuration(stats.mean_duration_ms / 1000)}`,
      ].join(", "),
    ],
    [
      "Häufige Fehler",
      list(stats.common_failures.map((c) => `${c.key} (${c.count})`)),
    ],
    [
      "Hilfreiche Kombinationen",
      list(stats.helpful_combinations.map((c) => `${c.key} (${c.count})`)),
    ],
    [
      "Modellkonfigurationen",
      list(
        stats.preferred_models.map(
          (m) =>
            `${m.configuration} (verifiziert: ${m.verified} von ${m.attempts})`,
        ),
      ),
    ],
  ];
  return (
    <article className="method-card" aria-label={stats.method}>
      <h4>{stats.method}</h4>
      <dl>
        {fields.map(([term, value]) => (
          <Fragment key={term}>
            <dt>{term}</dt>
            <dd>{value}</dd>
          </Fragment>
        ))}
      </dl>
    </article>
  );
}

/**
 * Experience statistics per proof method (ARCH §5.2; F-21.17), for all problem classes or one.
 * Success counts only proofs the checker verified. A method is the strategy of an attempt, so the
 * agents' own strategies appear beside the catalogue methods.
 */
export function MethodStatistics({ fetchFn }: { fetchFn: typeof fetch }) {
  const [problemClass, setProblemClass] = useState("");
  const { data, error, reload } = useLoad(
    (f) => getMethodExperience(problemClass || null, f),
    fetchFn,
    problemClass,
  );
  // The choices stay while the answer for another class is loading.
  const [classes, setClasses] = useState<readonly string[]>([]);
  if (data !== undefined && data.problem_classes !== classes)
    setClasses(data.problem_classes);
  const current = data ?? null;
  const used = current?.methods.filter((m) => m.attempts > 0) ?? [];
  const unused = current?.methods.filter((m) => m.attempts === 0) ?? [];
  return (
    <Panel
      className="method-statistics"
      label="Erfahrungsstatistik"
      title="Erfahrungsstatistik je Methode"
      level={3}
    >
      <Field label={<>Problemklasse </>}>
        <select
          value={problemClass}
          onChange={(event) => setProblemClass(event.target.value)}
        >
          <option value="">Alle</option>
          {classes.map((name) => (
            <option key={name} value={name}>
              {name}
            </option>
          ))}
        </select>
      </Field>
      {error !== undefined ? (
        <ErrorState onRetry={reload}>
          Statistik nicht ladbar: {errorText(error)}
        </ErrorState>
      ) : current === null ? (
        <p>Statistik wird geladen …</p>
      ) : (
        <>
          {used.length === 0 && (
            <EmptyState>Noch kein Beweisversuch erfasst.</EmptyState>
          )}
          {used.map((stats) => (
            <Statistics key={stats.method} stats={stats} />
          ))}
          {unused.length > 0 && (
            <p>Ohne Versuch: {unused.map((m) => m.method).join(", ")}</p>
          )}
        </>
      )}
    </Panel>
  );
}
