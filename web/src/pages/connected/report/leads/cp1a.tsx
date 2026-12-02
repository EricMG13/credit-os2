import { FindingParagraph, findingBlocks } from "../../ReportContent";
import { classifySections, evidencePath, type Section } from "../../publishedReport";
import { traceKey } from "../../reportView";
import { FixedSlot } from "../ModuleProse";
import { Bento } from "../overview/Tile";
import { BusinessCapitalTimeline } from "./BusinessCapitalTimeline";
import { BusinessOperating } from "./BusinessOperating";
import { BusinessRevenueMix } from "./BusinessRevenueMix";
import { BusinessStructure } from "./BusinessStructure";
import { businessMixTable } from "./businessMix";
import { businessStructure } from "./businessStructureData";
import { withDraws } from "./draws";
import { slotSections } from "./foundation/financialSlots";
import { drawsNothing, eventsOf, leadHref, mapOf, readerCell } from "./read";
import type { LeadProps, ModuleSlot } from "./types";

function writtenSections(lead: LeadProps, sections: Section[]) {
  const { entry, run } = lead;
  const written = sections.flatMap(({ blocks, heading, line }) => {
    const prose = blocks.filter((block) => block.type === "text");
    return prose.length ? [{ heading, line, prose }] : [];
  });
  if (!written.length) return null;
  return {
    sectionLines: entry.sections.flatMap(({ line, blocks }) =>
      sections.some((section) => section.line === line) &&
      blocks.every((block) => block.type === "text")
        ? [line]
        : [],
    ),
    content: (
      <div className="grid min-w-0 gap-4">
        {written.map(({ heading, line, prose }) => (
          <section key={line} className="grid min-w-0 gap-2">
            <h4 className="text-small font-medium text-text-primary">{readerCell(heading)}</h4>
            {prose.map((block) => (
              <FindingParagraph
                key={block.line}
                block={block}
                trace={traceKey(entry, block.line)}
                href={evidencePath(run.folder, entry, block.line)}
                pathway={run.pathway}
                disclosure={readerCell(heading)}
              />
            ))}
          </section>
        ))}
      </div>
    ),
  };
}

function findings(lead: LeadProps) {
  const { entry } = lead;
  const allowed = new Set(
    classifySections(entry.sections).flatMap(({ section, role }) =>
      (role === "finding" || role === "passage") &&
      !/^(?:Bottom line|Limitations)$/i.test(section.heading)
        ? [section.line]
        : [],
    ),
  );
  return writtenSections(
    lead,
    findingBlocks(entry.sections, entry).filter(({ line }) => allowed.has(line)),
  );
}

function drawingProse(lead: LeadProps, headings: string[]) {
  const sections = classifySections(lead.entry.sections).flatMap(({ role, section }) =>
    role === "drawing" &&
    headings.includes(section.heading.toLowerCase()) &&
    section.blocks.every((block) => block.type === "text")
      ? [section]
      : [],
  );
  return writtenSections(lead, sections);
}

const businessSlots: readonly ModuleSlot[] = [
  {
    id: "revenue-mix",
    size: "chart",
    title: "Revenue mix",
    label: "Revenue mix",
    read: (lead) => {
      const register = businessMixTable(lead.entry);
      return register
        ? {
            presentation: "tile",
            sectionLines: slotSections(lead.entry, [register.line]),
            content: <BusinessRevenueMix register={register} href={leadHref(lead)} />,
          }
        : drawingProse(lead, ["chart data: revenue mix"]);
    },
  },
  {
    id: "corporate-structure",
    size: "chart",
    title: "Corporate and debt structure",
    label: "Structure",
    read: (lead) => {
      const data = businessStructure(lead.entry);
      const mapLine = data.map.state === "absent" ? undefined : data.map.line;
      if (data.map.state === "absent" && !data.instruments.length)
        return drawingProse(lead, [
          "map: ownership and control",
          "map: corporate and debt structure",
        ]);
      return {
        presentation: "tile",
        sectionLines: slotSections(lead.entry, [mapLine, data.debtLine]),
        indicator: data.map.state === "ready" ? undefined : "gap",
        content: <BusinessStructure lead={lead} data={data} />,
      };
    },
  },
  {
    id: "capital-allocation",
    size: "chart",
    title: "Capital allocation",
    label: "Capital allocation",
    read: (lead) => {
      const lane = eventsOf(lead.entry, "Issuer history");
      return lane
        ? {
            presentation: "tile",
            sectionLines: slotSections(lead.entry, [lane.line]),
            indicator: lane.state === "gap" ? "gap" : undefined,
            content: (
              <BusinessCapitalTimeline
                lane={lane}
                entry={lead.entry}
                href={leadHref(lead)}
                asOf={lead.run.asOf}
              />
            ),
          }
        : drawingProse(lead, ["events: issuer history"]);
    },
  },
  {
    id: "operating-model",
    size: "chart",
    title: "Operating model to credit",
    label: "Operating model",
    read: (lead) => {
      const map = mapOf(lead.entry, "operating model to credit");
      if (map.state === "absent") return drawingProse(lead, ["map: operating model to credit"]);
      return {
        presentation: "tile",
        sectionLines: slotSections(lead.entry, [map.line]),
        indicator: map.state === "gap" ? "gap" : undefined,
        content: <BusinessOperating lead={lead} map={map} />,
      };
    },
  },
  { id: "findings", size: "prose", title: "Findings", label: "Findings", read: findings },
];

const slots = businessSlots.map((slot): ModuleSlot => ({
  ...slot,
  read: (lead) => (drawsNothing(lead.entry) ? null : slot.read(lead)),
}));

export const BusinessLead = withDraws(
  function BusinessLead(lead: LeadProps) {
    if (drawsNothing(lead.entry)) return null;
    return (
      <Bento>
        {slots.map((slot) => (
          <FixedSlot key={slot.id} slot={slot} filled={slot.read(lead)} />
        ))}
      </Bento>
    );
  },
  ["maps", "events"],
);

BusinessLead.slots = slots;
