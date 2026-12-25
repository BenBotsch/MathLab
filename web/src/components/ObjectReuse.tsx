import { getObjectReuse } from "../api";
import { errorText } from "../errorText";
import { useLoad } from "../useLoad";
import { EmptyState } from "./ui/EmptyState";
import { ErrorState } from "./ui/ErrorState";
import { Panel } from "./ui/Panel";

/**
 * Other problems that reuse a lemma or theorem (UI §6.3; F-21.16). The server counts only steps
 * the checker verified, and leaves out the problem the object comes from. Remount with a new
 * `key` for another object.
 */
export function ObjectReuse({
  objectId,
  fetchFn = fetch,
}: {
  objectId: string;
  fetchFn?: typeof fetch | undefined;
}) {
  const {
    data: response,
    error,
    reload,
  } = useLoad((f) => getObjectReuse(objectId, f), fetchFn, objectId);

  return (
    <Panel label="Wiederverwendung in anderen Problemen" level={4}>
      {error !== undefined ? (
        <ErrorState onRetry={reload}>
          Wiederverwendung nicht ladbar: {errorText(error)}
        </ErrorState>
      ) : response === undefined ? (
        <p>Wiederverwendung wird geladen …</p>
      ) : response.problems.length === 0 ? (
        <EmptyState>
          Kein verifizierter Schritt eines anderen Problems verwendet es.
        </EmptyState>
      ) : (
        <>
          <p>
            Probleme mit verifiziertem Beweisschritt: {response.problems.length}
          </p>
          <ul>
            {response.problems.map((p) => (
              <li key={p.problem_id}>
                {p.title}
                <br />
                <small>Läufe: {p.run_ids.join(", ")}</small>
              </li>
            ))}
          </ul>
        </>
      )}
    </Panel>
  );
}
