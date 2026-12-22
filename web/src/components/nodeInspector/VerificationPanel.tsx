import { useState } from "react";
import { getArtifactText } from "../../api";
import { useLoad } from "../../useLoad";
import {
  leanMessages,
  parseAxiomReport,
  parseLog,
  parseManifest,
  type StepVerification,
} from "../../verification";
import { Button } from "../ui/Button";
import { ErrorState } from "../ui/ErrorState";
import { Panel } from "../ui/Panel";
import { AxiomReportView } from "./AxiomReportView";
import { LeanCode } from "./LeanCode";
import { ToolLog } from "./ToolLog";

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
          <ToolLog log={proof.log} messages={messages} />
        </>
      )}
    </Panel>
  );
}
