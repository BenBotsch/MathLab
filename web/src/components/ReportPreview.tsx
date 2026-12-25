import type { ReactNode } from "react";
import type { ReportPreview as Preview } from "../api";

type Block = Preview["blocks"][number];

const HEADINGS = { title: "h3", section: "h4", subsection: "h5" } as const;

/**
 * The blocks of a report as headings, paragraphs, lists and code. The texts come from problems,
 * proofs and models and are shown literally.
 */
export function ReportPreview({ blocks }: { blocks: readonly Block[] }) {
  const parts: ReactNode[] = [];
  let items: ReactNode[] = [];
  const closeList = () => {
    if (items.length === 0) return;
    parts.push(<ul key={`list-${parts.length}`}>{items}</ul>);
    items = [];
  };
  blocks.forEach((block, index) => {
    if (block.kind === "item") {
      items.push(<li key={index}>{block.text}</li>);
      return;
    }
    closeList();
    if (block.kind === "code") {
      parts.push(
        <pre key={index}>
          <code>{block.text}</code>
        </pre>,
      );
    } else if (block.kind === "text") {
      parts.push(<p key={index}>{block.text}</p>);
    } else {
      const Heading = HEADINGS[block.kind];
      parts.push(<Heading key={index}>{block.text}</Heading>);
    }
  });
  closeList();
  return <div className="report-preview">{parts}</div>;
}
