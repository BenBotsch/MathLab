import { useEffect, useState } from "react";
import { getPossiblePremises, type PossiblePremisesResponse } from "../api";
import { errorText } from "../errorText";

const REASONS: Record<
  Exclude<PossiblePremisesResponse["availability"], "AVAILABLE">,
  string
> = {
  NOT_CONFIGURED: "Der Server läuft ohne Premise-Index.",
  NOT_READY:
    "Der Premise-Index ist nicht bereit: Er wird noch gebaut, oder der Aufbau ist fehlgeschlagen.",
  NO_STATEMENT: "Für dieses Objekt ist keine formale Aussage gespeichert.",
};

/**
 * Premises of the pinned Mathlib that the premise index suggests for an object's statement
 * (UI §6.3; F-21.15). A suggestion is a search hit: the object does not use it, and it is neither
 * a node nor an edge of the knowledge graph. A theorem the object already uses is left out.
 * Remount with a new `key` for another object.
 */
export function PossiblePremises({
  objectId,
  usedNames,
  fetchFn,
}: {
  objectId: string;
  usedNames: readonly string[];
  fetchFn?: typeof fetch | undefined;
}) {
  const [response, setResponse] = useState<PossiblePremisesResponse | null>(
    null,
  );
  const [error, setError] = useState<string | null>(null);
  useEffect(() => {
    let stale = false;
    getPossiblePremises(objectId, fetchFn).then(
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

  const suggestions = (response?.premises ?? []).filter(
    (p) => !usedNames.includes(p.name),
  );
  return (
    <section aria-label="Mögliche Premises" className="possible-premises">
      <h4>Mögliche Premises (Vorschläge)</h4>
      {error !== null ? (
        <p role="alert">Vorschläge nicht ladbar: {error}</p>
      ) : response === null ? (
        <p>Vorschläge werden geladen …</p>
      ) : response.availability !== "AVAILABLE" ? (
        <p>{REASONS[response.availability]}</p>
      ) : suggestions.length === 0 ? (
        <p>Der Premise-Index schlägt keine weitere Premise vor.</p>
      ) : (
        <>
          <p>
            Suchtreffer in Mathlib zur Aussage. Sie werden nicht verwendet und
            sind für dieses Objekt nicht geprüft.
          </p>
          <ul>
            {suggestions.map((p) => (
              <li key={p.name}>
                Vorschlag: <code>{p.name}</code> : <code>{p.type}</code>
                <br />
                <small>{p.reference}</small>
              </li>
            ))}
          </ul>
        </>
      )}
    </section>
  );
}
