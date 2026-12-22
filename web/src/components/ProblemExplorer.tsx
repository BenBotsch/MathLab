import { useEffect, useMemo, useState, type FormEvent } from "react";
import { useAllRuns } from "../allRuns";
import {
  getArtifactText,
  importProblem,
  type EventEnvelope,
  type ImportProblemRequest,
} from "../api";
import { foldProblems, PROBLEM_STREAM_ID, type Problem } from "../problems";
import { loadProjection } from "../state";
import { errorText } from "../errorText";
import { ProblemRunStart } from "./ProblemRunStart";
import { RunLink } from "./RunLink";

const MISSING = "nicht erfasst";

/** Text of the archived original: ``null`` while loading or without an original. */
function useOriginalText(original: string | null, fetchFn: typeof fetch) {
  const [text, setText] = useState<string | null | "failed">(null);
  useEffect(() => {
    let active = true;
    setText(null);
    if (original === null) return;
    getArtifactText(original, fetchFn).then(
      (t) => active && setText(t),
      () => active && setText("failed"),
    );
    return () => {
      active = false;
    };
  }, [original, fetchFn]);
  return text;
}

/** The unchanged original input, read-only: shown as text, never in an editable field. */
function Original({
  problem,
  text,
}: {
  problem: Problem;
  text: string | null | "failed";
}) {
  return (
    <section aria-label="Originalaussage" className="problem-original">
      <h4>
        Originalaussage {problem.inputFormat && `(${problem.inputFormat})`}
      </h4>
      {problem.original === null ? (
        <p className="placeholder">Kein Original archiviert.</p>
      ) : text === "failed" ? (
        <p role="alert">Original nicht ladbar</p>
      ) : text === null ? (
        <p>Lade Original …</p>
      ) : (
        <pre className="problem-text">{text}</pre>
      )}
      {problem.original && (
        <p className="inspector-source">
          Artefakt <code>{problem.original}</code>, unveränderlich
        </p>
      )}
    </section>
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
        <section aria-label="Formale Zielaussage">
          <h4>Formale Zielaussage</h4>
          {problem.targets.length === 0 ? (
            <p className="placeholder">
              {problem.approved === true
                ? "Bestätigt, noch von keinem Run verwendet."
                : "Noch keine bestätigte formale Zielaussage."}
              {problem.formalizedHashes.length > 0 &&
                ` Formalisiert mit Hash ${problem.formalizedHashes.join(", ")}.`}
            </p>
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
        </section>
      </div>
      <ProblemRunStart
        problem={problem}
        leanCode={original === "failed" ? null : original}
        fetchFn={fetchFn}
        onReviewed={onReviewed}
        onRunStarted={onRunStarted}
      />
      <section aria-label="Klassifikation">
        <h4>Klassifikation</h4>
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
      </section>
      <section aria-label="Varianten">
        <h4>Varianten</h4>
        {problem.variants.length === 0 ? (
          <p>Keine Varianten erfasst.</p>
        ) : (
          <ul>
            {problem.variants.map((v) => (
              <li key={v.variantId}>
                {v.kind}: {v.description ?? MISSING}
              </li>
            ))}
          </ul>
        )}
      </section>
      <section aria-label="Runs">
        <h4>Runs</h4>
        {problem.runs.length === 0 ? (
          <p>Keine Runs.</p>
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
      </section>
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
      <label>
        Format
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
      </label>
      <label>
        Titel
        <input
          required
          value={title}
          onChange={(e) => setTitle(e.target.value)}
        />
      </label>
      <label>
        Aussage
        <textarea
          required
          value={content}
          onChange={(e) => setContent(e.target.value)}
        />
      </label>
      {format === "LEAN" && (
        <label>
          Informeller Text
          <textarea
            required
            value={informal}
            onChange={(e) => setInformal(e.target.value)}
          />
        </label>
      )}
      <button type="submit" disabled={state.kind === "sending"}>
        Importieren
      </button>
      {state.kind === "failed" && <p role="alert">{state.message}</p>}
    </form>
  );
}

function useProblemStream(fetchFn: typeof fetch, reload: number) {
  const [events, setEvents] = useState<
    readonly EventEnvelope[] | null | "failed"
  >(null);
  useEffect(() => {
    let active = true;
    loadProjection(PROBLEM_STREAM_ID, fetchFn).then(
      (p) => active && setEvents(p.events),
      () => active && setEvents("failed"),
    );
    return () => {
      active = false;
    };
  }, [fetchFn, reload]);
  return events;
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
  const [reload, setReload] = useState(0);
  const [selected, setSelected] = useState<string | null>(null);
  const runs = useAllRuns(fetchFn);
  const stream = useProblemStream(fetchFn, reload);
  const problems = useMemo(
    () =>
      runs.kind === "loaded" && Array.isArray(stream)
        ? foldProblems(stream, runs.runs)
        : [],
    [runs, stream],
  );
  const imported = (id: string) => {
    setSelected(id);
    setReload((n) => n + 1);
  };
  if (runs.kind === "failed" || stream === "failed")
    return <p role="alert">Probleme konnten nicht geladen werden.</p>;
  if (runs.kind === "loading" || stream === null)
    return <p role="status">Probleme laden …</p>;
  const detail = problems.find((p) => p.problemId === selected) ?? null;
  return (
    <section className="problems-page" aria-label="Problems">
      <h2>Problems</h2>
      {runs.failedRuns.length > 0 && (
        <p role="alert">
          Events nicht geladen für: {runs.failedRuns.join(", ")}
        </p>
      )}
      {problems.length === 0 ? (
        <p>Keine Probleme vorhanden.</p>
      ) : (
        <table>
          <thead>
            <tr>
              <th>Problem</th>
              <th>Format</th>
              <th>Gebiet</th>
              <th>Varianten</th>
              <th>Runs</th>
            </tr>
          </thead>
          <tbody>
            {problems.map((p) => (
              <tr key={p.problemId}>
                <td>
                  <button
                    type="button"
                    onClick={() => setSelected(p.problemId)}
                  >
                    {p.title}
                  </button>
                </td>
                <td>{p.inputFormat ?? MISSING}</td>
                <td>{p.classification?.domain ?? MISSING}</td>
                <td>{p.variants.length}</td>
                <td>{p.runs.length}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {detail && (
        // Keyed, so answers typed for one problem never carry over to another.
        <ProblemDetail
          key={detail.problemId}
          problem={detail}
          fetchFn={fetchFn}
          onReviewed={() => setReload((n) => n + 1)}
          onRunStarted={onRunStarted}
        />
      )}
      <ProblemImport fetchFn={fetchFn} onImported={imported} />
    </section>
  );
}
