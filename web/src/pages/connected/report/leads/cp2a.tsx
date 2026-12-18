import { breakPointView, BreakPointsTile } from "../BreakPoints";
import { downsideView, DownsideTile } from "../Downside";
import { downsideReferences } from "../downsideReferences";
import {
  classifySections,
  readParagraph,
  type OutputEntry,
  type Table,
} from "../../publishedReport";
import { plainText } from "../../richText";
import { edgeMap } from "../../visuals/EdgeMap";
import { statedGapLabel } from "../moduleRecordsModel";
import { Bento } from "../overview/Tile";
import { PublishedSource } from "../PublishedTrace";
import { withDraws } from "./draws";
import { CompactGap, edgeTable, LeadFigure, LeadGap, RowsNotDrawn, Trace } from "./parts";
import {
  CELL_IN_EVIDENCE,
  drawsNothing,
  leadHref,
  mapOf,
  readerCell,
  registerCandidates,
  type MapRead,
} from "./read";
import { slotSections } from "./foundation/financialSlots";
import type { LeadProps, ModuleSlot } from "./types";

const LADDER = "EBITDA break points";
const SCENARIOS = "Downside scenarios";
const FLOW = "Stress flow";
const LANE = "Stress paths";
const ASSUMPTIONS = "Scenario assumptions";
const UNREADABLE = "This page could not read the scenario assumptions.";

/** Find the handoff address even when the page could not bind the old register's shape. */
function registerLine({ source, tables }: ReturnType<typeof registerCandidates>) {
  return source === "heading" || tables.length === 1 ? tables[0]?.line : undefined;
}

function scenarioGapAt(line: number, text: string) {
  const statement = plainText(text).trim();
  const label =
    statedGapLabel(statement) ??
    /^(?:\[insufficient information\]|insufficient\b)/iu.exec(statement)?.[0];
  if (!label) return undefined;
  const display = readerCell(statement);
  return { line, reason: display === CELL_IN_EVIDENCE ? label : display, statement };
}

/** The source of a separately written case gap or parser fault, before looking at stressed results. */
function scenarioIssue(entry: OutputEntry, register: Table | undefined) {
  for (const { role, section } of classifySections(entry.sections)) {
    if (role === "hidden" || !/^[*`]*T2DS\.1(?![\w.])/iu.test(section.heading.trim())) continue;
    for (const block of section.blocks) {
      if (block.type === "tableError")
        return { line: block.line, reason: UNREADABLE, statement: block.message };
      if (block.type !== "text") continue;
      const issue = scenarioGapAt(block.line, readParagraph(block.text).body);
      if (issue) return issue;
    }
  }
  for (const { line, cells } of register?.rows ?? []) {
    const issue = scenarioGapAt(line, cells.find((cell) => cell.trim()) ?? "");
    if (issue) return issue;
  }
  return undefined;
}

function scenarioSlot(props: LeadProps) {
  const { entry } = props;
  const data = downsideView(entry);
  const href = leadHref(props);
  const results = registerCandidates(entry, "T2DS.4");
  const assumptions = registerCandidates(entry, "T2DS.1");
  const assumptionLine = data?.registerLine ?? registerLine(assumptions);
  const line = data?.matrix.line ?? registerLine(results);
  const fallbackLine = line ?? assumptionLine;
  const issue = data?.control
    ? undefined
    : scenarioIssue(entry, assumptions.tables.length === 1 ? assumptions.tables[0] : undefined);
  const scenarioTrace = issue && (
    <PublishedSource
      href={href(issue.line)}
      name={ASSUMPTIONS}
      linkLabel={`Source for ${ASSUMPTIONS}`}
      context={{ heading: ASSUMPTIONS, statement: issue.statement, details: [] }}
    >
      View source
    </PublishedSource>
  );
  return {
    supplied: Boolean(issue || assumptions.tables.length || results.tables.length || data),
    presentation: "tile" as const,
    sectionLines: slotSections(entry, [line, assumptionLine, issue?.line]),
    indicator: data?.control ? undefined : ("gap" as const),
    content: data ? (
      <DownsideTile
        data={data}
        href={href}
        span={12}
        levels={downsideReferences(entry)}
        caseGap={
          issue && (
            <div data-trace-item className="flex min-w-0 flex-wrap items-center gap-2">
              <CompactGap>{issue.reason}</CompactGap>
              {scenarioTrace}
            </div>
          )
        }
      />
    ) : (
      <LeadGap
        span={12}
        label={SCENARIOS}
        title={SCENARIOS}
        reason={issue?.reason ?? "This page could not read the stressed metrics by scenario."}
        trace={
          scenarioTrace ??
          (fallbackLine === undefined ? undefined : (
            <Trace href={href(fallbackLine)} name={SCENARIOS} />
          ))
        }
      />
    ),
  };
}

function breaksSlot(props: LeadProps) {
  const { entry } = props;
  const data = breakPointView(entry);
  const href = leadHref(props);
  const line = data?.table.line ?? registerLine(registerCandidates(entry, "T2DS.6"));
  return {
    presentation: "tile" as const,
    sectionLines: slotSections(entry, [line]),
    indicator: data ? undefined : ("gap" as const),
    content: data ? (
      <BreakPointsTile data={data} href={href} span={12} />
    ) : (
      <LeadGap
        span={12}
        label={LADDER}
        title={LADDER}
        reason="This page could not read the break points."
        trace={line === undefined ? undefined : <Trace href={href(line)} name={LADDER} />}
      />
    ),
  };
}

function StressFlow({
  map,
  href,
}: {
  map: Extract<MapRead, { state: "ready" }>;
  href: (line: number) => string;
}) {
  const graph = edgeMap(
    {
      line: map.line,
      headers: ["From", "Relationship", "Edge type", "To", "Evidence"],
      rows: map.edges.map(({ from, relationship, type, to }) => [from, relationship, type, to, ""]),
      evidenceInDrawer: true,
    },
    { compactKey: true },
  );
  return (
    <LeadFigure
      span={12}
      label={FLOW}
      title={FLOW}
      trace={<Trace href={href(map.line)} name={FLOW} />}
      figure={
        // One neutral lane: no column or edge word of a stress map states a side (D202).
        <section aria-label={LANE} className="grid min-w-0 gap-2">
          <h4 className="text-small font-medium text-text-primary">{LANE}</h4>
          {graph}
          <RowsNotDrawn label={FLOW} gaps={map.gaps} href={href} />
        </section>
      }
      table={edgeTable(map.edges, href)}
    />
  );
}

function flowSlot(props: LeadProps) {
  const map = mapOf(props.entry, "stress scenario");
  if (map.state === "absent") return null;
  const href = leadHref(props);
  return {
    presentation: "tile" as const,
    sectionLines: slotSections(props.entry, [map.line]),
    indicator: map.state === "gap" || map.gaps.length ? ("gap" as const) : undefined,
    content:
      map.state === "ready" ? (
        <StressFlow map={map} href={href} />
      ) : (
        <LeadGap
          span={12}
          label={FLOW}
          title={FLOW}
          reason={map.reason}
          trace={map.line === undefined ? undefined : <Trace href={href(map.line)} name={FLOW} />}
        />
      ),
  };
}

const slots: readonly ModuleSlot[] = [
  {
    id: "scenarios",
    size: "table",
    title: SCENARIOS,
    label: "Scenarios",
    read: (props) => {
      const scenario = scenarioSlot(props);
      return scenario.supplied ? scenario : null;
    },
  },
  { id: "breakpoints", size: "table", title: LADDER, label: "Break points", read: breaksSlot },
  { id: "stress-flow", size: "table", title: FLOW, label: FLOW, read: flowSlot },
];

/** CP-2A keeps the same scenario, break-point and stress-flow surfaces for each run. */
export const DownsideLead = withDraws(
  function DownsideLead(props: LeadProps) {
    if (drawsNothing(props.entry)) return null;
    return (
      <Bento>
        {scenarioSlot(props).content}
        {breaksSlot(props).content}
        {flowSlot(props)?.content}
      </Bento>
    );
  },
  ["figures", "maps"],
);

DownsideLead.slots = slots.map((slot) => ({
  ...slot,
  read: (props) => (drawsNothing(props.entry) ? null : slot.read(props)),
}));
