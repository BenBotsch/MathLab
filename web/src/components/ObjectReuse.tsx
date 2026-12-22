import { useEffect, useState } from "react";
import { getObjectReuse, type ObjectReuseResponse } from "../api";
import { errorText } from "../errorText";

/**
 * Other problems that reuse a lemma or theorem (UI §6.3; F-21.16). The server counts only steps
 * the checker verified, and leaves out the problem the object comes from. Remount with a new
 * `key` for another object.
 */
export function ObjectReuse({
  objectId,
  fetchFn,
}: {
  objectId: string;
  fetchFn?: typeof fetch | undefined;
}) {
  const [response, setResponse] = useState<ObjectReuseResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let stale = false;
    getObjectReuse(objectId, fetchFn).then(
      (body) => {
        if (stale) return;
        setError(null);
        setResponse(body);
      },
      (reason: unknown) => {
        if (!stale) setError(errorText(reason));
      },
    );
    return () => {
      stale = true;
    };
  }, [objectId, fetchFn]);

  return (
    <section aria-label="Wiederverwendung in anderen Problemen">
      <h4>Wiederverwendung in anderen Problemen</h4>
      {error !== null ? (
        <p role="alert">Wiederverwendung nicht ladbar: {error}</p>
      ) : response === null ? (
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
