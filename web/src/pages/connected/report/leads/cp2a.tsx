import { breakPointView, BreakPointsTile } from "../BreakPoints";
import { downsideView, DownsideTile } from "../Downside";
import { downsideReferences } from "../downsideReferences";
import { FindingParagraph, findingBlocks, readFinding } from "../../ReportContent";
import { evidencePath, type OutputEntry } from "../../publishedReport";
import { traceKey } from "../../reportView";
import { edgeMap } from "../../visuals/EdgeMap";
import { Bento } from "../overview/Tile";
import { withDraws } from "./draws";
import { edgeTable, LeadFigure, LeadGap, Trace } from "./parts";
import { drawsNothing, leadHref, mapOf, readerCell, type MapRead } from "./read";
import { slotSections } from "./foundation/financialSlots";
import type { LeadProps, ModuleSlot } from "./types";

const LADDER = "EBITDA break points";
const SCENARIOS = "Downside scenarios";
const FLOW = "Stress flow";

/** Find the handoff address even when the page could not bind the old register's shape. */
function registerLine(entry: OutputEntry, id: string) {
  const opens = new RegExp(`^[*\`]*${id.replace(".", "\\.")}(?![\\w.])`, "i");
  return entry.sections
    .filter((section) => opens.test(section.heading.trim()))
    .flatMap(({ blocks }) => blocks)
    .find((block) => block.type === "table")?.line;
}

function scenarioSlot(props: LeadProps) {
  const { entry } = props;
  const data = downsideView(entry);
  const href = leadHref(props);
  const line = data?.matrix.line ?? registerLine(entry, "T2DS.4");
  return {
    presentation: "tile" as const,
    sectionLines: slotSections(entry, [line, data?.registerLine]),
    indicator: data?.control ? undefined : ("gap" as const),
    content: data ? (
      <DownsideTile data={data} href={href} span={12} levels={downsideReferences(entry)} />
    ) : (
      <LeadGap
        span={12}
        label={SCENARIOS}
        title={SCENARIOS}
        reason="This page could not read the stressed metrics by scenario."
        trace={line === undefined ? undefined : <Trace href={href(line)} name={SCENARIOS} />}
      />
    ),
  };
}

function breaksSlot(props: LeadProps) {
  const { entry } = props;
  const data = breakPointView(entry);
  const href = leadHref(props);
  const line = data?.table.line ?? registerLine(entry, "T2DS.6");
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
        <div className="grid min-w-0 gap-3">
          <section className="rounded-ds-md border border-info-edge bg-info-fill p-3">
            <h4 className="text-small font-medium text-pastel-blue-ink">Supports credit</h4>
            <p className="text-caption text-text-small-strong">
              No supporting paths in this stress map.
            </p>
          </section>
          <section className="grid min-w-0 gap-2 rounded-ds-md border border-error-edge p-3">
            <h4 className="text-small font-medium text-worse-mark">Pressures credit</h4>
            {graph}
          </section>
        </div>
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

function findingsSlot(props: LeadProps) {
  const { entry, run } = props;
  const sections = findingBlocks(entry.sections, entry).flatMap(({ heading, line, blocks }) => {
    if (
      !/^(?:Key findings|Against the view|What would change it|Contrary evidence and what would change the view|(?:Chart data|Events|Map): .+)$/iu.test(
        heading,
      )
    )
      return [];
    const prose = blocks.filter((block) => block.type === "text");
    return prose.length ? [{ heading, line, prose }] : [];
  });
  if (!sections.length) return null;
  return {
    sectionLines: sections.map(({ line }) => line),
    content: (
      <div className="grid gap-4">
        {sections.map(({ line, heading, prose }) => (
          <section key={line} className="grid min-w-0 gap-2">
            <h4 className="text-small font-medium text-text-primary">{readerCell(heading)}</h4>
            {prose.map((block) => (
              <FindingParagraph
                key={block.line}
                block={block}
                trace={traceKey(entry, block.line)}
                href={evidencePath(run.folder, entry, block.line)}
                pathway={run.pathway}
                disclosure={"lead" in readFinding(block.text) ? readerCell(heading) : undefined}
              />
            ))}
          </section>
        ))}
      </div>
    ),
  };
}

const slots: readonly ModuleSlot[] = [
  { id: "scenarios", size: "table", title: SCENARIOS, label: "Scenarios", read: scenarioSlot },
  { id: "breakpoints", size: "chart", title: LADDER, label: "Break points", read: breaksSlot },
  { id: "stress-flow", size: "chart", title: FLOW, label: FLOW, read: flowSlot },
  { id: "findings", size: "prose", title: "Findings", label: "Findings", read: findingsSlot },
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
