import { useState } from "react";
import { getRun, sendCommand } from "../../api";
import { errorText } from "../../errorText";
import { Button } from "../ui/Button";
import { ErrorState } from "../ui/ErrorState";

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
