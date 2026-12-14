import { LocalTrace } from "@/pages/library/parts/TraceDrawer";
import { localTrace } from "@/pages/library/parts/TraceParts";
import { displayNumber } from "@/utils/displayNumber";
import { readDecimal } from "@/utils/decimalText";
import { ticks } from "../../visuals/visualData";
import { Key } from "../overview/figureParts";
import { Bullets, leadTests, type LeadTest } from "./bullet";
import { withDraws } from "./draws";
import { slotSections } from "./foundation/financialSlots";
import { datedSlot, slotPassages } from "./kit/slotContent";
import { CompactGap, LeadFigure, LeadTile, statedGap, Trace } from "./parts";
import { RatingRegister, REGISTER } from "./ratingRegister";
import {
  CELL_IN_EVIDENCE,
  chartOf,
  drawsNothing,
  leadHref,
  readerCell,
  registerTable,
  WITHHELD,
} from "./read";
import type { LeadProps, ModuleSlot, ModuleSlotContent } from "./types";
import { writtenTable } from "./written";

const TRIGGERS = "Rating triggers";
type Trigger = { agency: string; test: LeadTest; line: number };

function compactTest(test: LeadTest): LeadTest {
  const unit = test.unit.trim();
  const formatted = (cell: LeadTest["current"]) => {
    if (cell.value === null) return { ...cell, text: "–" };
    if (!unit) return { ...cell, value: null };
    if (unit !== "x" && unit !== "%") return cell;
    const number = cell.text.replace(/(?:x|%)(?=\)?$)/i, "");
    if (!readDecimal(number)) return cell;
    return { ...cell, text: displayNumber(number, unit) };
  };
  return {
    ...test,
    unit,
    current: formatted(test.current),
    threshold: formatted(test.threshold),
    condition: "",
    unitGap: undefined,
    headroomGap: null,
  };
}

/** Every agency shares the same axis for a unit. Incomplete rows contribute no guessed values. */
function triggerAxes(triggers: readonly Trigger[]) {
  const units = new Map<string, number[]>();
  for (const { test } of triggers) {
    if (test.current.value === null || test.threshold.value === null) continue;
    const values = units.get(test.unit) ?? [];
    values.push(test.current.value, test.threshold.value);
    units.set(test.unit, values);
  }
  return new Map([...units].map(([unit, values]) => [unit, ticks(values)]));
}

type HeldChart = Extract<ReturnType<typeof chartOf>, { state: "ready" | "withheld" }>;

function TriggerLadder({ chart, href }: { chart: HeldChart; href: ReturnType<typeof leadHref> }) {
  const { table } = chart;
  const tests =
    chart.state === "ready" ? leadTests(table, { ...chart.descriptor, label: 1 }) : null;
  const triggers =
    tests?.map((test, at): Trigger => {
      const word = readerCell(table.rows[at]?.[0] ?? "");
      const agency =
        word && word !== CELL_IN_EVIDENCE && !statedGap(word) && !/^[–—-]$/.test(word)
          ? word
          : "Agency not stated";
      const read = compactTest(test);
      return {
        agency,
        test:
          agency === "Agency not stated"
            ? {
                ...read,
                current: { ...read.current, value: null },
                threshold: { ...read.threshold, value: null },
              }
            : read,
        line: table.rowLines?.[at] ?? table.line,
      };
    }) ?? [];
  const byAgency = new Map<string, Trigger[]>();
  for (const row of triggers) {
    const group = byAgency.get(row.agency) ?? [];
    group.push(row);
    byAgency.set(row.agency, group);
  }
  const axes = triggerAxes(triggers);
  return (
    <LeadFigure
      span={12}
      label={TRIGGERS}
      title={TRIGGERS}
      legend={
        axes.size > 0 && (
          <>
            <Key tone="primary">Current</Key>
            <span className="flex items-center gap-1.5 text-caption text-text-small-strong">
              <span aria-hidden="true" className="h-2.5 w-0.5 bg-text-primary" />
              Threshold
            </span>
          </>
        )
      }
      trace={<Trace href={href(table.line)} name={TRIGGERS} />}
      figure={
        byAgency.size > 0 ? (
          <div className="grid min-w-0 gap-4">
            {[...byAgency].map(([agency, own]) => (
              <div
                key={agency}
                role="group"
                aria-label={agency}
                className="grid min-w-0 gap-3 border-t border-border-hairline pt-4"
              >
                <h4 className="text-h4 font-medium text-text-primary">{agency}</h4>
                <Bullets
                  label={`${agency} triggers`}
                  tests={own.map(({ test }) => test)}
                  href={(at) => href(own[at]?.line)}
                  axes={axes}
                />
              </div>
            ))}
          </div>
        ) : (
          <CompactGap>{WITHHELD}</CompactGap>
        )
      }
      table={writtenTable(table, href)}
    />
  );
}

function triggerSlot(lead: LeadProps): ModuleSlotContent | null {
  const chart = chartOf(lead.entry, TRIGGERS);
  if (chart.state === "absent") return slotPassages(lead, ["chart data: rating triggers"]);
  const href = leadHref(lead);
  if (chart.state === "gap") {
    const line = lead.entry.output.chartGaps?.find((gap) => gap.title === TRIGGERS)?.table;
    return {
      sectionLines: slotSections(lead.entry, [line]),
      indicator: "gap",
      presentation: "tile",
      content: (
        <LeadTile
          span={12}
          label={TRIGGERS}
          title={TRIGGERS}
          className="w-full self-start"
          trace={
            <LocalTrace
              trace={localTrace(TRIGGERS, { gaps: [chart.reason] })}
              evidenceHref={href(line)}
            />
          }
        >
          <CompactGap>Value not available</CompactGap>
        </LeadTile>
      ),
    };
  }
  return {
    presentation: "tile",
    sectionLines: slotSections(lead.entry, [chart.table.line]),
    indicator: chart.state === "withheld" ? "gap" : undefined,
    content: <TriggerLadder chart={chart} href={href} />,
  };
}

const slots: readonly ModuleSlot[] = [
  {
    id: "rating-register",
    size: "table",
    title: REGISTER,
    label: "Agency ratings",
    read: (lead) => {
      const table = registerTable(lead.entry, "T2R.1", ["agency", "rating", "outlook/watch"]);
      return table?.rows.length
        ? {
            presentation: "tile",
            sectionLines: slotSections(lead.entry, [table.line]),
            content: <RatingRegister table={table} href={leadHref(lead)} />,
          }
        : null;
    },
  },
  { id: "rating-triggers", size: "list", title: TRIGGERS, label: "Triggers", read: triggerSlot },
  {
    id: "rating-dates",
    size: "list",
    title: "Rating dates",
    label: "Rating dates",
    read: (lead) => datedSlot(lead, "Ratings", "Rating dates"),
  },
];

export const RatingsLead = withDraws(() => null, ["figures", "events"]);

RatingsLead.slots = slots.map((slot) => ({
  ...slot,
  read: (lead) => (drawsNothing(lead.entry) ? null : slot.read(lead)),
}));
