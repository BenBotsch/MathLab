import { useId, useState, type FormEvent } from "react";
import {
  reviewProblem,
  startRun,
  type FidelityItem,
  type FidelityReviewRequest,
} from "../api";
import { errorText } from "../errorText";
import type { Problem } from "../problems";
import { Button } from "./ui/Button";
import { ErrorState } from "./ui/ErrorState";
import { Field } from "./ui/Field";
import { Panel } from "./ui/Panel";

/** The checklist of F-03.05; the record type makes a new item a type error until it has a text. */
const CHECKLIST: Record<FidelityItem, string> = {
  VARIABLES_AND_TYPES: "Alle Variablen kommen mit dem gemeinten Typ vor.",
  QUANTIFIERS: "Quantoren und ihre Reihenfolge stimmen.",
  HYPOTHESES: "Keine Voraussetzung fehlt oder ist hinzugekommen.",
  GOAL: "Das Ziel behauptet dasselbe, nichts Schwächeres oder anderes.",
  DOMAIN: "Definitions- und Wertebereich stimmen.",
  EXCEPTIONS: "Ausnahmen und Randfälle sind abgedeckt.",
  NOT_TRIVIAL:
    "Die Aussage ist nicht aus einem sachfremden Grund beweisbar, etwa durch eine unerfüllbare Voraussetzung.",
};
/** Upper limits of the server (``access.py``). */
const MAX_MODEL_CALLS = 100;
const MAX_RUNTIME_SECONDS = 3600;
const ITEMS = Object.keys(CHECKLIST) as FidelityItem[];

type Sending =
  | { kind: "idle" | "sending" }
  | { kind: "failed"; message: string };

/** The entries of a field with one entry per line. */
const lines = (text: string) =>
  text
    .split("\n")
    .map((line) => line.trim())
    .filter((line) => line !== "");

/**
 * What to send for a field: `null` if it still says what is recorded, because the server then keeps
 * the record. An emptied field gives `[]`, which removes it.
 */
function changedLines(edited: string | null, recorded: readonly string[]) {
  if (edited === null) return null;
  const entries = lines(edited);
  return entries.join("\n") === recorded.join("\n") ? null : entries;
}

/** A person compares the Lean statement with the informal text; only all items approve it. */
function FidelityForm({
  problem,
  leanCode,
  fetchFn,
  onReviewed,
}: {
  problem: Problem;
  leanCode: string | null;
  fetchFn: typeof fetch;
  onReviewed: () => void;
}) {
  const [checked, setChecked] = useState<ReadonlySet<FidelityItem>>(new Set());
  const domainHint = useId();
  const [notes, setNotes] = useState("");
  // `null` until edited, so that the fields show the recorded entries.
  const [scope, setScope] = useState<string | null>(null);
  const [exceptions, setExceptions] = useState<string | null>(null);
  const [state, setState] = useState<Sending>({ kind: "idle" });
  const complete = checked.size === ITEMS.length;
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (!complete && notes.trim() === "") {
      setState({
        kind: "failed",
        message: "Eine Ablehnung braucht eine Begründung unter Anmerkungen.",
      });
      return;
    }
    setState({ kind: "sending" });
    try {
      await reviewProblem(
        problem.problemId,
        {
          checklist: Object.fromEntries(
            ITEMS.map((item) => [item, checked.has(item)]),
          ) as FidelityReviewRequest["checklist"],
          notes: notes.trim() === "" ? null : notes.trim(),
          // The server refuses a rejection that states a domain.
          ...(complete && {
            scope: changedLines(scope, problem.scope),
            exceptions: changedLines(exceptions, problem.exceptions),
          }),
        },
        fetchFn,
      );
      setState({ kind: "idle" });
      setChecked(new Set());
      setNotes("");
      setScope(null);
      setExceptions(null);
      onReviewed();
    } catch (err) {
      setState({ kind: "failed", message: errorText(err) });
    }
  };
  const toggle = (item: FidelityItem) =>
    setChecked((current) => {
      const next = new Set(current);
      if (!next.delete(item)) next.add(item);
      return next;
    });
  return (
    <form aria-label="Zielaussage prüfen" onSubmit={(e) => void submit(e)}>
      <p>
        Vergleiche die Lean-Aussage mit diesem Text:{" "}
        {problem.informalStatement ?? "kein informeller Text erfasst"}
      </p>
      {leanCode === null ? (
        <p>Ohne geladene Lean-Aussage ist keine Prüfung möglich.</p>
      ) : (
        <pre className="problem-text">{leanCode}</pre>
      )}
      <p className="placeholder">
        Als Ziel gilt nur eine Theorem-Signatur ohne „:=“ und „sorry“.
      </p>
      <fieldset>
        <legend>Checkliste</legend>
        {ITEMS.map((item) => (
          <Field key={item} label={<>{CHECKLIST[item]}</>} controlFirst>
            <input
              type="checkbox"
              checked={checked.has(item)}
              onChange={() => toggle(item)}
            />
          </Field>
        ))}
      </fieldset>
      <p className="placeholder" id={domainHint}>
        Einschränkungen und Ausnahmen gelten zusätzlich zur Lean-Aussage, ein
        Eintrag pro Zeile. Sie gehören zur Bestätigung und lassen sich erst
        eingeben, wenn alle Punkte der Checkliste erfüllt sind.
      </p>
      <Field label="Einschränkungen (optional)">
        <textarea
          aria-describedby={domainHint}
          disabled={!complete}
          value={scope ?? problem.scope.join("\n")}
          onChange={(e) => setScope(e.target.value)}
        />
      </Field>
      <Field label="Ausnahmen (optional)">
        <textarea
          aria-describedby={domainHint}
          disabled={!complete}
          value={exceptions ?? problem.exceptions.join("\n")}
          onChange={(e) => setExceptions(e.target.value)}
        />
      </Field>
      <Field label="Anmerkungen">
        <textarea
          required={!complete}
          value={notes}
          onChange={(e) => setNotes(e.target.value)}
        />
      </Field>
      {/* Nobody can confirm a statement they were not shown. */}
      <Button
        type="submit"
        disabled={state.kind === "sending" || leanCode === null}
      >
        {complete ? "Zielaussage bestätigen" : "Zielaussage ablehnen"}
      </Button>
      {state.kind === "failed" && <ErrorState>{state.message}</ErrorState>}
    </form>
  );
}

function StartForm({
  problemId,
  fetchFn,
  onRunStarted,
}: {
  problemId: string;
  fetchFn: typeof fetch;
  onRunStarted: (runId: string) => void;
}) {
  const [proposalsOnly, setProposalsOnly] = useState(false);
  const [modelCalls, setModelCalls] = useState("4");
  const [seconds, setSeconds] = useState("300");
  const [tokens, setTokens] = useState("");
  const [state, setState] = useState<Sending>({ kind: "idle" });
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setState({ kind: "sending" });
    try {
      const started = await startRun(
        {
          problem_id: problemId,
          proposals_only: proposalsOnly,
          // The server ignores it without a model, so a hidden, emptied field must not fail.
          model_calls: proposalsOnly ? 1 : Number(modelCalls),
          runtime_seconds: Number(seconds),
          max_tokens: tokens === "" ? null : Number(tokens),
          studies: [],
        },
        fetchFn,
      );
      setState({ kind: "idle" });
      onRunStarted(started.run_id);
    } catch (err) {
      setState({ kind: "failed", message: errorText(err) });
    }
  };
  return (
    <form aria-label="Run starten" onSubmit={(e) => void submit(e)}>
      <Field label="Modus">
        <select
          value={proposalsOnly ? "proposals" : "search"}
          onChange={(e) => setProposalsOnly(e.target.value === "proposals")}
        >
          <option value="search">Suche mit Modell</option>
          <option value="proposals">Nur Vorschläge prüfen</option>
        </select>
      </Field>
      {!proposalsOnly && (
        <Field label="Modellaufrufe">
          <input
            type="number"
            required
            min={1}
            max={MAX_MODEL_CALLS}
            step={1}
            value={modelCalls}
            onChange={(e) => setModelCalls(e.target.value)}
          />
        </Field>
      )}
      <Field label="Laufzeit in Sekunden">
        <input
          type="number"
          required
          min={1}
          max={MAX_RUNTIME_SECONDS}
          step={1}
          value={seconds}
          onChange={(e) => setSeconds(e.target.value)}
        />
      </Field>
      <Field label="Token-Grenze (optional)">
        <input
          type="number"
          min={0}
          step={1}
          value={tokens}
          onChange={(e) => setTokens(e.target.value)}
        />
      </Field>
      <Button type="submit" disabled={state.kind === "sending"}>
        Run starten
      </Button>
      {state.kind === "failed" && <ErrorState>{state.message}</ErrorState>}
    </form>
  );
}

/**
 * Start a run on an imported problem (F-15.24). Only a Lean problem can be a target, and only
 * after a person confirmed its statement; the server enforces both.
 */
export function ProblemRunStart({
  problem,
  leanCode,
  fetchFn,
  onReviewed,
  onRunStarted,
}: {
  problem: Problem;
  leanCode: string | null;
  fetchFn: typeof fetch;
  onReviewed: () => void;
  onRunStarted: (runId: string) => void;
}) {
  const review = (
    <FidelityForm
      problem={problem}
      leanCode={leanCode}
      fetchFn={fetchFn}
      onReviewed={onReviewed}
    />
  );
  return (
    <Panel className="problem-run" label="Neuer Run" level={4}>
      {problem.inputFormat !== "LEAN" || problem.original === null ? (
        <p className="placeholder">
          Ein Run braucht ein als Lean-Aussage importiertes Problem.
        </p>
      ) : problem.approved === true ? (
        <>
          <p>Zielaussage bestätigt.</p>
          <StartForm
            problemId={problem.problemId}
            fetchFn={fetchFn}
            onRunStarted={onRunStarted}
          />
          {/* A toolchain change voids an approval; the server then asks for a new review. */}
          <details>
            <summary>Erneut prüfen</summary>
            {review}
          </details>
        </>
      ) : (
        <>
          <p>
            {problem.approved === false
              ? "Zielaussage abgelehnt."
              : "Zielaussage noch nicht geprüft."}
          </p>
          {review}
        </>
      )}
    </Panel>
  );
}
