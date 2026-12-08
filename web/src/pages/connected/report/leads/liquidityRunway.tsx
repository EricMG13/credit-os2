import { MissingValue } from "@/components/gap/MissingValue";
import { periodLabel } from "@/utils/periodLabel";
import type { OutputEntry, Table } from "../../publishedReport";
import { ChartGap, writtenTable } from "./written";
import { slotSections } from "./foundation/financialSlots";
import { displayNumber, readCell } from "./kit/numbers";
import { slotPassages } from "./kit/slotContent";
import { tableUnder } from "./kit/tables";
import { statedGap, TableRegion, Trace } from "./parts";
import {
  CELL_IN_EVIDENCE,
  chartOf,
  uniqueColumnOf,
  leadHref,
  readerCell,
  registerTable,
  WITHHELD,
} from "./read";
import type { LeadProps, ModuleSlotContent } from "./types";

export const RUNWAY = "Cash runway";

function namedRow(table: Table, id: string, name: string) {
  const at = uniqueColumnOf(table, id);
  return table.rows.filter(({ cells }) => cells[at]?.trim().toLowerCase() === name);
}

function runwayReading(entry: OutputEntry) {
  const coverage = tableUnder(entry, "Coverage data");
  const typed = coverage ? namedRow(coverage, "Field", "runway in months") : [];
  const fromCoverage = typed.length > 0;
  const table = fromCoverage ? coverage : registerTable(entry, "T2E.6", ["Calculation", "Result"]);
  if (!table) return null;
  const chosen = fromCoverage ? typed : namedRow(table, "Calculation", "months to empty");
  const [row] = chosen;
  if (!row) return null;
  if (chosen.length !== 1) return { line: table.line, gap: "More than one cash runway is stated." };
  const cell = (name: string) => row.cells[uniqueColumnOf(table, name)]?.trim() ?? "";
  const written = cell(fromCoverage ? "Value" : "Result");
  const unit = fromCoverage ? cell("Unit") : "months";
  const reading = readCell(written);
  if (reading.kind !== "number" || reading.value < 0 || !/^months?$/i.test(unit))
    return {
      line: row.line,
      gap: readerCell(statedGap(written)?.reason ?? "No comparable cash runway is stated."),
    };
  const basis = readerCell(
    fromCoverage ? cell("Basis") : cell("Cash-Burn Basis").replace(/^T2E\.5\s+/i, ""),
  );
  const period = readerCell(periodLabel(cell("Period")));
  return {
    line: row.line,
    amount: displayNumber(written, reading.value === 1 ? "month" : "months"),
    basis: basis === CELL_IN_EVIDENCE ? "" : basis,
    period: period === CELL_IN_EVIDENCE ? "" : period,
  };
}

export function runwaySlot(lead: LeadProps): ModuleSlotContent | null {
  const { entry } = lead;
  const href = leadHref(lead);
  const reading = runwayReading(entry);
  if (reading)
    return {
      // The shared Coverage and register tables retain their other fields under Records.
      sectionLines: [],
      indicator: reading.gap ? "gap" : undefined,
      content: reading.gap ? (
        <div className="flex min-w-0 flex-col items-start gap-1.5">
          <MissingValue subject={RUNWAY} reason={reading.gap} evidenceHref={href(reading.line)} />
          <p className="text-small wrap-anywhere text-text-secondary">{reading.gap}</p>
        </div>
      ) : (
        <div className="flex min-w-0 items-start justify-between gap-2">
          <div className="min-w-0">
            <p className="font-display text-h4 font-medium tabular-nums">{reading.amount}</p>
            {reading.period && <p className="text-small text-text-secondary">{reading.period}</p>}
            {reading.basis && <p className="mt-2 text-body text-text-secondary">{reading.basis}</p>}
          </div>
          <Trace href={href(reading.line)} name={RUNWAY} />
        </div>
      ),
    };
  const chart = chartOf(entry, RUNWAY);
  if (chart.state === "absent") return slotPassages(lead, ["chart data: cash runway"]);
  const table = chart.state === "ready" ? writtenTable(chart.table, href) : undefined;
  return {
    sectionLines: slotSections(entry, [chart.state === "gap" ? undefined : chart.table.line]),
    indicator: table ? undefined : "gap",
    presentation: table ? undefined : "tile",
    content: table ? (
      <TableRegion label="Stated cash runway" table={table} />
    ) : (
      <ChartGap
        chart={chart}
        span={12}
        label={RUNWAY}
        title={RUNWAY}
        href={href}
        absent={WITHHELD}
      />
    ),
  };
}
