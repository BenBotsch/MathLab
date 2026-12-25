import type { NodeDetails } from "../../inspector";
import { Panel } from "../ui/Panel";

/** Lean goal and hypotheses of the node (UI §7.1 point 2; F-17.01). */
export function LeanStatement({ details }: { details: NodeDetails }) {
  return (
    <Panel label="Lean-Aussage" level={4}>
      {details.hypotheses.length > 0 && (
        <ul className="inspector-hypotheses" aria-label="Hypothesen">
          {details.hypotheses.map((h, i) => (
            <li key={i}>
              <code>{h}</code>
            </li>
          ))}
        </ul>
      )}
      <pre className="inspector-lean">
        <code>⊢ {details.target}</code>
      </pre>
      <p className="inspector-source">
        Knoten <code>{details.nodeId}</code>, Ereignis #{details.sequence}
      </p>
    </Panel>
  );
}
