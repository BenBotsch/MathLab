import { useState } from "react";
import { getReport, type ProofReport } from "../api";
import { errorText } from "../errorText";
import { DEFAULT_LAB_TAB } from "../labTabs";
import { DEFAULT_PAGE } from "../navigation";
import { formatRoute } from "../route";
import { useLoad } from "../useLoad";
import { useRunEvents } from "../useRunEvents";
import { nodeOfResult, rootGoal } from "../verification";
import { MathText } from "./MathText";
import { Disclosure, Justification } from "./nodeInspector/WhyValid";
import { EmptyState } from "./ui/EmptyState";
import { ErrorState } from "./ui/ErrorState";
import { Field } from "./ui/Field";

type Content = ProofReport["content"];
type Proof = Content["proofs"][number];
type Explanation = NonNullable<Proof["explanations"]>[number];
type Reference = NonNullable<
  Explanation["paragraphs"][number]["references"]
>[number];

const DEPTHS: Readonly<Record<Explanation["depth"], string>> = {
  BEGINNER: "Einsteiger",
  EXPERT: "Fachpublikum",
};

/**
 * The Explanation Viewer (ARCH §14.1; F-13.10): the explanations of one report version, paragraph
 * by paragraph, each with its evidence and a link to its node in the proof graph. No wording in
 * them was checked, and nothing here says otherwise.
 */
export function ExplanationViewer({
  runId,
  version,
  fetchFn,
}: {
  runId: string;
  version: number;
  fetchFn: typeof fetch;
}) {
  return (
    <Disclosure summary="Erklärungen Schritt für Schritt">
      <Explanations runId={runId} version={version} fetchFn={fetchFn} />
    </Disclosure>
  );
}

function Explanations({
  runId,
  version,
  fetchFn,
}: {
  runId: string;
  version: number;
  fetchFn: typeof fetch;
}) {
  const report = useLoad(
    (f) => getReport(runId, version, f),
    fetchFn,
    `${runId}/${version}`,
  );
  const events = useRunEvents(runId, fetchFn);
  const [depth, setDepth] = useState<Explanation["depth"]>("BEGINNER");
  if (report.data === undefined)
    return report.error === undefined ? (
      <p role="status">Erklärungen laden …</p>
    ) : (
      <ErrorState onRetry={report.reload}>{errorText(report.error)}</ErrorState>
    );
  const { content } = report.data;
  return (
    <div className="explanations">
      <p>
        Die Texte stammen von einem Sprachmodell. Ihr Wortlaut ist nicht geprüft
        und sie sind kein Beweis.
      </p>
      <Field label="Erklärungstiefe">
        <select
          value={depth}
          onChange={(event) =>
            setDepth(event.target.value as Explanation["depth"])
          }
        >
          {Object.entries(DEPTHS).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>
      </Field>
      {events.kind === "failed" && (
        <ErrorState>
          Run-Ereignisse nicht ladbar, daher fehlen die Links in den Proof
          Graph.
        </ErrorState>
      )}
      {(content.proofs ?? []).map((proof, index) => {
        const explanation = proof.explanations?.find((e) => e.depth === depth);
        return (
          <section key={proof.verification_result_id}>
            <h4>Beweis {index + 1}</h4>
            {proof.verification?.status === "REJECTED" && (
              <p data-status="NOT_VERIFIED">
                Zurückgenommen: Eine spätere Nachprüfung hat diesen Beweis
                abgelehnt.
              </p>
            )}
            {explanation === undefined ? (
              <EmptyState>
                Diese Version enthält zu diesem Beweis keine Erklärung in dieser
                Tiefe.
              </EmptyState>
            ) : (
              <ol>
                {explanation.paragraphs.map((paragraph, number) => (
                  <li key={`${explanation.explanation_id}/${number}`}>
                    <MathText text={paragraph.text} />
                    <Evidence
                      references={paragraph.references ?? []}
                      content={content}
                      proof={proof}
                      runId={runId}
                      version={version}
                      fetchFn={fetchFn}
                    />
                    {events.kind === "loaded" && (
                      <NodeLinks
                        runId={runId}
                        references={paragraph.references ?? []}
                        content={content}
                        proof={proof}
                        events={events.events}
                      />
                    )}
                  </li>
                ))}
              </ol>
            )}
          </section>
        );
      })}
    </div>
  );
}

function Evidence({
  references,
  content,
  proof,
  runId,
  version,
  fetchFn,
}: {
  references: readonly Reference[];
  content: Content;
  proof: Proof;
  runId: string;
  version: number;
  fetchFn: typeof fetch;
}) {
  if (references.length === 0)
    return <p data-status="NOT_VERIFIED">Nicht bewiesen: ohne Bezug.</p>;
  const source = {
    runId,
    version,
    resultId: proof.verification_result_id,
    fetchFn,
  };
  return (
    <ul>
      {unique(references).map(({ kind, value }) => {
        if (kind === "STEP") {
          const index = Number(value) - 1;
          const step = proof.derivation?.steps[index];
          return (
            <li key={`step/${value}`}>
              <Disclosure
                summary={
                  <>
                    Beleg: Schritt {value} <code>{step?.text}</code>
                  </>
                }
              >
                <Justification index={index} source={source} />
              </Disclosure>
            </li>
          );
        }
        if (kind === "LEMMA") {
          const premise = proof.derivation?.premises.find(
            (p) => p.name === value,
          );
          return (
            <li key={`lemma/${value}`}>
              <Disclosure summary={`Beleg: Satz ${value}`}>
                <p>
                  <code>
                    {value} : {premise?.type}
                  </code>{" "}
                  ({premise?.module ?? "im Beweis erklärt"})
                </p>
              </Disclosure>
            </li>
          );
        }
        return (
          <li key="statement">
            <Disclosure summary="Beleg: Zielaussage">
              <pre>
                <code>
                  {content.target?.lean_code ?? proof.derivation?.statement}
                </code>
              </pre>
            </Disclosure>
          </li>
        );
      })}
    </ul>
  );
}

/** A tag may name the same step or lemma twice. */
function unique(references: readonly Reference[]): Reference[] {
  return [
    ...new Map(references.map((r) => [`${r.kind}/${r.value}`, r])).values(),
  ];
}

/** The node of the proof the paragraph explains, and of each lemma of the run it names. */
function NodeLinks({
  runId,
  references,
  content,
  proof,
  events,
}: {
  runId: string;
  references: readonly Reference[];
  content: Content;
  proof: Proof;
  events: Parameters<typeof nodeOfResult>[0];
}) {
  const links: { label: string; nodeId: string | null }[] = [
    {
      label: "Knoten im Proof Graph",
      // A proposal made by hand names no node; every proof of a report proves the target.
      nodeId:
        nodeOfResult(events, proof.verification_result_id) ?? rootGoal(events),
    },
  ];
  for (const { kind, value } of unique(references)) {
    const lemma =
      kind === "LEMMA"
        ? content.lemmas.find((l) => l.name === value)
        : undefined;
    if (lemma?.verification_result_id)
      links.push({
        label: `Knoten des Lemmas ${lemma.name}`,
        nodeId: nodeOfResult(events, lemma.verification_result_id),
      });
  }
  return (
    <p className="explanation-links">
      {links.map(({ label, nodeId }) =>
        nodeId === null ? (
          <span key={label}>{label}: keiner aufgezeichnet</span>
        ) : (
          <a
            key={label}
            href={formatRoute({
              page: DEFAULT_PAGE,
              runId,
              nodeId,
              tab: "graph",
              lab: DEFAULT_LAB_TAB,
            })}
          >
            {label}
          </a>
        ),
      )}
    </p>
  );
}
