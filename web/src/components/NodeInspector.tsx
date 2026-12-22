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
  type StepVerification,
} from "../verification";
import { useRunEvents } from "../useRunEvents";
import { useLoad } from "../useLoad";
import { Button } from "./ui/Button";
import { EmptyState } from "./ui/EmptyState";
import { ErrorState } from "./ui/ErrorState";
import { Panel } from "./ui/Panel";

const GOAL_CHANGE: Record<DiffGoal["change"], { sign: string; label: string }> =
  {
    CLOSED: { sign: "−", label: "geschlossen" },
    ADDED: { sign: "+", label: "hinzugefügt" },
    UNCHANGED: { sign: "=", label: "unverändert" },
  };

const STEP_CHECK: Record<StepCheck, string> = {
  VERIFIED: "verifiziert",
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
    <Panel label="Proof State Diff" level={4}>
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
        <EmptyState>Der Schritt öffnet keine neuen Ziele.</EmptyState>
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
    </Panel>
  );
}

/** The archived check of a step: Lean code, tool log and axiom report. */
async function loadProof(manifestRef: string, fetchFn: typeof fetch) {
  const manifest = parseManifest(await getArtifactText(manifestRef, fetchFn));
  const [source, log, axioms] = await Promise.all([
    getArtifactText(manifest.source, fetchFn),
    getArtifactText(manifest.log, fetchFn),
    manifest.axiomReport === null
      ? Promise.resolve(null)
      : getArtifactText(manifest.axiomReport, fetchFn),
  ]);
  return {
    source,
    log: parseLog(log),
    axioms: axioms === null ? null : parseAxiomReport(axioms),
  };
}

/** Axiom report; `sorry` and disallowed axioms are marked with text, not colour alone. */
export function AxiomReportView({ report }: { report: AxiomReport }) {
  return (
    <Panel
      label="Axiomreport"
      title={
        <>
          Axiomreport
          {report.theorem && (
            <>
              {" "}
              für <code>{report.theorem}</code>
            </>
          )}
        </>
      }
      level={5}
    >
      {report.axioms.length === 0 ? (
        <EmptyState>Keine Axiome.</EmptyState>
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
      {report.sorry.length > 0 && (
        <ErrorState>Der Beweis enthält sorry.</ErrorState>
      )}
      {report.rejected.length > 0 && (
        <ErrorState>
          Nicht erlaubte Axiome: {report.rejected.join(", ")}
        </ErrorState>
      )}
      {report.extraTrust.length > 0 && (
        <p>Zusätzliches Vertrauen: {report.extraTrust.join(", ")}</p>
      )}
    </Panel>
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
  // Set by the button: nothing is fetched before.
  const [requested, setRequested] = useState<string | null>(null);
  const {
    data: proof,
    error,
    loading,
    reload,
  } = useLoad((f) => loadProof(requested ?? "", f), fetchFn, requested);
  const messages = proof ? leanMessages(proof.log.output) : [];
  return (
    <Panel label="Verifikation" level={4}>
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
      {verification.status === "VERIFIED" && requested === null && (
        <Button onClick={() => setRequested(verification.manifest)}>
          Lean-Code und Logs laden
        </Button>
      )}
      {loading && <p>Lade Prüfartefakte …</p>}
      {error !== undefined && (
        <ErrorState onRetry={reload}>Prüfartefakte nicht ladbar</ErrorState>
      )}
      {proof && (
        <>
          {proof.axioms && <AxiomReportView report={proof.axioms} />}
          <h5>Lean-Code</h5>
          <LeanCode
            source={proof.source}
            marked={new Set(messages.map((m) => m.line))}
          />
          <h5>Toollog</h5>
          <p>
            Exit-Code {proof.log.exitCode ?? "nicht erfasst"}
            {proof.log.timedOut && ", Zeitlimit überschritten"}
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
          <pre className="tool-log">{proof.log.output}</pre>
        </>
      )}
    </Panel>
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
      <Button
        disabled={state.kind === "sending"}
        onClick={() => void recheck()}
      >
        Erneut überprüfen
      </Button>
      {state.kind === "sending" && <span> Warte auf Bestätigung …</span>}
      {state.kind === "sent" && (
        <span role="status"> Erneute Prüfung angefordert.</span>
      )}
      {state.kind === "failed" && (
        <ErrorState inline> {state.message}</ErrorState>
      )}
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
    <Panel label="Lemmata und Provenienz" level={4}>
      {entries.length === 0 ? (
        <EmptyState>Keine Lemmata oder Quellen erfasst.</EmptyState>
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
                  <Button onClick={() => onSeek(entry.sequence)}>
                    In Timeline zeigen (#{entry.sequence})
                  </Button>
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
    </Panel>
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
    <Panel label="Alternativen" level={4}>
      {total === 0 ? (
        <EmptyState>Keine alternativen Fortsetzungen bekannt.</EmptyState>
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
                        <Button onClick={() => onSeek(a.sequence)}>
                          In Timeline zeigen (#{a.sequence})
                        </Button>
                      </>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          ),
        )
      )}
    </Panel>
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
      <Panel label="Versionen und Ressourcen" level={4}>
        <EmptyState>
          Zu diesem Knoten ist kein Beweisversuch erfasst.
        </EmptyState>
      </Panel>
    );
  const f = info.finished;
  return (
    <Panel label="Versionen und Ressourcen" level={4}>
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
    </Panel>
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
      <EmptyState>
        Zu diesem Knoten gibt es in diesem Stand kein Ereignis.
      </EmptyState>
    );
  return (
    <div className="node-inspector" data-version={details.sequence}>
      <Panel label="Zielaussage" level={4}>
        {details.latex === null ? (
          <EmptyState>
            Keine LaTeX-Fassung für diesen Knoten, siehe Lean-Aussage.
          </EmptyState>
        ) : (
          <Latex source={details.latex} testId="inspector-latex" />
        )}
      </Panel>
      <Panel label="Lean-Aussage" level={4}>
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
      </Panel>
      <Panel label="Methode" level={4}>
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
      </Panel>
      {diff === null ? (
        <EmptyState>
          Wurzelziel: kein Schritt, kein Proof State Diff.
        </EmptyState>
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
  if (state.kind === "failed")
    return <ErrorState>Knoten nicht ladbar</ErrorState>;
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
