import { useState } from "react";
import {
  getArtifactText,
  getRun,
  sendCommand,
  type EventEnvelope,
} from "../api";
import { Latex } from "./Latex";
import { errorText } from "../errorText";
import {
  alternatives,
  nodeDetails,
  type Alternative,
  stateDiff,
  type DiffGoal,
  type StateDiff,
  type StepCheck,
} from "../inspector";
import { attemptInfo, type AttemptInfo } from "../attempt";
import { nodeLemmas, type LemmaEntry } from "../provenance";
import { eventsUntil } from "../replay";
import {
  highlightLean,
  leanMessages,
  parseAxiomReport,
  parseLog,
  parseManifest,
  stepVerification,
  type AxiomReport,
  type CheckLog,
  type StepVerification,
} from "../verification";
import { useRunEvents } from "../useRunEvents";

const GOAL_CHANGE: Record<DiffGoal["change"], { sign: string; label: string }> =
  {
    CLOSED: { sign: "−", label: "geschlossen" },
    ADDED: { sign: "+", label: "hinzugefügt" },
    UNCHANGED: { sign: "=", label: "unverändert" },
  };

const STEP_CHECK: Record<StepCheck, string> = {
  VERIFIED: "vom Prüfer bestätigt",
  REJECTED: "abgelehnt",
  UNCHECKED: "nicht geprüft",
};

/** One goal of the diff; sign and label mark the change, not colour alone (UI §14.2). */
function DiffGoalView({ goal }: { goal: DiffGoal }) {
  const { sign, label } = GOAL_CHANGE[goal.change];
  return (
    <li className="diff-goal" data-change={goal.change}>
      <span className="diff-mark">
        {sign} {label}
      </span>
      <pre className="inspector-lean">
        {goal.hypotheses.map((line, i) => (
          <span key={i} className="diff-line" data-change={line.change}>
            {line.change === "ADDED" ? "+ " : "  "}
            {line.text}
            {"\n"}
          </span>
        ))}
        <span className="diff-line" data-change={goal.target.change}>
          {goal.target.change === "ADDED" ? "+ " : "  "}⊢ {goal.target.text}
        </span>
      </pre>
    </li>
  );
}

/** Proof state before and after the step of a node as a diff (UI §7.1 point 4; F-17.02). */
export function StateDiffView({ diff }: { diff: StateDiff }) {
  return (
    <section aria-label="Proof State Diff">
      <h4>Proof State Diff</h4>
      <p>
        Schritt <code>{diff.tactic}</code>: {STEP_CHECK[diff.check]}
      </p>
      <ul className="diff-goals">
        <DiffGoalView goal={diff.expanded} />
        {diff.added.map((goal) => (
          <DiffGoalView key={goal.nodeId} goal={goal} />
        ))}
        {diff.unchanged.map((goal) => (
          <DiffGoalView key={goal.nodeId} goal={goal} />
        ))}
      </ul>
      {diff.added.length === 0 && (
        <p className="placeholder">Der Schritt öffnet keine neuen Ziele.</p>
      )}
      {!diff.recorded && (
        <p className="placeholder">
          Die offenen Ziele vor und nach dem Schritt sind nicht erfasst; weitere
          offene Ziele fehlen daher in dieser Ansicht.
        </p>
      )}
      <p className="inspector-source">
        Zustand vorher <code>{diff.fingerprintBefore ?? "nicht erfasst"}</code>,
        nachher <code>{diff.fingerprintAfter ?? "nicht erfasst"}</code>
      </p>
    </section>
  );
}

type Loaded =
  | { readonly kind: "idle" }
  | { readonly kind: "loading" }
  | { readonly kind: "failed" }
  | {
      readonly kind: "loaded";
      readonly source: string;
      readonly log: CheckLog;
      readonly axioms: AxiomReport | null;
    };

/** Axiom report; `sorry` and disallowed axioms are marked with text, not colour alone. */
export function AxiomReportView({ report }: { report: AxiomReport }) {
  return (
    <section aria-label="Axiomreport">
      <h5>
        Axiomreport
        {report.theorem && (
          <>
            {" "}
            für <code>{report.theorem}</code>
          </>
        )}
      </h5>
      {report.axioms.length === 0 ? (
        <p>Keine Axiome.</p>
      ) : (
        <ul className="axiom-list">
          {report.axioms.map((a) => {
            const sorry = report.sorry.includes(a);
            const rejected = report.rejected.includes(a);
            return (
              <li key={a} data-rejected={sorry || rejected || undefined}>
                <code>{a}</code>
                {sorry && <strong> sorry</strong>}
                {rejected && <strong> nicht erlaubt</strong>}
              </li>
            );
          })}
        </ul>
      )}
      {report.sorry.length > 0 && <p role="alert">Der Beweis enthält sorry.</p>}
      {report.rejected.length > 0 && (
        <p role="alert">Nicht erlaubte Axiome: {report.rejected.join(", ")}</p>
      )}
      {report.extraTrust.length > 0 && (
        <p>Zusätzliches Vertrauen: {report.extraTrust.join(", ")}</p>
      )}
    </section>
  );
}

/** Read-only Lean code with line anchors; lines with a diagnostic are marked. */
function LeanCode({ source, marked }: { source: string; marked: Set<number> }) {
  return (
    <pre className="lean-code" aria-label="Lean-Code">
      {source.split("\n").map((line, i) => (
        <span
          key={i}
          id={`lean-line-${i + 1}`}
          className="lean-line"
          data-marked={marked.has(i + 1) || undefined}
        >
          <span className="lean-lineno">{i + 1}</span>
          {highlightLean(line).map((t, j) => (
            <span key={j} className={`lean-${t.kind}`}>
              {t.text}
            </span>
          ))}
          {"\n"}
        </span>
      ))}
    </pre>
  );
}

/**
 * Verification of the node's step (UI §7.1 points 5 and 6; F-17.03, F-17.04). The check mark
 * appears only for a verified step with an archive manifest. Code, log and axiom report are
 * fetched only after the button is pressed.
 */
export function VerificationPanel({
  verification,
  fetchFn = fetch,
}: {
  verification: StepVerification;
  fetchFn?: typeof fetch;
}) {
  const [loaded, setLoaded] = useState<Loaded>({ kind: "idle" });
  const load = async (manifestRef: string) => {
    setLoaded({ kind: "loading" });
    try {
      const manifest = parseManifest(
        await getArtifactText(manifestRef, fetchFn),
      );
      const [source, log, axioms] = await Promise.all([
        getArtifactText(manifest.source, fetchFn),
        getArtifactText(manifest.log, fetchFn),
        manifest.axiomReport === null
          ? Promise.resolve(null)
          : getArtifactText(manifest.axiomReport, fetchFn),
      ]);
      setLoaded({
        kind: "loaded",
        source,
        log: parseLog(log),
        axioms: axioms === null ? null : parseAxiomReport(axioms),
      });
    } catch {
      setLoaded({ kind: "failed" });
    }
  };
  const messages =
    loaded.kind === "loaded" ? leanMessages(loaded.log.output) : [];
  return (
    <section aria-label="Verifikation">
      <h4>Verifikation</h4>
      {verification.status === "VERIFIED" && (
        <p data-status="VERIFIED">
          ✓ verifiziert, Prüfergebnis <code>{verification.resultId}</code>
        </p>
      )}
      {verification.status === "REJECTED" && (
        <p data-status="REJECTED">
          ✗ abgelehnt
          {verification.failureCode && (
            <>
              : <code>{verification.failureCode}</code>
            </>
          )}
          {verification.message && <> {verification.message}</>}
        </p>
      )}
      {verification.status === "OPEN" && (
        <p data-status="OPEN">
          Status offen: kein Prüfnachweis für diesen Schritt.
        </p>
      )}
      {verification.status === "VERIFIED" && loaded.kind === "idle" && (
        <button type="button" onClick={() => void load(verification.manifest)}>
          Lean-Code und Logs laden
        </button>
      )}
      {loaded.kind === "loading" && <p>Lade Prüfartefakte …</p>}
      {loaded.kind === "failed" && (
        <p role="alert">Prüfartefakte nicht ladbar</p>
      )}
      {loaded.kind === "loaded" && (
        <>
          {loaded.axioms && <AxiomReportView report={loaded.axioms} />}
          <h5>Lean-Code</h5>
          <LeanCode
            source={loaded.source}
            marked={new Set(messages.map((m) => m.line))}
          />
          <h5>Toollog</h5>
          <p>
            Exit-Code {loaded.log.exitCode ?? "nicht erfasst"}
            {loaded.log.timedOut && ", Zeitlimit überschritten"}
          </p>
          {messages.length > 0 && (
            <ul className="lean-messages" aria-label="Meldungen">
              {messages.map((m, i) => (
                <li key={i} data-severity={m.severity}>
                  <a
                    href={`#lean-line-${m.line}`}
                    onClick={(e) => {
                      // The fragment addresses the view (F-15.26), so it stays as it is.
                      e.preventDefault();
                      document
                        .getElementById(`lean-line-${m.line}`)
                        ?.scrollIntoView?.({ block: "nearest" });
                    }}
                  >
                    Zeile {m.line}:{m.column}
                  </a>{" "}
                  {m.severity}: {m.message}
                </li>
              ))}
            </ul>
          )}
          <pre className="tool-log">{loaded.log.output}</pre>
        </>
      )}
    </section>
  );
}

const LEMMA_KIND: Record<LemmaEntry["kind"], string> = {
  LIBRARY: "Bibliothek",
  LEMMA: "Lemma",
  SOURCE: "Quelle",
};

/**
 * "Erneut überprüfen" for a verified lemma (UI §10.1; F-20.15). Sends `lemma.recheck` with the
 * current `state_version`. The new result appears only through the `lemma.verified` event that
 * follows the acknowledgement (UI §10.2); the earlier result stays in the list.
 */
export function LemmaRecheck({
  runId,
  lemmaId,
  fetchFn = fetch,
}: {
  runId: string;
  lemmaId: string;
  fetchFn?: typeof fetch;
}) {
  const [state, setState] = useState<
    { kind: "idle" | "sending" | "sent" } | { kind: "failed"; message: string }
  >({ kind: "idle" });
  const recheck = async () => {
    setState({ kind: "sending" });
    try {
      const { state_version } = await getRun(runId, fetchFn);
      await sendCommand(
        runId,
        "lemma.recheck",
        state_version,
        { lemma_id: lemmaId },
        fetchFn,
      );
      setState({ kind: "sent" });
    } catch (err) {
      setState({ kind: "failed", message: errorText(err) });
    }
  };
  return (
    <>
      {" "}
      <button
        type="button"
        disabled={state.kind === "sending"}
        onClick={() => void recheck()}
      >
        Erneut überprüfen
      </button>
      {state.kind === "sending" && <span> Warte auf Bestätigung …</span>}
      {state.kind === "sent" && (
        <span role="status"> Erneute Prüfung angefordert.</span>
      )}
      {state.kind === "failed" && <span role="alert"> {state.message}</span>}
    </>
  );
}

/** Lemmas of the node with source, version and status (UI §7.1 points 5 and 10; F-17.05). */
export function LemmaProvenanceView({
  entries,
  onSeek,
  runId,
  fetchFn = fetch,
}: {
  entries: readonly LemmaEntry[];
  onSeek?: ((sequence: number) => void) | undefined;
  runId?: string | undefined;
  fetchFn?: typeof fetch;
}) {
  return (
    <section aria-label="Lemmata und Provenienz">
      <h4>Lemmata und Provenienz</h4>
      {entries.length === 0 ? (
        <p className="placeholder">Keine Lemmata oder Quellen erfasst.</p>
      ) : (
        <ul className="lemma-list">
          {entries.map((entry, i) => (
            <li key={i} data-status={entry.status}>
              {LEMMA_KIND[entry.kind]} <code>{entry.name}</code>,{" "}
              {entry.source === null ? (
                <strong>ohne Quelle</strong>
              ) : (
                <>
                  Quelle <code>{entry.source}</code>
                </>
              )}
              ,{" "}
              {entry.status === "VERIFIED"
                ? "✓ verifiziert"
                : "nicht verifiziert"}
              {onSeek && (
                <>
                  {" "}
                  <button type="button" onClick={() => onSeek(entry.sequence)}>
                    In Timeline zeigen (#{entry.sequence})
                  </button>
                </>
              )}
              {runId && entry.lemmaId && entry.status === "VERIFIED" && (
                <LemmaRecheck
                  runId={runId}
                  lemmaId={entry.lemmaId}
                  fetchFn={fetchFn}
                />
              )}
              {entry.results.length > 0 && (
                <ol className="lemma-results" aria-label="Prüfergebnisse">
                  {entry.results.map((r) => (
                    <li key={r.resultId}>
                      ✓ Prüfergebnis <code>{r.resultId}</code> (#{r.sequence})
                    </li>
                  ))}
                </ol>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

const ALTERNATIVE_GROUP: readonly [StepCheck, string][] = [
  ["VERIFIED", "Verifiziert"],
  ["REJECTED", "Abgelehnt"],
  ["UNCHECKED", "Nicht geprüft"],
];

/**
 * Other known continuations of the node's goal, separated by verification status (UI §7.1
 * point 9; F-17.07). Only the verifier's events put an alternative under "Verifiziert".
 */
export function AlternativesView({
  groups,
  onSeek,
}: {
  groups: Record<StepCheck, Alternative[]>;
  onSeek?: ((sequence: number) => void) | undefined;
}) {
  const total = ALTERNATIVE_GROUP.reduce((n, [c]) => n + groups[c].length, 0);
  return (
    <section aria-label="Alternativen">
      <h4>Alternativen</h4>
      {total === 0 ? (
        <p className="placeholder">Keine alternativen Fortsetzungen bekannt.</p>
      ) : (
        ALTERNATIVE_GROUP.filter(([c]) => groups[c].length > 0).map(
          ([check, label]) => (
            <div key={check} role="group" aria-label={label}>
              <h5>
                {label} ({groups[check].length})
              </h5>
              <ul className="alternative-list">
                {groups[check].map((a) => (
                  <li key={a.expansionId} data-status={a.check}>
                    {a.method ?? "Methode nicht erfasst"}:{" "}
                    <code>{a.tactic}</code>
                    {onSeek && (
                      <>
                        {" "}
                        <button
                          type="button"
                          onClick={() => onSeek(a.sequence)}
                        >
                          In Timeline zeigen (#{a.sequence})
                        </button>
                      </>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          ),
        )
      )}
    </section>
  );
}

const NOT_RECORDED = "nicht erfasst";

function value(v: number | string | null, unit = ""): string {
  return v === null ? NOT_RECORDED : `${v}${unit}`;
}

/** Agent, versions, resources and retries of the node's attempt (UI §7.1 points 7 and 8; F-17.06). */
export function AttemptView({ info }: { info: AttemptInfo | null }) {
  if (info === null)
    return (
      <section aria-label="Versionen und Ressourcen">
        <h4>Versionen und Ressourcen</h4>
        <p className="placeholder">
          Zu diesem Knoten ist kein Beweisversuch erfasst.
        </p>
      </section>
    );
  const f = info.finished;
  return (
    <section aria-label="Versionen und Ressourcen">
      <h4>Versionen und Ressourcen</h4>
      <dl>
        <dt>Versuch</dt>
        <dd>
          <code>{info.attemptId}</code>
        </dd>
        <dt>Agent</dt>
        <dd>
          {value(info.agentId)}
          {info.agentVersion && ` · v${info.agentVersion}`}
          {info.strategyId && ` · Strategie ${info.strategyId}`}
        </dd>
        <dt>Modell</dt>
        <dd>
          {value(info.model)}
          {info.modelVersion && ` · ${info.modelVersion}`}
          {info.promptVersion && ` · Prompt ${info.promptVersion}`}
        </dd>
        <dt>Toolversionen</dt>
        <dd>
          {info.tools.length === 0
            ? NOT_RECORDED
            : info.tools.map(([n, v]) => `${n} ${v ?? "unbekannt"}`).join(", ")}
        </dd>
        {f === null ? (
          <>
            <dt>Ressourcen</dt>
            <dd>Versuch läuft noch, kein Verbrauch erfasst.</dd>
          </>
        ) : (
          <>
            <dt>Dauer</dt>
            <dd>{value(f.durationMs, " ms")}</dd>
            <dt>Modellaufrufe</dt>
            <dd>{value(f.modelCalls)}</dd>
            <dt>Tokens ein/aus</dt>
            <dd>
              {value(f.inputTokens)} / {value(f.outputTokens)}
            </dd>
            <dt>Speicherhöchststand</dt>
            <dd>{value(f.peakMemoryBytes, " Byte")}</dd>
            <dt>Lokale Retries</dt>
            <dd>{value(f.retries)}</dd>
            <dt>Stoppgrund</dt>
            <dd>{value(f.stopReason)}</dd>
          </>
        )}
      </dl>
    </section>
  );
}

/**
 * Parameters of the method, from the same attempt as the node's tactic (UI §7.1 point 3; F-17.11).
 * Without recorded parameters it says so and shows no values; an empty record means none used.
 */
export function Parameters({ info }: { info: AttemptInfo | null }) {
  const params = info?.strategyParameters ?? null;
  if (params === null) return <>{NOT_RECORDED}</>;
  const entries = Object.entries(params).sort(([a], [b]) => a.localeCompare(b));
  if (entries.length === 0) return <>keine</>;
  return (
    <ul className="inspector-parameters" aria-label="Parameter">
      {entries.map(([name, v]) => (
        <li key={name}>
          <code>
            {name} = {JSON.stringify(v)}
          </code>
        </li>
      ))}
    </ul>
  );
}

/** Statement, Lean goal and method of one node (UI §7.1 points 1 to 3; F-17.01). */
export function NodeInspectorView({
  events,
  nodeId,
  fetchFn = fetch,
  onSeek,
  runId,
}: {
  events: readonly EventEnvelope[];
  nodeId: string;
  fetchFn?: typeof fetch;
  onSeek?: ((sequence: number) => void) | undefined;
  /** Enables "Erneut überprüfen" on verified lemmas; absent in read-only views. */
  runId?: string | undefined;
}) {
  const details = nodeDetails(events, nodeId);
  const diff = stateDiff(events, nodeId);
  const attempt = attemptInfo(events, nodeId);
  if (details === null)
    return (
      <p className="placeholder">
        Zu diesem Knoten gibt es in diesem Stand kein Ereignis.
      </p>
    );
  return (
    <div className="node-inspector" data-version={details.sequence}>
      <section aria-label="Zielaussage">
        <h4>Zielaussage</h4>
        {details.latex === null ? (
          <p className="placeholder">
            Keine LaTeX-Fassung für diesen Knoten, siehe Lean-Aussage.
          </p>
        ) : (
          <Latex source={details.latex} testId="inspector-latex" />
        )}
      </section>
      <section aria-label="Lean-Aussage">
        <h4>Lean-Aussage</h4>
        {details.hypotheses.length > 0 && (
          <ul className="inspector-hypotheses" aria-label="Hypothesen">
            {details.hypotheses.map((h, i) => (
              <li key={i}>
                <code>{h}</code>
              </li>
            ))}
          </ul>
        )}
        <pre className="inspector-lean">
          <code>⊢ {details.target}</code>
        </pre>
        <p className="inspector-source">
          Knoten <code>{details.nodeId}</code>, Ereignis #{details.sequence}
        </p>
      </section>
      <section aria-label="Methode">
        <h4>Methode</h4>
        <dl>
          <dt>Methode</dt>
          <dd>{details.method ?? "keine (Wurzelziel)"}</dd>
          <dt>Taktik</dt>
          <dd>
            {details.tactic === null ? "keine" : <code>{details.tactic}</code>}
          </dd>
          <dt>Parameter</dt>
          <dd>
            <Parameters info={attempt} />
          </dd>
        </dl>
      </section>
      {diff === null ? (
        <p className="placeholder">
          Wurzelziel: kein Schritt, kein Proof State Diff.
        </p>
      ) : (
        <StateDiffView diff={diff} />
      )}
      <VerificationPanel
        key={nodeId}
        verification={stepVerification(events, nodeId)}
        fetchFn={fetchFn}
      />
      <AttemptView info={attempt} />
      <LemmaProvenanceView
        entries={nodeLemmas(events, nodeId)}
        onSeek={onSeek}
        runId={runId}
        fetchFn={fetchFn}
      />
      <AlternativesView groups={alternatives(events, nodeId)} onSeek={onSeek} />
    </div>
  );
}

/** The inspector of a run's node, following the live events and the replay position. */
export function NodeInspector({
  runId,
  nodeId,
  at,
  fetchFn = fetch,
  onSeek,
}: {
  runId: string;
  nodeId: string;
  at: number | null;
  fetchFn?: typeof fetch;
  onSeek?: ((sequence: number) => void) | undefined;
}) {
  const state = useRunEvents(runId, fetchFn);
  if (state.kind === "loading") return <p>Lade Knoten …</p>;
  if (state.kind === "failed") return <p role="alert">Knoten nicht ladbar</p>;
  return (
    <NodeInspectorView
      events={eventsUntil(state.events, at)}
      nodeId={nodeId}
      fetchFn={fetchFn}
      onSeek={onSeek}
      runId={at === null ? runId : undefined}
    />
  );
}
