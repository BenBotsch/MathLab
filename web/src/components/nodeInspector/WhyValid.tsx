import { useState, type ReactNode } from "react";
import {
  getReport,
  getReports,
  getStepJustification,
  type StepJustification,
} from "../../api";
import { useLoad } from "../../useLoad";
import { Button } from "../ui/Button";
import { ErrorState } from "../ui/ErrorState";
import { Panel } from "../ui/Panel";

const STATUS: Readonly<Record<StepJustification["status"], string>> = {
  VERIFIED: "verifiziert",
  ASSUMPTION: "Voraussetzung der Aussage, nicht bewiesen",
  INTRODUCED: "im Beweis eingeführt: angenommen oder dort hergeleitet",
  AXIOM: "Axiom, angenommen",
  NOT_VERIFIED: "nicht verifiziert",
};

/** The newest report version of the run with its proofs; `null` if there is none. */
async function loadReport(runId: string, fetchFn: typeof fetch) {
  const { reports } = await getReports(runId, fetchFn);
  const latest = reports.at(-1);
  if (latest === undefined) return null;
  const report = await getReport(runId, latest.version, fetchFn);
  return { version: latest.version, proofs: report.content.proofs ?? [] };
}

/** A `details` element whose content exists, and is loaded, only once it was opened. */
export function Disclosure({
  summary,
  children,
}: {
  summary: ReactNode;
  children: ReactNode;
}) {
  const [opened, setOpened] = useState(false);
  return (
    <details
      onToggle={(event) => {
        if (event.currentTarget.open) setOpened(true);
      }}
    >
      <summary>{summary}</summary>
      {opened && children}
    </details>
  );
}

function Status({ status }: { status: StepJustification["status"] }) {
  return <span data-status={status}>{STATUS[status]}</span>;
}

interface Source {
  readonly runId: string;
  readonly version: number;
  readonly resultId: string;
  readonly fetchFn: typeof fetch;
}

function Failed({ retry }: { retry: () => void }) {
  return (
    <>
      <ErrorState>Belege nicht ladbar</ErrorState>
      <Button onClick={retry}>Erneut laden</Button>
    </>
  );
}

function Steps({
  steps,
  source,
}: {
  steps: StepJustification["builds_on"];
  source: Source;
}) {
  return (
    <ul>
      {steps.map((step) => (
        <li key={step.index}>
          <Disclosure
            summary={
              <>
                Schritt {step.index + 1}: <code>{step.text}</code> (
                <Status status={step.status} />)
              </>
            }
          >
            <Justification index={step.index} source={source} />
          </Disclosure>
        </li>
      ))}
    </ul>
  );
}

export function Justification({
  index,
  source,
}: {
  index: number;
  source: Source;
}) {
  const { runId, version, resultId, fetchFn } = source;
  const { data, error, reload } = useLoad(
    (f) => getStepJustification(runId, version, resultId, index, f),
    fetchFn,
    `${runId}/${version}/${resultId}/${index}`,
  );
  if (error !== undefined) return <Failed retry={reload} />;
  if (data === undefined) return <p>Lade Belege …</p>;
  return (
    <div className="why-valid">
      <p>
        Ziel: <code>{data.goals.join(" · ")}</code>
        <br />
        Schritt: <Status status={data.status} />
      </p>
      {data.hypotheses.length > 0 && (
        <>
          <p>Voraussetzungen</p>
          <ul>
            {data.hypotheses.map((h) => (
              <li key={h.name}>
                <code>
                  {h.name} : {h.type}
                </code>{" "}
                (<Status status={h.status} />)
              </li>
            ))}
          </ul>
        </>
      )}
      {data.premises.length > 0 && (
        <>
          <p>Verwendete Sätze</p>
          <ul>
            {data.premises.map((p) => (
              <li key={p.name}>
                <code>
                  {p.name} : {p.type}
                </code>{" "}
                ({p.module ?? "im Beweis erklärt"}; <Status status={p.status} />
                )
              </li>
            ))}
          </ul>
        </>
      )}
      {data.builds_on.length > 0 && (
        <>
          <p>Baut auf</p>
          <Steps steps={data.builds_on} source={source} />
        </>
      )}
      {data.closed_by.length > 0 && (
        <>
          <p>Seine Teilziele schließen</p>
          {/* Later steps build on this one, so they are named and not expanded again. */}
          <ul>
            {data.closed_by.map((step) => (
              <li key={step.index}>
                Schritt {step.index + 1}: <code>{step.text}</code> (
                <Status status={step.status} />)
              </li>
            ))}
          </ul>
        </>
      )}
      {(data.definitions?.length ?? 0) > 0 && (
        <Disclosure summary="Definitionen des ganzen Beweises">
          <ul>
            {data.definitions.map((d) => (
              <li key={d.name}>
                <code>
                  {d.name} : {d.type}
                </code>
                {d.doc && <p>{d.doc}</p>}
              </li>
            ))}
          </ul>
        </Disclosure>
      )}
    </div>
  );
}

const Unproven = ({ children }: { children: ReactNode }) => (
  <p data-status="NOT_VERIFIED">
    {children} Die Abhängigkeiten gelten als nicht verifiziert.
  </p>
);

function Proofs({
  runId,
  resultIds,
  fetchFn,
}: {
  runId: string;
  resultIds: readonly string[];
  fetchFn: typeof fetch;
}) {
  const { data, error, reload } = useLoad(
    (f) => loadReport(runId, f),
    fetchFn,
    runId,
  );
  if (error !== undefined) return <Failed retry={reload} />;
  if (data === undefined) return <p>Lade Belege …</p>;
  const proof = data?.proofs.find((p) =>
    resultIds.includes(p.verification_result_id),
  );
  const steps = proof?.derivation?.steps;
  // A running run may write its report after this was opened.
  if (data === null || proof === undefined || steps === undefined)
    return (
      <>
        <Unproven>
          {data === null
            ? "Zu diesem Run gibt es noch keinen Bericht."
            : `Bericht Version ${data.version} enthält zu diesem Schritt keine Herleitung.`}
        </Unproven>
        <Button onClick={reload}>Erneut laden</Button>
      </>
    );
  const source = {
    runId,
    version: data.version,
    resultId: proof.verification_result_id,
    fetchFn,
  };
  return (
    <>
      <p>Herleitung aus Bericht Version {data.version}.</p>
      <ol>
        {steps.map((step) => (
          <li key={step.index}>
            <Disclosure summary={<code>{step.text}</code>}>
              <Justification index={step.index} source={source} />
            </Disclosure>
          </li>
        ))}
      </ol>
    </>
  );
}

/**
 * "Why is this step valid?" (F-17.10): hypotheses, theorems and earlier steps of the verified
 * proof at a node, expandable down to the definitions. What has no evidence is shown as not
 * verified.
 */
export function WhyValid({
  runId,
  resultIds,
  fetchFn,
}: {
  runId: string;
  resultIds: readonly string[];
  fetchFn: typeof fetch;
}) {
  return (
    <Panel label="Warum ist dieser Schritt gültig?" level={4}>
      {resultIds.length === 0 ? (
        <Unproven>
          An diesem Knoten ist kein geprüfter Beweisschritt belegt.
        </Unproven>
      ) : (
        <Disclosure summary="Belege anzeigen">
          <Proofs runId={runId} resultIds={resultIds} fetchFn={fetchFn} />
        </Disclosure>
      )}
    </Panel>
  );
}
