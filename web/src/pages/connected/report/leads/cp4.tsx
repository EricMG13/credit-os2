import { PublishedSource } from "../PublishedTrace";
import { leadTests } from "./bullet";
import { covenantBaskets } from "./covenantBaskets";
import { CovenantLadder, reportedMark } from "./covenantLadder";
import { withDraws } from "./draws";
import { financialTable, slotSections } from "./foundation/financialSlots";
import { datedSlot, slotPassages } from "./kit/slotContent";
import { tableUnder } from "./kit/tables";
import { LeadFigure, LeadGap, Trace } from "./parts";
import { chartOf, drawsNothing, leadHref, sectionParagraphs } from "./read";
import { entityChain, type EntityLink } from "./structureCardData";
import { Button } from "@/components/base/buttons/button";
import { StatusChip } from "@/components/kit/StatusChip";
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

const CONNECTOR_ROLES = ["blue", "violet", "teal", "amber"] as const;
const STRUCTURE_HEADINGS = ["Map: legal entities", "Map: intercreditor", "Capital structure"];

/** Each distinct connector word (case-insensitive, sorted) keeps one pastel role. */
function connectorRoles(links: readonly EntityLink[]) {
  const words = [...new Set(links.map(({ word }) => word.toLowerCase()))].sort((a, b) =>
    a.localeCompare(b, "en"),
  );
  return new Map(
    words.map((word, at) => [word, CONNECTOR_ROLES[at % CONNECTOR_ROLES.length] ?? "blue"]),
  );
}

function EntityChain({ links }: { links: readonly EntityLink[] }) {
  const roles = connectorRoles(links);
  return (
    <ol aria-label="Entity chain" className="grid min-w-0 gap-2">
      {links.map(({ from, to, word, line }) => (
        <li
          key={`${String(line)}-${from}-${word}-${to}`}
          className="flex flex-wrap items-center gap-2"
        >
          <span className="text-body font-medium text-text-primary">{from}</span>
          <span aria-hidden="true" className="h-px w-4 bg-border-hairline" />
          <StatusChip role={roles.get(word.toLowerCase()) ?? "blue"}>{word}</StatusChip>
          <span aria-hidden="true" className="h-px w-4 bg-border-hairline" />
          <span className="text-body font-medium text-text-primary">{to}</span>
        </li>
      ))}
    </ol>
  );
}

const LINK = "min-h-8 max-[480px]:min-h-11 self-start";

/**
 * The one Structure card (G-13): the entity chain from both maps, this module's own Capital
 * structure section as written, and the ways on to the capital-structure ladder and the support
 * map. It draws none of Financial foundation's amounts.
 */
function structure(lead: LeadProps): ModuleSlotContent | null {
  const { entry } = lead;
  const chain = entityChain(entry);
  const capital = tableUnder(entry, "Capital structure");
  const own = capital ? financialTable(lead, capital, "Capital structure", new Set()) : null;
  if (!chain && !own) return null;
  return {
    sectionLines: entry.sections.flatMap(({ line, heading }) =>
      STRUCTURE_HEADINGS.includes(heading) ? [line] : [],
    ),
    content: (
      <div className="grid min-w-0 gap-4">
        {chain && <EntityChain links={chain.links} />}
        {own?.content}
        <div className="flex flex-wrap gap-x-4 gap-y-1">
          <Button href="#modules/CP-1" color="link-gray" size="sm" className={LINK}>
            Capital structure ladder on Financial foundation
          </Button>
          <Button href="#modules/CP-5" color="link-gray" size="sm" className={LINK}>
            Map: support and contradiction
          </Button>
        </div>
      </div>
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
  { id: "structure", size: "chart", label: "Structure", title: "Structure", read: structure },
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
