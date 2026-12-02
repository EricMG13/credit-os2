import { LocalTrace } from "@/pages/library/parts/TraceDrawer";
import { localTrace } from "@/pages/library/parts/TraceParts";
import { MetricTile } from "@/components/kit/MetricTile";
import { deltaBadgeProps } from "@/components/metric/deltaBadgeProps";
import { basisTag } from "@/utils/basisTag";
import { temperatureMark } from "@/utils/creditColour";
import { displayNumber } from "@/utils/displayNumber";
import { periodLabel } from "@/utils/periodLabel";
import { moneyCode } from "@/utils/moneyNotation";
import { evidencePath, type OutputEntry } from "../../../publishedReport";
import { periodPlace, latestReported } from "../../../reportView";
import { changeText, tone } from "../../../signal";
import { PublishedSource } from "../../PublishedTrace";
import { changeBetween } from "../kit/changes";
import { columnOf, tableUnder } from "../kit/tables";
import { readCell } from "../kit/numbers";
import type { LeadProps } from "../types";

const NET = {
  field: "net leverage",
  label: "Net leverage",
  chart: "Chart data: leverage",
  column: "Net debt / EBITDA",
  temperature: "netLeverage",
  change: "net_leverage",
} as const;

const FIELDS = [
  {
    field: "gross leverage",
    label: "Total leverage",
    chart: "Chart data: leverage",
    column: "Total debt / EBITDA",
    temperature: "grossLeverage",
    change: "leverage",
  },
  NET,
  {
    field: "interest cover",
    label: "Interest cover",
    chart: "Chart data: interest cover",
    column: "EBITDA / cash interest",
    temperature: "interestCover",
    change: "interestCover",
  },
  {
    field: "cash",
    label: "Cash",
    chart: "Chart data: liquidity",
    column: "Cash",
    temperature: null,
    change: "cash",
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

function gaugePair(entry: OutputEntry, field: (typeof FIELDS)[number]) {
  const typed = points(entry, field, true);
  const found = latestReported(typed.length ? typed : points(entry, field, false), (point) =>
    periodPlace(point.period),
  );
  if (!found) return undefined;
  const at = found.ordered.indexOf(found.latest);
  return { latest: found.latest, prior: found.ordered[at - 1] };
}

const gaugePoint = (entry: OutputEntry, field: (typeof FIELDS)[number]) =>
  gaugePair(entry, field)?.latest;

type Point = NonNullable<ReturnType<typeof gaugePoint>>;

/** A written figure as read: a ratio may carry its "x". */
const readFigure = (written: string, ratio: boolean) =>
  readCell(
    ratio && /^[-−]?[\d,.]+\s*x$/iu.test(written.trim())
      ? written.trim().replace(/\s*x$/iu, "")
      : written,
  );

/** The change badge: one year earlier on the same written basis and unit, else none (missing is never zero). */
function gaugeChange(latest: Point, prior: Point | undefined, key: string, ratio: boolean) {
  if (!prior || latest.basis.trim() !== prior.basis.trim()) return null;
  const [now, then] = [readFigure(latest.written, ratio), readFigure(prior.written, ratio)];
  if (now.kind !== "number" || then.kind !== "number") return null;
  const change = changeBetween(
    { period: prior.period, cell: then, unit: prior.unit },
    { period: latest.period, cell: now, unit: latest.unit },
  );
  if (change?.reading.kind !== "number" || change.sign === null) return null;
  const text = changeText(change.text, latest.unit, {
    priorPeriod: prior.period,
    currentPeriod: latest.period,
    priorValue: then.text,
  });
  if (text === null) return null;
  return deltaBadgeProps({
    text,
    sign: change.sign,
    tone: tone(key, change.text, now.text, then.text),
  });
}

/** The same written net-leverage field used in Financial foundation's gauge. */
export const foundationNetPoint = (entry: OutputEntry) => gaugePoint(entry, NET);

export function foundationGauges(lead: LeadProps) {
  const selected = FIELDS.map((field) => {
    const pair = gaugePair(lead.entry, field);
    return { field, latest: pair?.latest, prior: pair?.prior };
  });
  const sectionLines = lead.entry.sections.flatMap((section) =>
    section.blocks.some((block) => selected.some(({ latest }) => latest?.tableLine === block.line))
      ? [section.line]
      : [],
  );
  return {
    sectionLines,
    content: (
      <div className="grid grid-cols-4 gap-(--bento-gap)">
        {selected.map(({ field, latest, prior }) => {
          const { label, temperature } = field;
          const href = evidencePath(lead.run.folder, lead.entry, latest?.line);
          const ratio = (latest?.unit.trim() ?? "").toLowerCase() === "x";
          const written = latest?.written ?? "";
          const reading = readFigure(written, ratio);
          const unitMatches = temperature ? ratio : Boolean(moneyCode(latest?.unit.trim() ?? ""));
          const place = reading.kind === "number" && unitMatches ? reading.text : null;
          const absent = reading.kind === "gap" ? reading.text : "not in this run";
          return (
            <MetricTile
              key={label}
              label={label}
              value={place === null ? null : displayNumber(place, latest?.unit)}
              period={latest ? periodLabel(latest.period) : ""}
              basis={(latest && basisTag(latest.basis)) || null}
              delta={
                latest && place !== null ? gaugeChange(latest, prior, field.change, ratio) : null
              }
              temperature={temperature && ratio ? temperatureMark(temperature, place) : null}
              source={
                latest ? (
                  <PublishedSource
                    href={href}
                    name={label}
                    context={{
                      heading: label,
                      statement: "",
                      details: [],
                      notes: {
                        recorded: [
                          { label: "Period", value: latest.period },
                          { label: "Written figure", value: latest.written },
                          { label: "Unit", value: latest.unit },
                        ].filter(({ value }) => value !== ""),
                        basis: latest.basis ? [latest.basis] : [],
                        gaps: place === null ? [absent] : [],
                      },
                    }}
                  >
                    Source
                  </PublishedSource>
                ) : (
                  <LocalTrace trace={localTrace(label, { gaps: [absent] })} evidenceHref={href} />
                )
              }
            />
          );
        })}
      </div>
    ),
    indicator: selected.some(({ latest }) => latest) ? undefined : ("gap" as const),
  };
}
