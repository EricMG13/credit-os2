import { FindingParagraph, findingBlocks, readFinding } from "../../../ReportContent";
import { evidencePath, type OutputEntry, type Section } from "../../../publishedReport";
import { traceKey } from "../../../reportView";
import { KEY_FINDINGS } from "../../moduleFrameModel";
import { LeadFindings } from "../../ModuleFrame";
import { slotSections } from "../foundation/financialSlots";
import { LaneTile, statedGap } from "../parts";
import { eventsOf, leadHref } from "../read";
import type { LeadProps, ModuleSlotContent } from "../types";

function SlotPassage({ lead, section }: { lead: LeadProps; section: Section }) {
  const { entry, run } = lead;
  const paragraphs = section.blocks.filter((block) => block.type === "text");
  // A legacy section gives all its paragraphs the same disclosure name. Open that section once.
  const grouped =
    paragraphs.length > 1 && paragraphs.every(({ text }) => !("lead" in readFinding(text)));
  // Key findings that carry a lead are drawn as the always-open lead list (G-4); a lead-less
  // paragraph is drawn as before.
  const led = section.heading.toLowerCase() === KEY_FINDINGS.toLowerCase();
  const leads = led ? paragraphs.filter(({ text }) => "lead" in readFinding(text)) : [];
  const plain = leads.length ? paragraphs.filter((block) => !leads.includes(block)) : paragraphs;
  const content = plain.map((block) => (
    <FindingParagraph
      key={block.line}
      block={block}
      disclosure={grouped ? undefined : section.heading}
      href={evidencePath(run.folder, entry, block.line)}
      trace={traceKey(entry, block.line)}
      pathway={run.pathway}
    />
  ));
  return grouped ? (
    <details>
      <summary className="min-h-8 cursor-pointer rounded-ds-xs py-1 text-body font-medium text-text-primary focus-visible:outline-2 focus-visible:outline-focus">
        {section.heading}
      </summary>
      <div className="grid gap-3 py-2">{content}</div>
    </details>
  ) : (
    <>
      {leads.length > 0 && (
        <LeadFindings
          blocks={leads}
          entry={entry}
          folder={run.folder}
          pathway={run.pathway}
          heading={section.heading}
        />
      )}
      {content}
    </>
  );
}

export function slotPassages(lead: LeadProps, headings: readonly string[]) {
  const { entry } = lead;
  const sections = findingBlocks(entry.sections, entry).filter(
    ({ heading, blocks }) =>
      headings.includes(heading.toLowerCase()) && blocks.some((block) => block.type === "text"),
  );
  if (!sections.length) return null;
  return {
    sectionLines: entry.sections.flatMap(({ line, blocks }) =>
      sections.some((section) => section.line === line) &&
      blocks.every((block) => block.type === "text")
        ? [line]
        : [],
    ),
    content: (
      <div className="grid min-w-0 gap-2">
        {sections.map((section) => (
          <SlotPassage key={section.line} lead={lead} section={section} />
        ))}
      </div>
    ),
  };
}

function writtenLane(entry: OutputEntry, name: string) {
  const lane = eventsOf(entry, name);
  if (lane?.state !== "ready" || lane.events.length || lane.unplaced.length !== 1) return lane;
  const [row] = lane.unplaced;
  if (!row || row.date !== row.event) return lane;
  const gap = statedGap(row.event);
  return gap ? { state: "gap" as const, line: row.line, reason: gap.reason } : lane;
}

export function datedSlot(lead: LeadProps, name: string, title: string): ModuleSlotContent | null {
  const lane = writtenLane(lead.entry, name);
  if (!lane) return slotPassages(lead, [`events: ${name.toLowerCase()}`]);
  return {
    presentation: "tile",
    sectionLines: slotSections(lead.entry, [lane.line]),
    indicator: lane.state === "gap" ? "gap" : undefined,
    content: (
      <LaneTile
        lane={lane}
        span={12}
        label={title}
        title={title}
        href={leadHref(lead)}
        asOf={lead.run.asOf}
      />
    ),
  };
}
