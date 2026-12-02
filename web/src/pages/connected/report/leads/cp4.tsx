import { PublishedSource } from "../PublishedTrace";
import { leadTests } from "./bullet";
import { covenantBaskets } from "./covenantBaskets";
import { CovenantLadder, reportedMark } from "./covenantLadder";
import { withDraws } from "./draws";
import { slotSections } from "./foundation/financialSlots";
import { datedSlot, slotPassages } from "./kit/slotContent";
import { LeadFigure, LeadGap, MapTile, Trace } from "./parts";
import { chartOf, drawsNothing, leadHref, mapOf, sectionParagraphs } from "./read";
import type { LeadProps, ModuleSlot, ModuleSlotContent } from "./types";
import { ChartGap, writtenTable } from "./written";

const TITLE = "Covenant headroom";

function headroom(lead: LeadProps): ModuleSlotContent | null {
  const { entry } = lead;
  const chart = chartOf(entry, TITLE);
  if (chart.state === "absent") return slotPassages(lead, ["chart data: covenant headroom"]);
  const href = leadHref(lead);
  if (chart.state === "gap") {
    const line = entry.output.chartGaps?.find(({ title }) => title === TITLE)?.table;
    return {
      presentation: "tile",
      indicator: "gap",
      sectionLines: slotSections(entry, [line]),
      content: (
        <LeadGap
          span={12}
          label={TITLE}
          title={TITLE}
          reason={chart.reason}
          trace={line === undefined ? undefined : <Trace href={href(line)} name={TITLE} />}
        />
      ),
    };
  }
  const tests = chart.state === "ready" ? leadTests(chart.table, chart.descriptor) : null;
  if (chart.state !== "ready" || !tests?.length)
    return {
      presentation: "tile",
      indicator: "gap",
      sectionLines: slotSections(entry, [chart.table.line]),
      content: (
        <ChartGap
          chart={chart}
          span={12}
          label={TITLE}
          title={TITLE}
          href={href}
          unread="This page could not read the covenant headroom."
          absent="This page could not read the covenant headroom."
        />
      ),
    };
  const { table } = chart;
  const notes = sectionParagraphs(entry, "Chart data: covenant headroom").flatMap(({ text }) =>
    text ? [text] : [],
  );
  return {
    presentation: "tile",
    sectionLines: slotSections(entry, [table.line]),
    content: (
      <LeadFigure
        span={12}
        label={TITLE}
        title={TITLE}
        trace={
          <PublishedSource
            href={href(table.line)}
            name={TITLE}
            context={
              notes.length
                ? {
                    heading: TITLE,
                    statement: "",
                    details: [],
                    notes: { limitations: notes },
                  }
                : undefined
            }
          >
            View source
          </PublishedSource>
        }
        figure={
          <CovenantLadder
            tests={tests}
            mark={reportedMark(lead)}
            href={(at) => href(table.rowLines?.[at] ?? table.line)}
          />
        }
        table={writtenTable(table, href)}
      />
    ),
  };
}

function legalMap(lead: LeadProps, name: string, title: string): ModuleSlotContent | null {
  const map = mapOf(lead.entry, name);
  if (map.state === "absent") return slotPassages(lead, [`map: ${name}`]);
  return {
    presentation: "tile",
    sectionLines: slotSections(lead.entry, [map.line]),
    indicator: map.state === "gap" ? "gap" : undefined,
    content: (
      <MapTile
        map={map}
        span={12}
        label={title}
        title={title}
        href={leadHref(lead)}
        absent="No relationships were supplied."
        typeColours
      />
    ),
  };
}

const SLOTS: readonly ModuleSlot[] = [
  { id: "covenants", size: "table", label: "Tests", title: TITLE, read: headroom },
  {
    id: "baskets",
    size: "table",
    label: "Baskets",
    title: "Baskets and capacity",
    read: covenantBaskets,
  },
  {
    id: "entities",
    size: "chart",
    label: "Entities",
    title: "Legal entities",
    read: (lead) => legalMap(lead, "legal entities", "Legal entities"),
  },
  {
    id: "intercreditor",
    size: "chart",
    label: "Intercreditor",
    title: "Intercreditor",
    read: (lead) => legalMap(lead, "intercreditor", "Intercreditor"),
  },
  {
    id: "legal-dates",
    size: "list",
    label: "Dates",
    title: "Legal dates",
    read: (lead) => datedSlot(lead, "Legal", "Legal dates"),
  },
  {
    id: "findings",
    size: "prose",
    label: "Findings",
    title: "Findings",
    read: (lead) =>
      slotPassages(lead, [
        "key findings",
        "contrary evidence",
        "contrary evidence and what would change the view",
        "creditor implication",
        "downside and creditor-control transmission",
        "intercreditor read-through",
      ]),
  },
];

export const LegalLead = withDraws(() => null, ["figures", "maps"]);
LegalLead.slots = SLOTS.map((slot) => ({
  ...slot,
  read: (lead) => (drawsNothing(lead.entry) ? null : slot.read(lead)),
}));
