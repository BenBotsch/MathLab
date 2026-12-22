import { getObjectReuse } from "../api";
import { errorText } from "../errorText";
import { useLoad } from "../useLoad";
import { LoadError } from "./LoadError";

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
    <section aria-label="Wiederverwendung in anderen Problemen">
      <h4>Wiederverwendung in anderen Problemen</h4>
      {error !== undefined ? (
        <LoadError onRetry={reload}>
          Wiederverwendung nicht ladbar: {errorText(error)}
        </LoadError>
      ) : response === undefined ? (
        <p>Wiederverwendung wird geladen …</p>
      ) : response.problems.length === 0 ? (
        <p>Kein verifizierter Schritt eines anderen Problems verwendet es.</p>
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
    </section>
  );
}
