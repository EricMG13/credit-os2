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
import { entityChain, type EntityLink, type SkippedLink } from "./structureCardData";
import { saidText, type Said } from "./validationData";
import { Button } from "@/components/base/buttons/button";
import { MissingMark, MissingValue } from "@/components/gap/MissingValue";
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

/** Each distinct connector word (case-insensitive, sorted) keeps one pastel role. */
function connectorRoles(links: readonly EntityLink[]) {
  const words = [...new Set(links.map(({ word }) => word.toLowerCase()))].sort((a, b) =>
    a.localeCompare(b, "en"),
  );
  return new Map(
    words.map((word, at) => [word, CONNECTOR_ROLES[at % CONNECTOR_ROLES.length] ?? "blue"]),
  );
}

/** An entity the map states, or a dash with the gap icon and the module's reason where it does not. */
function Part({
  text,
  reason,
  href,
}: {
  text: string | null;
  reason: string;
  href: string | undefined;
}) {
  return text === null ? (
    <MissingValue subject={`Entity link: ${reason}`} reason={reason} evidenceHref={href} />
  ) : (
    <span className="text-body font-medium text-text-primary">{text}</span>
  );
}

/**
 * The row's Relationship as written. A gap or empty cell is a dash: the row's own Trace is its one
 * source control, and the written words (status word and reason) stay in the screen-reader text.
 */
function Relationship({ value }: { value: Said }) {
  if (value.kind === "gap" || value.kind === "empty")
    return (
      <span className="inline-flex min-w-0 items-center gap-1 text-text-tertiary tabular-nums">
        <MissingMark />
        <span className="sr-only">{value.kind === "gap" ? saidText(value) : "not stated"}</span>
      </span>
    );
  return <span className="text-small text-text-small-strong">{saidText(value)}</span>;
}

const JOIN = <span aria-hidden="true" className="h-px w-4 bg-border-hairline" />;

function EntityChain({
  links,
  skipped,
  href,
}: {
  links: readonly EntityLink[];
  skipped: readonly SkippedLink[];
  href: (line: number) => string;
}) {
  const roles = connectorRoles(links);
  const connector = (word: string) => (
    <StatusChip role={roles.get(word.toLowerCase()) ?? "blue"}>{word}</StatusChip>
  );
  return (
    <ol aria-label="Entity chain" className="grid min-w-0 gap-2">
      {links.map(({ from, to, word, relationship, line }) => (
        <li
          key={`${String(line)}-${from}-${word}-${to}`}
          className="flex flex-wrap items-center gap-2"
        >
          <Part text={from} reason="" href={undefined} />
          {JOIN}
          {connector(word)}
          {JOIN}
          <Part text={to} reason="" href={undefined} />
          <Relationship value={relationship} />
          <Trace href={href(line)} name="Entity link" />
        </li>
      ))}
      {skipped.map(({ from, to, word, relationship, reason, line }) => (
        <li key={`skipped-${String(line)}`} className="flex flex-wrap items-center gap-2">
          <Part text={from} reason={reason} href={href(line)} />
          {JOIN}
          {word === null ? <Part text={null} reason={reason} href={href(line)} /> : connector(word)}
          {JOIN}
          <Part text={to} reason={reason} href={href(line)} />
          <Relationship value={relationship} />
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
  const href = leadHref(lead);
  const drawn = [...(chain?.links ?? []), ...(chain?.skipped ?? [])];
  const mapLines = slotSections(
    entry,
    drawn.map(({ line }) => line),
  );
  const ownLines = own
    ? entry.sections.flatMap(({ line, heading }) => (heading === "Capital structure" ? [line] : []))
    : [];
  const gapped = drawn.some(({ relationship }) => ["gap", "empty"].includes(relationship.kind));
  return {
    sectionLines: [...new Set([...mapLines, ...ownLines])],
    indicator: chain?.skipped.length || gapped ? "gap" : undefined,
    content: (
      <div className="grid min-w-0 gap-4">
        {chain && <EntityChain links={chain.links} skipped={chain.skipped} href={href} />}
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
