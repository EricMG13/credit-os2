import { useContext } from "react";
import { findingBlocks } from "../../../ReportContent";
import type { OutputEntry, Section } from "../../../publishedReport";
import { KEY_FINDINGS } from "../../moduleFrameModel";
import { LeadFindings, ModuleParagraph } from "../../ModuleFrame";
import { readableTitle } from "../../moduleRecordsModel";
import { slotSections } from "../foundation/financialSlots";
import { LaneTile, NamedCard, statedGap } from "../parts";
import { eventsOf, leadHref } from "../read";
import type { LeadProps, ModuleSlotContent } from "../types";

function SlotPassage({
  lead,
  section,
  named,
  first,
}: {
  lead: LeadProps;
  section: Section;
  named: boolean;
  first: boolean;
}) {
  const { entry, run } = lead;
  const cardTitle = useContext(NamedCard);
  const title = readableTitle(section.heading, undefined, run.pathway);
  const paragraphs = section.blocks.filter((block) => block.type === "text");
  // Key findings are one numbered list in written order (O-20, ruling 22). Both Key findings and
  // other sections render openly through `LeadFindings` / `ModuleParagraph` (`ShapedNarrative`). A
  // slot holding several sections names each one with a subheading, since the card title names
  // only the slot.
  const findings = section.heading.toLowerCase() === KEY_FINDINGS.toLowerCase();
  return findings ? (
    <LeadFindings
      blocks={paragraphs}
      entry={entry}
      folder={run.folder}
      pathway={run.pathway}
      heading={section.heading}
    />
  ) : (
    <>
      {named && !(first && title.toLowerCase() === cardTitle?.toLowerCase()) && (
        <h4 className="text-body font-medium text-text-primary">{title}</h4>
      )}
      {paragraphs.map((block) => (
        <ModuleParagraph
          key={block.line}
          block={block}
          entry={entry}
          folder={run.folder}
          pathway={run.pathway}
          heading={section.heading}
        />
      ))}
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
        {sections.map((section, index) => (
          <SlotPassage
            key={section.line}
            lead={lead}
            section={section}
            named={sections.length > 1}
            first={index === 0}
          />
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

export function datedSlot(
  lead: LeadProps,
  name: string,
  title: string,
  fullWidth = false,
): ModuleSlotContent | null {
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
        fullWidth={fullWidth}
      />
    ),
  };
}
