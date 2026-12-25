import type { AxiomReport } from "../../verification";
import { EmptyState } from "../ui/EmptyState";
import { ErrorState } from "../ui/ErrorState";
import { Panel } from "../ui/Panel";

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
