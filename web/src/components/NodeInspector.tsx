import { type EventEnvelope } from "../api";
import { alternatives, nodeDetails, stateDiff } from "../inspector";
import { attemptInfo } from "../attempt";
import { nodeLemmas } from "../provenance";
import { eventsUntil } from "../replay";
import { stepVerification, verifiedResults } from "../verification";
import { useRunEvents } from "../useRunEvents";
import { AlternativesView } from "./nodeInspector/AlternativesView";
import { AttemptView } from "./nodeInspector/AttemptView";
import { LeanStatement } from "./nodeInspector/LeanStatement";
import { LemmaProvenanceView } from "./nodeInspector/LemmaProvenanceView";
import { MethodSection } from "./nodeInspector/MethodSection";
import { StateDiffView } from "./nodeInspector/StateDiffView";
import { TargetStatement } from "./nodeInspector/TargetStatement";
import { VerificationPanel } from "./nodeInspector/VerificationPanel";
import { WhyValid } from "./nodeInspector/WhyValid";
import { EmptyState } from "./ui/EmptyState";
import { ErrorState } from "./ui/ErrorState";

export { VerificationPanel };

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
      <TargetStatement latex={details.latex} />
      <LeanStatement details={details} />
      <MethodSection details={details} attempt={attempt} />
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
      {runId !== undefined && (
        <WhyValid
          key={`why-${nodeId}`}
          runId={runId}
          resultIds={verifiedResults(events, nodeId)}
          fetchFn={fetchFn}
        />
      )}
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
