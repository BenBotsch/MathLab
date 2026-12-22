import { getPossiblePremises, type PossiblePremisesResponse } from "../api";
import { errorText } from "../errorText";
import { useLoad } from "../useLoad";
import { ErrorState } from "./ui/ErrorState";
import { Panel } from "./ui/Panel";
import { EmptyState } from "./ui/EmptyState";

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
  fetchFn = fetch,
}: {
  objectId: string;
  usedNames: readonly string[];
  fetchFn?: typeof fetch | undefined;
}) {
  const {
    data: response,
    error,
    reload,
  } = useLoad((f) => getPossiblePremises(objectId, f), fetchFn, objectId);

  const suggestions = (response?.premises ?? []).filter(
    (p) => !usedNames.includes(p.name),
  );
  return (
    <Panel
      className="possible-premises"
      label="Mögliche Premises"
      title="Mögliche Premises (Vorschläge)"
      level={4}
    >
      {error !== undefined ? (
        <ErrorState onRetry={reload}>
          Vorschläge nicht ladbar: {errorText(error)}
        </ErrorState>
      ) : response === undefined ? (
        <p>Vorschläge werden geladen …</p>
      ) : response.availability !== "AVAILABLE" ? (
        <p>{REASONS[response.availability]}</p>
      ) : suggestions.length === 0 ? (
        <EmptyState>
          Der Premise-Index schlägt keine weitere Premise vor.
        </EmptyState>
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
    </Panel>
  );
}
