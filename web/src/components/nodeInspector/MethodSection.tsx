import type { AttemptInfo } from "../../attempt";
import type { NodeDetails } from "../../inspector";
import { Panel } from "../ui/Panel";
import { Parameters } from "./Parameters";

/** Method, tactic and parameters of the node (UI §7.1 point 3; F-17.11). */
export function MethodSection({
  details,
  attempt,
}: {
  details: NodeDetails;
  attempt: AttemptInfo | null;
}) {
  return (
    <Panel label="Methode" level={4}>
      <dl>
        <dt>Methode</dt>
        <dd>{details.method ?? "keine (Wurzelziel)"}</dd>
        <dt>Taktik</dt>
        <dd>
          {details.tactic === null ? "keine" : <code>{details.tactic}</code>}
        </dd>
        <dt>Parameter</dt>
        <dd>
          <Parameters info={attempt} />
        </dd>
      </dl>
    </Panel>
  );
}
