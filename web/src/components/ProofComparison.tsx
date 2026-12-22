import {
  comparisonProblem,
  proofRoute,
  type CheckStatus,
  type ProofRouteView,
} from "../proofComparison";
import { loadProjection } from "../state";
import type { NodeStatus } from "../theme/tokens";
import { NodeStatusBadge } from "./NodeStatusBadge";
import { errorText } from "../errorText";
import { useLoad } from "../useLoad";
import { ErrorState } from "./ui/ErrorState";
import { Panel } from "./ui/Panel";

/** Checker outcome shown with the node status badge: label and icon, never colour alone. */
const BADGE: Record<CheckStatus, NodeStatus> = {
  VERIFIED: "VERIFIED",
  REJECTED: "FAILED",
  OPEN: "WAITING",
};

/** One column: method, route status and the steps in proposal order. Read-only (UI §4.4). */
export function RouteColumn({ route }: { route: ProofRouteView }) {
  return (
    <article
      className="proof-route"
      aria-label={`Beweis aus Run ${route.runId}`}
    >
      <h3>
        {route.methods.length > 0
          ? route.methods.join(", ")
          : "Methode unbekannt"}
      </h3>
      <p>
        <NodeStatusBadge status={route.verified ? "VERIFIED" : "WAITING"} />{" "}
        {route.verified
          ? "Formal geprüfter Beweis"
          : "Kein vollständiger Prüfnachweis"}
      </p>
      <p className="placeholder">
        Run <code>{route.runId}</code> · {route.steps.length} Schritte
        {route.lemmas > 0 &&
          ` · ${route.verifiedLemmas} von ${route.lemmas} Teilzielen geprüft`}
      </p>
      <ol>
        {route.steps.map((step) => (
          <li key={step.stepId} data-status={step.status}>
            <NodeStatusBadge status={BADGE[step.status]} />
            {step.lemma !== null && <strong> {step.lemma}</strong>}
            <pre>
              <code>{step.tactic}</code>
            </pre>
          </li>
        ))}
      </ol>
    </article>
  );
}

/** The routes side by side, or the reason why they cannot be compared. */
export function ProofComparisonView({
  routes,
}: {
  routes: readonly ProofRouteView[];
}) {
  const problem = comparisonProblem(routes);
  return (
    <Panel
      className="proof-comparison"
      label="Beweisvergleich"
      title="Alternative Beweise"
      level={2}
    >
      {problem !== null ? (
        <p role="status">{problem}</p>
      ) : (
        <>
          {routes[0]?.statement && (
            <p>
              Ziel: <code>{routes[0].statement}</code>
            </p>
          )}
          <p className="placeholder">
            Länge und Schrittzahl sind keine Wahrheitskriterien. Geprüft ist ein
            Beweis nur durch den formalen Prüfnachweis.
          </p>
          <div className="proof-routes">
            {routes.map((route) => (
              <RouteColumn key={route.runId} route={route} />
            ))}
          </div>
        </>
      )}
    </Panel>
  );
}

/** Load the events of each run and compare the routes (F-16.08). */
export function ProofComparison({
  runIds,
  fetchFn,
}: {
  runIds: readonly string[];
  fetchFn: typeof fetch;
}) {
  const key = runIds.join(",");
  const { data, error, reload } = useLoad(
    async (f) => {
      const ids = key === "" ? [] : key.split(",");
      const projections = await Promise.all(
        ids.map((id) => loadProjection(id, f)),
      );
      return projections.map((p, i) => proofRoute(ids[i] ?? "", p.events));
    },
    fetchFn,
    key,
  );

  if (error !== undefined)
    return <ErrorState onRetry={reload}>{errorText(error)}</ErrorState>;
  if (data === undefined) return <p>Lade Beweise …</p>;
  return <ProofComparisonView routes={data} />;
}
