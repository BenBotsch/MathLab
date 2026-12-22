import { useMemo } from "react";
import { useAllRuns } from "../allRuns";
import { LoadError } from "./LoadError";
import {
  calculationsOf,
  type Calculation,
  type Formula,
  type Trust,
} from "../symbolic";
import { Latex } from "./Latex";
import { RunLink } from "./RunLink";

const MISSING = "nicht erfasst";

const TRUST: Record<Trust, { label: string; role: string; sign: string }> = {
  SYMBOLICALLY_DERIVED: {
    label: "Symbolisch abgeleitet",
    role: "discovery",
    sign: "∼",
  },
  FORMALLY_VERIFIED: { label: "Formal geprüft", role: "success", sign: "✓" },
};

/** Trust level with sign and label, so it does not rely on colour (UI §14.2). */
export function TrustBadge({ trust }: { trust: Trust }) {
  const { label, role, sign } = TRUST[trust];
  return (
    <span className="status-badge" data-role={role} data-trust={trust}>
      <span aria-hidden="true">{sign}</span>
      <span>{label}</span>
    </span>
  );
}

function FormulaView({ formula }: { formula: Formula }) {
  return formula.latex !== null ? (
    <Latex source={formula.latex} />
  ) : (
    <pre className="symbolic-text">{formula.text || MISSING}</pre>
  );
}

function reconstructionText({ reconstruction, steps }: Calculation): string {
  if (reconstruction === null)
    return "Kein Ergebnis einer formalen Prüfung vorhanden.";
  if (reconstruction.proof === null)
    return `Formal nicht bestätigt, Beweisversuche in Lean: ${reconstruction.attempts}. Das Ergebnis ist damit nicht widerlegt.`;
  return steps.length === 1
    ? "Lean hat die Gleichung aus Ausgangsausdruck und Ergebnis geprüft."
    : "Lean hat die Gleichung aus Ausgangsausdruck und Ergebnis geprüft, nicht die einzelnen Schritte.";
}

function CalculationView({ calculation: c }: { calculation: Calculation }) {
  const source =
    c.source === null
      ? MISSING
      : [c.source, c.sourceVersion].filter(Boolean).join(" ");
  return (
    <article
      className="symbolic-calculation"
      aria-label={`Rechnung ${c.expression.text}`}
    >
      <p className="inspector-source">
        Run <RunLink runId={c.runId} /> · Agent {c.agentId ?? MISSING} ·{" "}
        <time dateTime={c.timestamp}>{c.timestamp}</time>
      </p>
      <section aria-label="Ausgangsausdruck">
        <h4>Ausgangsausdruck</h4>
        <FormulaView formula={c.expression} />
      </section>
      <section aria-label="Variablen und Voraussetzungen">
        <h4>Variablen und Voraussetzungen</h4>
        {c.assumptions.length === 0 ? (
          <p>{MISSING}</p>
        ) : (
          <table>
            <thead>
              <tr>
                <th scope="col">Variable</th>
                <th scope="col">Definitionsbereich</th>
                <th scope="col">Voraussetzung</th>
              </tr>
            </thead>
            <tbody>
              {c.assumptions.map((a, i) => (
                <tr key={i}>
                  <td>
                    <code>{a.symbol}</code>
                  </td>
                  <td>{a.domain}</td>
                  <td>{a.condition ?? "keine"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </section>
      <section aria-label="Umformungen">
        <h4>Umformungen</h4>
        <ol className="symbolic-steps">
          {c.steps.map((step, i) => (
            <li key={i} data-trust={step.trust}>
              <p>
                {i + 1}. <code>{step.operation}</code> · Quelle: {source}{" "}
                <TrustBadge trust={step.trust} />
              </p>
              <FormulaView formula={step.output} />
            </li>
          ))}
        </ol>
      </section>
      <section
        className="symbolic-result"
        aria-label="Ergebnis"
        data-trust={c.trust}
      >
        <h4>
          Ergebnis <TrustBadge trust={c.trust} />
        </h4>
        <FormulaView formula={c.result} />
        <p>{reconstructionText(c)}</p>
        {c.reconstruction?.proof && (
          <p className="inspector-source">
            Quelle: Lean, <code>{c.reconstruction.proof.tactic}</code> ·
            Prüfergebnis <code>{c.reconstruction.proof.resultId}</code>
          </p>
        )}
      </section>
    </article>
  );
}

/**
 * Symbolic workspace (UI §11.1; F-21.03): the symbolic calculations of every run as pipelines,
 * with source and trust level of each step. Newest first. Loaded once, like the other pages
 * across runs; following a running analysis is F-21.13.
 */
export function SymbolicWorkspace({
  fetchFn = fetch,
}: {
  fetchFn?: typeof fetch;
}) {
  const state = useAllRuns(fetchFn);
  const calculations = useMemo(
    () =>
      state.kind === "loaded"
        ? state.runs
            .flatMap((r) => calculationsOf(r.events))
            .sort((a, b) => Date.parse(b.timestamp) - Date.parse(a.timestamp))
        : [],
    [state],
  );
  if (state.kind === "loading") return <p role="status">Rechnungen laden …</p>;
  if (state.kind === "failed")
    return (
      <LoadError onRetry={state.retry}>
        Runs konnten nicht geladen werden.
      </LoadError>
    );
  return (
    <section aria-label="Symbolic Workspace">
      <h2>Symbolic Workspace</h2>
      <p className="placeholder">
        Symbolische Ergebnisse sind Evidenz und kein Beweis. Als formal geprüft
        gilt nur, was Lean bestätigt hat.
      </p>
      {state.failedRuns.length > 0 && (
        <p role="alert">
          Events nicht geladen für: {state.failedRuns.join(", ")}
        </p>
      )}
      {calculations.length === 0 ? (
        <p>Keine symbolischen Rechnungen vorhanden.</p>
      ) : (
        calculations.map((c) => (
          <CalculationView key={c.eventId} calculation={c} />
        ))
      )}
    </section>
  );
}
