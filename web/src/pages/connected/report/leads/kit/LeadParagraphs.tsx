import { FindingParagraph } from "../../../ReportContent";
import { evidencePath, type Block } from "../../../publishedReport";
import { traceKey } from "../../../reportView";
import type { LeadProps } from "../types";

/** The written paragraphs of a lead, each with its trace and the heading it discloses under. */
export function LeadParagraphs({
  lead: { entry, run },
  paragraphs,
  className,
}: {
  lead: LeadProps;
  paragraphs: readonly { block: Extract<Block, { type: "text" }>; heading: string }[];
  className: string;
}) {
  return (
    <div className={className}>
      {paragraphs.map(({ block, heading }) => (
        <FindingParagraph
          key={block.line}
          block={block}
          trace={traceKey(entry, block.line)}
          href={evidencePath(run.folder, entry, block.line)}
          pathway={run.pathway}
          disclosure={heading}
        />
      ))}
    </div>
  );
}
