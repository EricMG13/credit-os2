import { unitLabel } from "../../publishedReport";
import { Bridge, BridgeLegend, bridgeOf, stepTable, type Step } from "./bridge";
import { withDraws } from "./draws";
import { rowBasis } from "./written";
import { slotSections } from "./foundation/financialSlots";
import { datedSlot, slotPassages } from "./kit/slotContent";
import { RUNWAY, runwaySlot } from "./liquidityRunway";
import { CompactGap, LeadFigure, LeadGap, Trace, type LeadTable } from "./parts";
import { chartOf, leadHref, drawsNothing } from "./read";
import type { LeadProps, ModuleSlot, ModuleSlotContent } from "./types";

const TITLE = "Liquidity bridge";

/** The bridge's table view: each step's amount as written, then its own unit and basis cells. */
function bridgeTable(
  steps: readonly Step[],
  basis: ReturnType<typeof rowBasis>,
  href: (line?: number) => string,
): LeadTable | undefined {
  const table = stepTable(steps, href);
  return (
    table && {
      ...table,
      head: [...table.head, ...basis.head],
      rows: table.rows.map((row, at) => ({ ...row, cells: [...row.cells, ...basis.cells(at)] })),
    }
  );
}

function LiquidityBridge({
  read,
  href,
}: {
  read: NonNullable<ReturnType<typeof bridgeOf>>;
  href: ReturnType<typeof leadHref>;
}) {
  const { steps, unit, why, table } = read;
  const basis = rowBasis(table);
  return (
    <LeadFigure
      span={12}
      label={TITLE}
      title={TITLE}
      className="cs-lead-liquidity"
      basis={unit ? unitLabel(unit) : undefined}
      legend={!why && <BridgeLegend fall="Uses" rises />}
      trace={<Trace href={href(table.line)} name={TITLE} />}
      figure={
        why ? (
          <CompactGap>{why}</CompactGap>
        ) : (
          <Bridge
            steps={steps}
            unit={unit}
            label={`${TITLE} in ${unitLabel(unit)}: ${steps
              .map((step) => `${step.label} ${step.cell.text}`)
              .join(", ")}.`}
          />
        )
      }
      table={bridgeTable(steps, basis, href)}
      notes={basis.shared}
    />
  );
}

function bridgeSlot(lead: LeadProps): ModuleSlotContent | null {
  const chart = chartOf(lead.entry, TITLE);
  if (chart.state === "absent") return slotPassages(lead, ["chart data: liquidity bridge"]);
  const href = leadHref(lead);
  if (chart.state === "gap") {
    const line = lead.entry.output.chartGaps?.find((gap) => gap.title === TITLE)?.table;
    return {
      presentation: "tile",
      indicator: "gap",
      sectionLines: slotSections(lead.entry, [line]),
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
  const read = bridgeOf(chart);
  return read
    ? {
        presentation: "tile",
        indicator: read.why ? "gap" : undefined,
        sectionLines: slotSections(lead.entry, [read.table.line]),
        content: <LiquidityBridge read={read} href={href} />,
      }
    : null;
}

const slots: readonly ModuleSlot[] = [
  { id: "liquidity-bridge", size: "chart", title: TITLE, label: "Bridge", read: bridgeSlot },
  { id: "cash-runway", size: "chart", title: RUNWAY, label: "Runway", read: runwaySlot },
  {
    id: "funding-dates",
    size: "list",
    title: "Funding dates",
    label: "Funding dates",
    read: (lead) => datedSlot(lead, "Financing", "Funding dates"),
  },
  {
    id: "liquidity-view",
    size: "prose",
    title: "Liquidity view",
    label: "Liquidity view",
    read: (lead) =>
      slotPassages(lead, [
        "liquidity view",
        "liquidity and cash runway",
        "liquidity risk assessment",
      ]),
  },
  {
    id: "liquidity-findings",
    size: "prose",
    title: "Findings",
    label: "Findings",
    read: (lead) =>
      slotPassages(lead, ["key findings", "contrary evidence and what would change the view"]),
  },
];

export const LiquidityLead = withDraws(() => null, ["figures", "events"]);

LiquidityLead.slots = slots.map((slot) => ({
  ...slot,
  read: (lead) => (drawsNothing(lead.entry) ? null : slot.read(lead)),
}));
