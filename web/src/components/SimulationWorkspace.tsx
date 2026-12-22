import { useCallback, useEffect, useMemo, useState } from "react";
import { listRuns, type RunStatus } from "../api";
import { LEVEL_LABEL } from "../hypothesis";
import {
  comparisonKey,
  extent,
  measured,
  measuresOf,
  parametersOf,
  simulationsOf,
  type Extent,
  type Measure,
  type Simulation,
} from "../simulation";
import { calculationsOf, type Calculation } from "../symbolic";
import { useRunEvents, type RunEvents } from "../useRunEvents";
import {
  MARK_LABEL,
  MEASURE_LABEL,
  sampleText,
  SimulationPlot,
} from "./SimulationPlot";
import { ExperimentChange } from "./ExperimentChange";
import { TrustBadge } from "./SymbolicWorkspace";

const MISSING = "nicht erfasst";
/** Simulations shown at first; the others can be switched on. */
const SHOWN = 4;

const EXPERIMENT_LABEL: Record<string, string> = {
  sample: "Zufällige Stichprobe",
  real_root_count: "Anzahl reeller Nullstellen",
  scan: "Abtastung auf einem Gitter",
  series: "Partialsummen",
};

/** Follows one run and hands its events up, so that two runs can be compared. */
function RunFeed({
  runId,
  fetchFn,
  onChange,
}: {
  runId: string;
  fetchFn: typeof fetch;
  onChange: (runId: string, state: RunEvents) => void;
}) {
  const state = useRunEvents(runId, fetchFn);
  useEffect(() => onChange(runId, state), [runId, state, onChange]);
  return null;
}

const nameOf = ({ id, settings, version }: Simulation): string =>
  settings === null
    ? `Simulation ${id}`
    : `${EXPERIMENT_LABEL[settings.experiment] ?? settings.experiment}, Seed ${settings.seed ?? MISSING}${version !== null && version > 1 ? `, Version ${version}` : ""}`;

/** Runs in which a command still takes effect (Control API: running or paused). */
const CHANGEABLE: readonly RunStatus[] = ["RUNNING", "PAUSED"];

const show = (value: unknown): string =>
  typeof value === "string" ? value : JSON.stringify(value);

function Settings({ simulation: s }: { simulation: Simulation }) {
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

function Findings({ simulation: s }: { simulation: Simulation }) {
  const items = [
    ...s.marks.map(
      (m) =>
        `${MARK_LABEL[m.kind]}: ${s.markParameter ?? ""} zwischen ${m.low} und ${m.high}${m.change === null ? "" : ` (${m.change})`}`,
    ),
    ...(s.minimum ? [`Minimum: ${sampleText(s.minimum, "value")}`] : []),
    ...(s.maximum ? [`Maximum: ${sampleText(s.maximum, "value")}`] : []),
    ...(s.nonFinite ? [`Nicht endliche Werte: ${s.nonFinite}`] : []),
    ...(s.violations === null
      ? []
      : [`Verletzungen der Behauptung: ${s.violations}`]),
  ];
  return (
    <section aria-label="Befunde">
      <h4>Befunde</h4>
      {items.length === 0 ? (
        <p>
          {s.settings === null ? MISSING : "Keine Auffälligkeiten erfasst."}
        </p>
      ) : (
        <ul>
          {items.map((text, i) => (
            <li key={i}>{text}</li>
          ))}
        </ul>
      )}
      <h4>Vermutungen</h4>
      {s.hypotheses.length === 0 ? (
        <p>Keine Vermutung aus dieser Simulation.</p>
      ) : (
        <ul>
          {s.hypotheses.map((h) => (
            <li key={h.id}>
              {h.statement} <strong>({LEVEL_LABEL[h.level]})</strong>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function SampleTable({
  simulation,
  measure,
}: {
  simulation: Simulation;
  measure: Measure;
}) {
  const names = parametersOf([simulation]);
  return (
    <details>
      <summary>Stichproben als Tabelle ({simulation.samples.length})</summary>
      <div className="simulation-table">
        <table>
          <thead>
            <tr>
              <th scope="col">Index</th>
              {names.map((n) => (
                <th key={n} scope="col">
                  {n}
                </th>
              ))}
              <th scope="col">{MEASURE_LABEL[measure]}</th>
              <th scope="col">Behauptung</th>
            </tr>
          </thead>
          <tbody>
            {simulation.samples.map((s) => (
              <tr key={s.index}>
                <td>{s.index}</td>
                {names.map((n) => (
                  <td key={n}>{s.point[n] ?? ""}</td>
                ))}
                <td>
                  {measured(s, measure).join("; ") ||
                    (measure === "roots" ? "keine" : "nicht endlich")}
                </td>
                <td>{s.violates ? "verletzt" : ""}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}

/** Symbolic and formal results of the runs, each with its own event and trust level. */
function OtherEvidence({
  calculations,
}: {
  calculations: readonly Calculation[];
}) {
  const checked = calculations.filter((c) => c.reconstruction !== null);
  return (
    <>
      <section aria-label="Symbolik">
        <h3>Symbolik</h3>
        <p className="inspector-source">
          Event <code>symbolic.calculation.completed</code>
        </p>
        {calculations.length === 0 ? (
          <p>Keine symbolischen Rechnungen vorhanden.</p>
        ) : (
          <ul>
            {calculations.map((c) => (
              <li key={c.eventId}>
                <code>{c.expression.text}</code> → <code>{c.result.text}</code>{" "}
                <TrustBadge trust="SYMBOLICALLY_DERIVED" />
              </li>
            ))}
          </ul>
        )}
      </section>
      <section aria-label="Formale Prüfung">
        <h3>Formale Prüfung</h3>
        <p className="inspector-source">
          Event <code>symbolic.reconstruction.completed</code>
        </p>
        {checked.length === 0 ? (
          <p>Kein Ergebnis einer formalen Prüfung vorhanden.</p>
        ) : (
          <ul>
            {checked.map((c) => (
              <li key={c.eventId}>
                <code>
                  {c.expression.text} = {c.result.text}
                </code>{" "}
                {c.reconstruction?.proof ? (
                  <>
                    <TrustBadge trust="FORMALLY_VERIFIED" /> Prüfergebnis{" "}
                    <code>{c.reconstruction.proof.resultId}</code>
                  </>
                ) : (
                  "Formal nicht bestätigt, damit nicht widerlegt."
                )}
              </li>
            ))}
          </ul>
        )}
      </section>
    </>
  );
}

function Select({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: string;
  options: readonly (readonly [value: string, text: string])[];
  onChange: (value: string) => void;
}) {
  return (
    <label>
      {label}{" "}
      <select value={value} onChange={(e) => onChange(e.target.value)}>
        {options.map(([id, text]) => (
          <option key={id} value={id}>
            {text}
          </option>
        ))}
      </select>
    </label>
  );
}

function SimulationCard({
  simulation: s,
  peers,
  xChoice,
  yChoice,
  measureChoice,
  canChange,
  fetchFn,
}: {
  simulation: Simulation;
  /** Shown simulations with the same experiment and parameters, including this one. */
  peers: readonly Simulation[];
  xChoice: string | undefined;
  yChoice: string;
  measureChoice: Measure;
  /** The run is live and this simulation can be changed (F-20.18). */
  canChange: boolean;
  fetchFn: typeof fetch;
}) {
  // A choice this simulation has no data for falls back to its own parameter or the value.
  const names = parametersOf([s]);
  const xName =
    xChoice !== undefined && names.includes(xChoice) ? xChoice : names[0];
  const yName = yChoice !== xName && names.includes(yChoice) ? yChoice : null;
  const measure = measuresOf([s]).includes(measureChoice)
    ? measureChoice
    : "value";
  const rows = peers.flatMap((p) => [
    ...p.samples,
    ...(measure === "value"
      ? [p.minimum, p.maximum].filter((e) => e !== null)
      : []),
  ]);
  const along = (name: string): Extent | null =>
    extent(rows.flatMap((r) => r.point[name] ?? []));
  const values = extent(rows.flatMap((r) => measured(r, measure)));
  const xExtent = xName === undefined ? null : along(xName);
  const yExtent = yName === null ? values : along(yName);
  return (
    <article className="symbolic-calculation" aria-label={nameOf(s)}>
      <h3>
        {nameOf(s)}{" "}
        <span className="status-badge" data-role="primary">
          <span aria-hidden="true">≈</span>
          <span>Experimentell</span>
        </span>
      </h3>
      <p className="inspector-source">
        Run <code>{s.runId}</code> · Simulation <code>{s.id}</code>
        {s.derivedFrom !== null && (
          <>
            {" "}
            · Version {s.version ?? "?"}, abgeleitet von{" "}
            <code>{s.derivedFrom}</code>
          </>
        )}
      </p>
      {xName !== undefined && xExtent && yExtent && values ? (
        <SimulationPlot
          simulation={s}
          xName={xName}
          yName={yName}
          measure={measure}
          xExtent={xExtent}
          yExtent={yExtent}
          valueExtent={values}
        />
      ) : (
        <p>Keine darstellbaren Stichproben.</p>
      )}
      <Settings simulation={s} />
      <Findings simulation={s} />
      <SampleTable simulation={s} measure={measure} />
      {canChange && <ExperimentChange simulation={s} fetchFn={fetchFn} />}
    </article>
  );
}

const LEGEND = [
  ["plot-mark", "critical", "M8 0V16", MARK_LABEL.critical],
  ["plot-mark", "sign-change", "M8 0V16", MARK_LABEL["sign-change"]],
  ["plot-mark", "discontinuity", "M8 0V16", MARK_LABEL.discontinuity],
  ["plot-extreme", undefined, "M2 13h12l-6 -10z", "Maximum"],
  ["plot-extreme", undefined, "M2 3h12l-6 10z", "Minimum"],
  ["plot-violation", undefined, "M4 4l8 8m0 -8l-8 8", "Verletzt Behauptung"],
  ["plot-undefined", undefined, "M8 16v-8", "Nicht endlich"],
] as const;

function Legend() {
  return (
    <ul className="simulation-legend" aria-label="Legende">
      {LEGEND.map(([className, mark, d, label]) => (
        <li key={label}>
          <svg viewBox="0 0 16 16" aria-hidden="true">
            <path className={className} data-mark={mark} d={d} />
          </svg>
          {label}
        </li>
      ))}
    </ul>
  );
}

/**
 * Simulation workspace (UI §11.2, §11.3; F-21.04): follows one run live, optionally next to a
 * second one, and shows its simulations as plots with settings and findings. Numerical, symbolic
 * and formal results stay in separate sections because they come from separate events.
 */
export function SimulationWorkspace({
  fetchFn = fetch,
  initialRunId = null,
  replayAt = null,
  onSelectRun,
}: {
  fetchFn?: typeof fetch;
  initialRunId?: string | null;
  /** Tells the shell which run was picked, so the URL names it. */
  onSelectRun?: (runId: string) => void;
  /** Set in replay: a historical state is read-only, so no parameter can be changed (UI §9.3). */
  replayAt?: number | null;
}) {
  const [runs, setRuns] = useState<readonly string[] | null>(null);
  const [statuses, setStatuses] = useState<Readonly<Record<string, RunStatus>>>(
    {},
  );
  const [runsFailed, setRunsFailed] = useState(false);
  const [chosenRun, setChosenRun] = useState(initialRunId);
  // Another run selected from outside, e.g. through the URL, replaces the choice (F-15.26).
  const [seenRun, setSeenRun] = useState(initialRunId);
  if (initialRunId !== seenRun) {
    setSeenRun(initialRunId);
    setChosenRun(initialRunId);
  }
  const [otherRun, setOtherRun] = useState("");
  const [feeds, setFeeds] = useState<Readonly<Record<string, RunEvents>>>({});
  const [toggled, setToggled] = useState<Readonly<Record<string, boolean>>>({});
  const [xChoice, setXChoice] = useState<string | null>(null);
  const [yChoice, setYChoice] = useState<string | null>(null);
  const [measureChoice, setMeasureChoice] = useState<Measure>("value");

  useEffect(() => {
    let active = true;
    listRuns(fetchFn).then(
      (r) => {
        if (!active) return;
        setRunsFailed(false);
        setRuns(r.runs.map(({ run_id }) => run_id));
        setStatuses(
          Object.fromEntries(r.runs.map((x) => [x.run_id, x.status])),
        );
      },
      () => active && setRunsFailed(true),
    );
    return () => {
      active = false;
    };
  }, [fetchFn]);
  const onChange = useCallback(
    (runId: string, state: RunEvents) =>
      setFeeds((all) => ({ ...all, [runId]: state })),
    [],
  );

  const runId =
    chosenRun !== null && runs?.includes(chosenRun) ? chosenRun : runs?.[0];
  const followed = useMemo(
    () =>
      runId === undefined
        ? []
        : otherRun !== "" && otherRun !== runId
          ? [runId, otherRun]
          : [runId],
    [runId, otherRun],
  );
  const { simulations, calculations } = useMemo(() => {
    const events = followed.map((id) => {
      const feed = feeds[id];
      return feed?.kind === "loaded" ? feed.events : [];
    });
    return {
      simulations: events.flatMap(simulationsOf),
      calculations: events.flatMap(calculationsOf),
    };
  }, [followed, feeds]);

  if (runsFailed) return <p role="alert">Runs konnten nicht geladen werden.</p>;
  if (runs === null) return <p role="status">Runs laden …</p>;

  // Each run starts with its first simulations, so a second run is visible at once.
  // A changed version is shown next to the simulation it derives from (F-20.18).
  const byId = new Map(simulations.map((s) => [s.id, s]));
  const byDefault = (s: Simulation, depth = 0): boolean => {
    const origin = s.derivedFrom === null ? undefined : byId.get(s.derivedFrom);
    return (
      simulations.filter((o) => o.runId === s.runId).indexOf(s) <
        SHOWN / followed.length ||
      (origin !== undefined && depth < simulations.length
        ? byDefault(origin, depth + 1)
        : false)
    );
  };
  const isShown = (s: Simulation) => toggled[s.id] ?? byDefault(s);
  const shown = simulations.filter(isShown);
  const names = parametersOf(shown);
  const x = xChoice !== null && names.includes(xChoice) ? xChoice : names[0];
  const others = names.filter((n) => n !== x);
  // Two varied parameters form a surface unless the user chose otherwise.
  const y =
    yChoice !== null && (yChoice === "" || others.includes(yChoice))
      ? yChoice
      : (others[0] ?? "");
  const measures = measuresOf(shown);
  const measure = measures.includes(measureChoice) ? measureChoice : "value";
  const failed = followed.filter((id) => feeds[id]?.kind === "failed");
  const loading = followed.some(
    (id) => (feeds[id]?.kind ?? "loading") === "loading",
  );
  return (
    <section aria-label="Simulation Workspace">
      <h2>Simulation</h2>
      <p className="placeholder">
        Simulationen sind Evidenz und kein Beweis. Die Plots zeigen eine Auswahl
        der ausgewerteten Punkte, die Befunde beziehen sich auf alle.
      </p>
      {followed.map((id) => (
        <RunFeed key={id} runId={id} fetchFn={fetchFn} onChange={onChange} />
      ))}
      {runId === undefined ? (
        <p>Keine Runs vorhanden.</p>
      ) : (
        <>
          <div className="simulation-controls">
            <Select
              label="Run"
              value={runId}
              options={runs.map((id) => [id, id])}
              onChange={(id) => {
                setChosenRun(id);
                onSelectRun?.(id);
              }}
            />
            <Select
              label="Vergleichen mit"
              value={followed[1] ?? ""}
              options={[
                ["", "keinem Run"],
                ...runs
                  .filter((id) => id !== runId)
                  .map((id) => [id, id] as const),
              ]}
              onChange={setOtherRun}
            />
            {x !== undefined && (
              <>
                <Select
                  label="Parameter"
                  value={x}
                  options={names.map((n) => [n, n])}
                  onChange={setXChoice}
                />
                {others.length > 0 && (
                  <Select
                    label="Zweiter Parameter"
                    value={y}
                    options={[
                      ["", "keiner"],
                      ...others.map((n) => [n, n] as const),
                    ]}
                    onChange={setYChoice}
                  />
                )}
                <Select
                  label="Größe"
                  value={measure}
                  options={measures.map((m) => [m, MEASURE_LABEL[m]])}
                  onChange={(m) => setMeasureChoice(m as Measure)}
                />
              </>
            )}
          </div>
          {failed.length > 0 && (
            <p role="alert">Events nicht geladen für: {failed.join(", ")}</p>
          )}
          {loading && <p role="status">Events laden …</p>}
          <section aria-label="Numerik">
            <h3>Numerik</h3>
            <p className="inspector-source">
              Events <code>simulation.run.completed</code> und{" "}
              <code>simulation.sample.received</code>
            </p>
            {simulations.length === 0 ? (
              !loading && <p>Keine Simulationen vorhanden.</p>
            ) : (
              <>
                {simulations.length > 1 && (
                  <fieldset className="simulation-choice">
                    <legend>Angezeigte Simulationen</legend>
                    {simulations.map((s, i) => (
                      <label key={s.id}>
                        <input
                          type="checkbox"
                          checked={isShown(s)}
                          onChange={(e) =>
                            setToggled({ ...toggled, [s.id]: e.target.checked })
                          }
                        />{" "}
                        {i + 1}. {nameOf(s)}
                        {followed.length > 1 && ` (${s.runId})`}
                      </label>
                    ))}
                    <p className="inspector-source">
                      Simulationen mit gleichem Experiment und gleichen
                      Parametern haben gleiche Achsen.
                    </p>
                  </fieldset>
                )}
                <Legend />
                <div className="simulation-grid">
                  {shown.map((s) => (
                    <SimulationCard
                      key={s.id}
                      simulation={s}
                      peers={shown.filter(
                        (p) => comparisonKey(p) === comparisonKey(s),
                      )}
                      xChoice={x}
                      yChoice={y}
                      measureChoice={measure}
                      canChange={
                        replayAt === null &&
                        s.single &&
                        s.settings !== null &&
                        CHANGEABLE.includes(statuses[s.runId] ?? "COMPLETED")
                      }
                      fetchFn={fetchFn}
                    />
                  ))}
                </div>
              </>
            )}
          </section>
          <OtherEvidence calculations={calculations} />
        </>
      )}
    </section>
  );
}
