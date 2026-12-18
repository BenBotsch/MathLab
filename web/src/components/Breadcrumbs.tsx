import { breadcrumbs } from "../commands";

/** Header breadcrumbs: page, run and node of the view state (F-15.21). */
export function Breadcrumbs({
  page,
  runId,
  nodeId,
}: {
  page: string;
  runId: string | null;
  nodeId: string | null;
}) {
  const crumbs = breadcrumbs(page, runId, nodeId);
  return (
    <nav className="breadcrumbs" aria-label="Brotkrumen">
      <ol>
        {crumbs.map((crumb, index) => (
          <li
            key={crumb.kind}
            aria-current={index === crumbs.length - 1 ? "location" : undefined}
          >
            {crumb.label}
          </li>
        ))}
      </ol>
    </nav>
  );
}
