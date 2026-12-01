import { LocalTrace } from "@/pages/library/parts/TraceDrawer";
import { localTrace } from "@/pages/library/parts/TraceParts";
import { CreditGaugeStrip } from "@/components/metric/CreditGaugeStrip";
import { basisTag } from "@/utils/basisTag";
import { creditTemperature } from "@/utils/creditColour";
import { displayNumber } from "@/utils/displayNumber";
import { periodLabel } from "@/utils/periodLabel";
import { moneyCode } from "@/utils/moneyNotation";
import { evidencePath, type OutputEntry } from "../../../publishedReport";
import { PublishedSource } from "../../PublishedTrace";
import { columnOf, latestReportedItem, tableUnder } from "../kit/tables";
import { readCell } from "../kit/numbers";
import type { LeadProps } from "../types";

const NET = {
  field: "net leverage",
  label: "Net leverage",
  chart: "Chart data: leverage",
  column: "Net debt / EBITDA",
  temperature: "netLeverage",
} as const;

const FIELDS = [
  {
    field: "gross leverage",
    label: "Gross leverage",
    chart: "Chart data: leverage",
    column: "Total debt / EBITDA",
    temperature: "grossLeverage",
  },
  NET,
  {
    field: "interest cover",
    label: "Interest cover",
    chart: "Chart data: interest cover",
    column: "EBITDA / cash interest",
    temperature: "interestCover",
  },
  {
    field: "cash",
    label: "Cash",
    chart: "Chart data: liquidity",
    column: "Cash",
    temperature: null,
  },
] as const;

function points(entry: OutputEntry, field: (typeof FIELDS)[number], typed: boolean) {
  const table = tableUnder(entry, typed ? "Coverage data" : field.chart);
  if (!table) return [];
  const period = columnOf(table, "Period");
  const value = columnOf(table, typed ? "Value" : field.column);
  const unit = columnOf(table, typed ? "Unit" : "Reporting unit");
  const basis = columnOf(table, typed ? "Basis" : "Basis and limitation");
  const key = columnOf(table, "Field");
  if (period < 0 || value < 0 || unit < 0 || (typed && key < 0)) return [];
  return table.rows
    .filter(({ cells }) => !typed || cells[key]?.trim().toLowerCase() === field.field)
    .map(({ cells, line }) => ({
      period: cells[period] ?? "",
      written: cells[value] ?? "",
      unit: cells[unit] ?? "",
      basis: cells[basis] ?? "",
      line,
      tableLine: table.line,
    }));
}

function gaugePoint(entry: OutputEntry, field: (typeof FIELDS)[number]) {
  const typed = points(entry, field, true);
  return latestReportedItem(
    typed.length ? typed : points(entry, field, false),
    (point) => point.period,
  );
}

/** The same written net-leverage field used in Financial foundation's gauge. */
export const foundationNetPoint = (entry: OutputEntry) => gaugePoint(entry, NET);

export function foundationGauges(lead: LeadProps) {
  const selected = FIELDS.map((field) => {
    const current = gaugePoint(lead.entry, field);
    if (!current) return { label: field.label };
    return { label: field.label, temperature: field.temperature, current };
  });
  const sectionLines = lead.entry.sections.flatMap((section) =>
    section.blocks.some((block) =>
      selected.some(({ current }) => current?.tableLine === block.line),
    )
      ? [section.line]
      : [],
  );
  return {
    sectionLines,
    content: (
      <CreditGaugeStrip
        gauges={selected.map(({ label, temperature, current }) => {
          const href = evidencePath(lead.run.folder, lead.entry, current?.line);
          const unit = current?.unit.trim() ?? "";
          const ratio = unit.toLowerCase() === "x";
          const written = current?.written ?? "";
          const reading = readCell(
            ratio && /^[-−]?[\d,.]+\s*x$/iu.test(written.trim())
              ? written.trim().replace(/\s*x$/iu, "")
              : written,
          );
          const unitMatches = temperature ? ratio : Boolean(moneyCode(unit));
          const place = reading.kind === "number" && unitMatches ? reading.text : null;
          const absent = reading.kind === "gap" ? reading.text : "not in this run";
          return {
            label,
            value: place === null ? null : displayNumber(place, current?.unit),
            detail: current
              ? [periodLabel(current.period), basisTag(current.basis)].filter(Boolean).join(" · ")
              : undefined,
            temperature: temperature && ratio ? creditTemperature(temperature, place) : "none",
            source: current ? (
              <PublishedSource
                href={href}
                name={label}
                context={{
                  heading: label,
                  statement: "",
                  details: [],
                  notes: {
                    recorded: [
                      { label: "Period", value: current.period },
                      { label: "Written figure", value: current.written },
                      { label: "Unit", value: current.unit },
                    ].filter(({ value }) => value !== ""),
                    basis: current.basis ? [current.basis] : [],
                    gaps: place === null ? [absent] : [],
                  },
                }}
              >
                Source
              </PublishedSource>
            ) : (
              <LocalTrace trace={localTrace(label, { gaps: [absent] })} evidenceHref={href} />
            ),
          };
        })}
      />
    ),
    indicator: selected.some(({ current }) => current) ? undefined : ("gap" as const),
  };
}
