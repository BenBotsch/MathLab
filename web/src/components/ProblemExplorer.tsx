import { useMemo, useState, type FormEvent } from "react";
import { useAllRuns } from "../allRuns";
import {
  getArtifactText,
  importProblem,
  type ImportProblemRequest,
} from "../api";
import { foldProblems, PROBLEM_STREAM_ID, type Problem } from "../problems";
import { loadProjection } from "../state";
import { errorText } from "../errorText";
import { useLoad } from "../useLoad";
import { ProblemRunStart } from "./ProblemRunStart";
import { RunLink } from "./RunLink";
import { Button } from "./ui/Button";
import { DataTable } from "./ui/DataTable";
import { EmptyState } from "./ui/EmptyState";
import { ErrorState } from "./ui/ErrorState";
import { Field } from "./ui/Field";
import { Panel } from "./ui/Panel";

const MISSING = "nicht erfasst";

/** Text of the archived original: nothing is loaded without one. */
function useOriginalText(original: string | null, fetchFn: typeof fetch) {
  return useLoad((f) => getArtifactText(original ?? "", f), fetchFn, original);
}

/** The unchanged original input, read-only: shown as text, never in an editable field. */
function Original({
  problem,
  text,
}: {
  problem: Problem;
  text: ReturnType<typeof useOriginalText>;
}) {
  return (
    <Panel
      className="problem-original"
      label="Originalaussage"
      title={
        <>Originalaussage {problem.inputFormat && `(${problem.inputFormat})`}</>
      }
      level={4}
    >
      {problem.original === null ? (
        <EmptyState>Kein Original archiviert.</EmptyState>
      ) : text.error !== undefined ? (
        <ErrorState onRetry={text.reload}>Original nicht ladbar</ErrorState>
      ) : text.data === undefined ? (
        <p>Lade Original …</p>
      ) : (
        <pre className="problem-text">{text.data}</pre>
      )}
      {problem.original && (
        <p className="inspector-source">
          Artefakt <code>{problem.original}</code>, unveränderlich
        </p>
      )}
    </Panel>
  );
}

function ProblemDetail({
  problem,
  fetchFn,
  onReviewed,
  onRunStarted,
}: {
  problem: Problem;
  fetchFn: typeof fetch;
  onReviewed: () => void;
  onRunStarted: (runId: string) => void;
}) {
  const c = problem.classification;
  const original = useOriginalText(problem.original, fetchFn);
  return (
    <article aria-label={`Problem ${problem.title}`}>
      <h3>{problem.title}</h3>
      <p className="inspector-source">
        Problem <code>{problem.problemId}</code>
      </p>
      <div className="problem-statements">
        <Original problem={problem} text={original} />
        <Panel label="Formale Zielaussage" level={4}>
          {problem.targets.length === 0 ? (
            <EmptyState>
              {problem.approved === true
                ? "Bestätigt, noch von keinem Run verwendet."
                : "Noch keine bestätigte formale Zielaussage."}
              {problem.formalizedHashes.length > 0 &&
                ` Formalisiert mit Hash ${problem.formalizedHashes.join(", ")}.`}
            </EmptyState>
          ) : (
            problem.targets.map((t) => (
              <div key={t.statementHash}>
                <pre className="inspector-lean">
                  <code>{t.leanCode}</code>
                </pre>
                <p className="inspector-source">
                  Hash <code>{t.statementHash}</code>
                </p>
              </div>
            ))
          )}
        </Panel>
      </div>
      <ProblemRunStart
        problem={problem}
        leanCode={original.data ?? null}
        fetchFn={fetchFn}
        onReviewed={onReviewed}
        onRunStarted={onRunStarted}
      />
      <Panel label="Klassifikation" level={4}>
        {c === null ? (
          <p>{MISSING}</p>
        ) : (
          <dl>
            <dt>Gebiet</dt>
            <dd>{c.domain}</dd>
            <dt>Methoden</dt>
            <dd>{c.methods.join(", ")}</dd>
            <dt>Komplexität (Schätzung)</dt>
            <dd>{c.complexity} von 3</dd>
            <dt>Klassifikator</dt>
            <dd>{c.classifier}</dd>
          </dl>
        )}
      </Panel>
      <Panel label="Varianten" level={4}>
        {problem.variants.length === 0 ? (
          <EmptyState>Keine Varianten erfasst.</EmptyState>
        ) : (
          <ul>
            {problem.variants.map((v) => (
              <li key={v.variantId}>
                {v.kind}: {v.description ?? MISSING}
              </li>
            ))}
          </ul>
        )}
      </Panel>
      <Panel label="Runs" level={4}>
        {problem.runs.length === 0 ? (
          <EmptyState>Keine Runs.</EmptyState>
        ) : (
          <ul>
            {problem.runs.map((r) => (
              <li key={r.runId}>
                <RunLink runId={r.runId} /> · {r.mode ?? MISSING} · Ziel{" "}
                <code>{r.statementHash}</code>
              </li>
            ))}
          </ul>
        )}
      </Panel>
    </article>
  );
}

const FORMATS: ImportProblemRequest["format"][] = ["TEXT", "LATEX", "LEAN"];

/** Import of a new problem (F-03.01). The original is stored as entered; no target is confirmed. */
export function ProblemImport({
  fetchFn = fetch,
  onImported,
}: {
  fetchFn?: typeof fetch;
  onImported: (problemId: string) => void;
}) {
  const [format, setFormat] = useState<ImportProblemRequest["format"]>("TEXT");
  const [title, setTitle] = useState("");
  const [content, setContent] = useState("");
  const [informal, setInformal] = useState("");
  const [state, setState] = useState<
    { kind: "idle" | "sending" } | { kind: "failed"; message: string }
  >({ kind: "idle" });
  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setState({ kind: "sending" });
    try {
      const done = await importProblem(
        {
          format,
          title,
          content,
          informal_statement: informal === "" ? null : informal,
        },
        fetchFn,
      );
      setState({ kind: "idle" });
      setTitle("");
      setContent("");
      setInformal("");
      onImported(done.problem_id);
    } catch (err) {
      setState({ kind: "failed", message: errorText(err) });
    }
  };
  return (
    <form
      className="form-grid"
      aria-label="Problem importieren"
      onSubmit={(e) => void submit(e)}
    >
      <h3>Problem importieren</h3>
      <Field label="Format">
        <select
          value={format}
          onChange={(e) =>
            setFormat(e.target.value as ImportProblemRequest["format"])
          }
        >
          {FORMATS.map((f) => (
            <option key={f}>{f}</option>
          ))}
        </select>
      </Field>
      <Field label="Titel">
        <input
          required
          value={title}
          onChange={(e) => setTitle(e.target.value)}
        />
      </Field>
      <Field label="Aussage">
        <textarea
          required
          value={content}
          onChange={(e) => setContent(e.target.value)}
        />
      </Field>
      {format === "LEAN" && (
        <Field label="Informeller Text">
          <textarea
            required
            value={informal}
            onChange={(e) => setInformal(e.target.value)}
          />
        </Field>
      )}
      <Button type="submit" disabled={state.kind === "sending"}>
        Importieren
      </Button>
      {state.kind === "failed" && <ErrorState>{state.message}</ErrorState>}
    </form>
  );
}

function useProblemStream(fetchFn: typeof fetch) {
  return useLoad(
    async (f) => (await loadProjection(PROBLEM_STREAM_ID, f)).events,
    fetchFn,
    "",
  );
}

/**
 * Problem Explorer (ARCH §14.1; UI §2.2; F-21.09): every problem with original text, formal target
 * statement and hash side by side, classification, variants and runs. New problems are imported
 * here.
 */
export function ProblemExplorer({
  fetchFn = fetch,
  onRunStarted = () => undefined,
}: {
  fetchFn?: typeof fetch;
  onRunStarted?: (runId: string) => void;
}) {
  const [selected, setSelected] = useState<string | null>(null);
  const runs = useAllRuns(fetchFn);
  const stream = useProblemStream(fetchFn);
  const problems = useMemo(
    () =>
      runs.kind === "loaded" && stream.data !== undefined
        ? foldProblems(stream.data, runs.runs)
        : [],
    [runs, stream.data],
  );
  const imported = (id: string) => {
    setSelected(id);
    stream.reload();
  };
  if (runs.kind === "failed" || stream.error !== undefined)
    return (
      <ErrorState
        onRetry={() => {
          if (runs.kind === "failed") runs.retry();
          if (stream.error !== undefined) stream.reload();
        }}
      >
        Probleme konnten nicht geladen werden.
      </ErrorState>
    );
  if (runs.kind === "loading" || stream.data === undefined)
    return <p role="status">Probleme laden …</p>;
  const detail = problems.find((p) => p.problemId === selected) ?? null;
  return (
    <Panel className="problems-page" label="Problems" level={2}>
      {runs.failedRuns.length > 0 && (
        <ErrorState>
          Events nicht geladen für: {runs.failedRuns.join(", ")}
        </ErrorState>
      )}
      {problems.length === 0 ? (
        <EmptyState>Keine Probleme vorhanden.</EmptyState>
      ) : (
        <DataTable
          columns={["Problem", "Format", "Gebiet", "Varianten", "Runs"]}
        >
          <tbody>
            {problems.map((p) => (
              <tr key={p.problemId}>
                <td>
                  <Button onClick={() => setSelected(p.problemId)}>
                    {p.title}
                  </Button>
                </td>
                <td>{p.inputFormat ?? MISSING}</td>
                <td>{p.classification?.domain ?? MISSING}</td>
                <td>{p.variants.length}</td>
                <td>{p.runs.length}</td>
              </tr>
            ))}
          </tbody>
        </DataTable>
      )}
      {detail && (
        // Keyed, so answers typed for one problem never carry over to another.
        <ProblemDetail
          key={detail.problemId}
          problem={detail}
          fetchFn={fetchFn}
          onReviewed={stream.reload}
          onRunStarted={onRunStarted}
        />
      )}
      <ProblemImport fetchFn={fetchFn} onImported={imported} />
    </Panel>
  );
}
