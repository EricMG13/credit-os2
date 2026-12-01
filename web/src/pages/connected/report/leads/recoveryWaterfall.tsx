import { useState } from "react";
import { Segmented } from "@/components/kit/Segmented";
import { displayNumber } from "@/utils/displayNumber";
import { exactDifference, readDecimal } from "@/utils/decimalText";
import { moneyCode } from "@/utils/moneyNotation";
import { unitLabel, type OutputEntry } from "../../publishedReport";
import { ticks } from "../../visuals/visualData";
import { BridgeLegend } from "./bridge";
import { readCell } from "./kit/numbers";
import { BarRow, CompactGap, LeadFigure, Trace } from "./parts";
import { CELL_IN_EVIDENCE, readerCell, registerTable, uniqueColumnOf } from "./read";
import { sourceOf, writtenTable } from "./written";

const TITLE = "Value allocation";
const FIELDS = [
  "scenario",
  "entity",
  "available value",
  "priority claim",
  "allocation",
  "residual",
  "currency and scale",
];
const keyOf = (text: string) => text.trim().replace(/\s+/g, " ").toLowerCase();
const absent = /^(?:not (?:supplied|assessed|activated|applicable|established|calculable)|[–—-]$)/i;
const scopedCase = (word: string) => word && word !== CELL_IN_EVIDENCE && !absent.test(word);

function writtenClaims(text: string) {
  const split = /^(.+?):\s+([\d,]+(?:\.\d+)?)$/.exec(text);
  return readerCell(split?.[1] ?? text);
}

function sameAmount(a: string, b: string) {
  return readDecimal(exactDifference(a, b) ?? "")?.n === 0n;
}

function currency(unit: string) {
  const code = moneyCode(unit);
  return code === "US$" ? "USD" : code;
}

function preservedUnits(unit: string) {
  return unit.replace(/^([A-Z]{3}) m$/, "$1m");
}

function namedFulcrums(entry: OutputEntry) {
  const table = registerTable(entry, "T4E.6", ["scenario/EV range", "fulcrum class/range"]);
  if (!table) return [];
  const scope = uniqueColumnOf(table, "scenario/EV range");
  const mark = uniqueColumnOf(table, "fulcrum class/range");
  if (scope < 0 || mark < 0) return [];
  return table.rows.map(({ line, cells }) => ({
    line,
    scenario: readerCell(cells[scope] ?? ""),
    name: readerCell(cells[mark] ?? ""),
  }));
}

type FlowRow = {
  line: number;
  written: string[];
  scenario: string;
  name: string;
  pool: string;
  unit: string;
  available: string;
  allocation: string;
  residual: string;
};

function geometry(rows: FlowRow[]) {
  const first = rows[0];
  const code = currency(first?.unit ?? "");
  if (!first || !code || !scopedCase(first.pool)) return null;
  const values = [];
  for (const [at, row] of rows.entries()) {
    if (
      currency(row.unit) !== code ||
      keyOf(row.pool) !== keyOf(first.pool) ||
      !scopedCase(row.name)
    )
      return null;
    const available = readCell(row.available);
    const allocation = readCell(row.allocation);
    const residual = readCell(row.residual);
    if (
      available.kind !== "number" ||
      allocation.kind !== "number" ||
      residual.kind !== "number" ||
      available.value < 0 ||
      allocation.value < 0 ||
      residual.value < 0 ||
      !sameAmount(exactDifference(available.text, allocation.text) ?? "", residual.text) ||
      (at > 0 && !sameAmount(available.text, rows[at - 1]?.residual ?? ""))
    )
      return null;
    values.push({ line: row.line, name: row.name, available, allocation, residual });
  }
  return { unit: first.unit, values };
}

/** Read the published class allocations directly. The register owns the case and row identity. */
export function recoveryWaterfall(entry: OutputEntry) {
  const table = registerTable(entry, "T4E.5", FIELDS);
  if (!table) return null;
  const columns = FIELDS.map((header) => uniqueColumnOf(table, header));
  if (columns.some((column) => column < 0)) return null;
  const fulcrums = namedFulcrums(entry);
  const cases = new Map<string, FlowRow[]>();
  for (const row of table.rows) {
    const [
      scenario = "",
      pool = "",
      available = "",
      claim = "",
      allocation = "",
      residual = "",
      unit = "",
    ] = columns.map((column) => row.cells[column]?.trim() ?? "");
    const label = readerCell(scenario);
    if (!scopedCase(label)) continue;
    const caseKey = keyOf(scenario);
    const rows = cases.get(caseKey) ?? [];
    rows.push({
      line: row.line,
      written: row.cells,
      scenario: label,
      name: writtenClaims(claim),
      pool,
      available,
      allocation,
      residual,
      unit: preservedUnits(unit),
    });
    cases.set(caseKey, rows);
  }
  if (!cases.size) return null;
  const published = sourceOf(table);
  return {
    line: table.line,
    fulcrumLines: fulcrums.map(({ line }) => line),
    cases: [...cases.entries()].map(([key, rows]) => {
      const chart = geometry(rows);
      const candidates = fulcrums.filter(({ scenario }) => keyOf(scenario) === key);
      const [stated] = candidates;
      const marked =
        candidates.length === 1 &&
        stated &&
        scopedCase(stated.name) &&
        rows.filter(({ name }) => keyOf(name) === keyOf(stated.name)).length === 1
          ? stated
          : null;
      return {
        key,
        name: rows[0]?.scenario ?? "",
        chart,
        marked,
        table: {
          ...published,
          rows: rows.map(({ written }) => written),
          rowLines: rows.map(({ line }) => line),
        },
      };
    }),
  };
}

type Case = NonNullable<ReturnType<typeof recoveryWaterfall>>["cases"][number];
type Href = (line?: number) => string;

function ClassWaterfall({
  chart,
  marked,
  href,
}: {
  chart: NonNullable<Case["chart"]>;
  marked: Case["marked"];
  href: Href;
}) {
  const first = chart.values[0];
  const last = chart.values.at(-1);
  if (!first || !last) return null;
  const unit = chart.unit;
  const scale = ticks(chart.values.map(({ available }) => available.value));
  const ceiling = scale.at(-1)?.value || 1;
  const amount = (text: string) => displayNumber(text, unit);
  return (
    <div className="grid min-w-0 gap-3">
      <p className="flex flex-wrap items-center justify-between gap-2 text-small text-text-secondary">
        <span>
          Opening value{" "}
          <strong className="text-text-primary">{amount(first.available.text)}</strong>
        </span>
        {marked && (
          <span className="flex min-w-0 items-center gap-1 text-text-link">
            <span className="wrap-anywhere">Fulcrum · {marked.name}</span>
            <Trace href={href(marked.line)} name="fulcrum" />
          </span>
        )}
      </p>
      <BarRow end={first.available.value / ceiling} tone="level" />
      <ol aria-label="Class waterfall" className="min-w-0">
        {chart.values.map((row, at) => {
          const isFulcrum = marked && keyOf(row.name) === keyOf(marked.name);
          return (
            <li
              key={row.line}
              data-fulcrum={isFulcrum ? "" : undefined}
              className="grid min-w-0 gap-1.5 border-t border-border-hairline py-2"
            >
              <div className="flex min-w-0 items-center justify-between gap-2">
                <span className="flex min-w-0 flex-wrap items-baseline gap-x-2">
                  <span className="text-small font-medium wrap-anywhere text-text-primary">
                    {row.name}
                  </span>
                  {isFulcrum && (
                    <span className="rounded-ds-xs border border-chart-1/30 px-1.5 py-0.5 text-caption text-text-link">
                      Fulcrum
                    </span>
                  )}
                </span>
                <Trace href={href(row.line)} name={row.name} />
              </div>
              <BarRow
                start={row.residual.value / ceiling}
                end={row.available.value / ceiling}
                tone={row.allocation.value === 0 ? "flat" : "uses"}
                bar={{ "data-bar": row.allocation.text }}
              />
              <p className="flex flex-wrap gap-x-3 gap-y-1 text-caption text-text-secondary">
                <span>
                  Allocated{" "}
                  <strong className="text-text-primary">{amount(row.allocation.text)}</strong>
                </span>
                {at + 1 < chart.values.length && (
                  <span>
                    Residual{" "}
                    <strong className="text-text-primary">{amount(row.residual.text)}</strong>
                  </span>
                )}
              </p>
            </li>
          );
        })}
      </ol>
      <p className="text-small text-text-secondary">
        Closing residual <strong className="text-text-primary">{amount(last.residual.text)}</strong>
      </p>
      <BarRow end={last.residual.value / ceiling} tone="level" />
      <div
        aria-hidden="true"
        className="flex justify-between font-mono text-caption text-text-tertiary"
      >
        <span>{amount("0")}</span>
        <span>{amount(String(ceiling))}</span>
      </div>
    </div>
  );
}

export function AllocationCases({
  input,
  href,
}: {
  input: NonNullable<ReturnType<typeof recoveryWaterfall>>;
  href: Href;
}) {
  const [chosen, choose] = useState(input.cases[0]?.key ?? "");
  const active = input.cases.find(({ key }) => key === chosen) ?? input.cases[0];
  if (!active) return null;
  const chart = active.chart;
  const caption = [input.cases.length === 1 ? active.name : "", chart ? unitLabel(chart.unit) : ""]
    .filter(Boolean)
    .join(" · ");
  return (
    <LeadFigure
      span={12}
      label={TITLE}
      title={TITLE}
      basis={caption || undefined}
      controls={
        input.cases.length > 1 ? (
          <Segmented
            label="Scenario"
            current={active.key}
            onSelect={choose}
            segments={input.cases.map(({ key, name }) => ({ key, label: name }))}
          />
        ) : undefined
      }
      legend={chart ? <BridgeLegend fall="Allocated" rises={false} /> : undefined}
      trace={<Trace href={href(input.line)} name={TITLE} />}
      table={writtenTable(active.table, href)}
      figure={
        chart ? (
          <ClassWaterfall chart={chart} marked={active.marked} href={href} />
        ) : (
          <CompactGap>
            The written rows do not establish a single reconciled waterfall for this scenario.
          </CompactGap>
        )
      }
    />
  );
}
