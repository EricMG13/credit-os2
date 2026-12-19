import { useState } from "react";
import { MissingMark } from "@/components/gap/MissingValue";
import { ScatterPlot, type ScatterPoint } from "@/components/chart/ScatterPlot";
import { DeltaBadge } from "@/components/kit/DeltaBadge";
import { displayNumber } from "@/utils/displayNumber";
import { periodLabel } from "@/utils/periodLabel";
import { cx } from "@/utils/cx";
import type { OutputEntry, Table } from "../../publishedReport";
import { namedRow, namedTable } from "../../reportView";
import { rangeTicks, ticks } from "../../visuals/visualData";
import { withoutInstrumentCode } from "../../drawnNames";
import { SecurityBasis } from "../Securities";
import { difference, readCell } from "./kit/numbers";
import { CompactGap, GapCell, LeadTile, Trace, statedGap } from "./parts";
import {
  percentFigure,
  readerCell,
  sectionParagraphs,
  uniqueColumnOf,
  withStatedUnit,
} from "./read";

const GROUPS = { Issuer: "Issuer reference", Peer: "Peers", Benchmark: "Benchmarks" } as const;
const IDENTITY_COLUMNS = ["Comparator", "Rank", "Moody's", "S&P", "Fitch"] as const;
const MARKET_COLUMNS = ["Mat", "Size", "YTM", "3Y DM", "Δ vs reference"] as const;
const REQUIRED = [
  ...IDENTITY_COLUMNS,
  ...MARKET_COLUMNS,
  "Kind",
  "Reference",
  "Size unit",
  "Quote date",
] as const;
const HEADING = "Descriptive peer and benchmark evidence";
const INSTRUMENTS = "Instrument data";
const ORIGIN = [
  "Instrument",
  "Period",
  "DM",
  "DM tenor",
  "Quote date",
  "Basis",
  "Maturity",
] as const;
const LEGACY = [
  "Comparator and exact row identity",
  "Terms and metric",
  "Observation basis",
  "J minus comparator",
  "Interpretation and limitation",
  "Source",
] as const;

type Kind = keyof typeof GROUPS;
type AgencyColumn = `Rating (${string})`;
type Column = (typeof IDENTITY_COLUMNS)[number] | (typeof MARKET_COLUMNS)[number] | AgencyColumn;
type Fields = Record<(typeof REQUIRED)[number] | "Source", string> &
  Partial<Record<AgencyColumn, string>>;
type Comparable = { line: number; fields: Fields };
type Scope = { name: string; issuer: Fields; rows: Comparable[]; originMatches: boolean };
type Comparison = {
  table: Table;
  notes: ReturnType<typeof sectionParagraphs>;
  gap: { line: number; reason: string } | null;
  scopes: Scope[];
  unbound: Comparable[];
  cutoff: number | null;
  agencies: AgencyColumn[];
  legacy: boolean;
};

function day(text: string): number | null {
  if (!/^\d{4}-\d\d-\d\d$/.test(text)) return null;
  const stamp = Date.parse(text);
  return Number.isFinite(stamp) && new Date(stamp).toISOString().startsWith(text) ? stamp : null;
}

const signed = (text: string) => text.replace(/^\+(?=\d)/, "");
const zero = (text: string) => /^-?0+(?:\.0+)?$/.test(text);
const MISSING =
  /^(?:[-–—]|n\/?a|n\.?a\.|none|unknown)$|^not (?:stated|supplied|available|applicable|assessed)\b/i;
const stated = (text: string) => Boolean(text) && !MISSING.test(text) && !statedGap(text);

function bps(text: string) {
  const reading = readCell(signed(text));
  if (reading.kind !== "number" || Math.abs(reading.value) > Number.MAX_SAFE_INTEGER) return null;
  return reading.value !== 0 || zero(reading.text) ? reading.value : null;
}

function instrumentOrigin(entry: OutputEntry, cutoff: number | null) {
  const table = namedTable(entry, INSTRUMENTS, []);
  if (!table || cutoff === null) return () => false;
  const [name, period, dm, tenor, date, basis, maturity] = ORIGIN.map((header) =>
    uniqueColumnOf(table, header),
  ) as [number, number, number, number, number, number, number];
  if (Math.min(name, period, dm, tenor, date, basis, maturity) < 0) return () => false;
  return (issuer: Fields) => {
    const row = namedRow(table, ({ cells }) => cells[name]?.trim() === issuer.Comparator);
    const cells = row?.cells;
    if (!cells) return false;
    const assessed = day(cells[period]?.trim() ?? "");
    const quote = day(cells[date]?.trim() ?? "");
    const residual = difference(signed(issuer["3Y DM"]), signed(cells[dm]?.trim() ?? ""));
    return (
      assessed !== null &&
      quote !== null &&
      quote <= assessed &&
      assessed <= cutoff &&
      quote === day(issuer["Quote date"]) &&
      cells[maturity]?.trim() === issuer.Mat &&
      cells[tenor]?.trim() === "3Y" &&
      stated(cells[basis]?.trim() ?? "") &&
      residual !== null &&
      zero(residual) &&
      bps(issuer["3Y DM"]) !== null
    );
  };
}

function referenceScopes(rows: Comparable[], originMatches: (issuer: Fields) => boolean) {
  const byReference = new Map<string, Comparable[]>();
  for (const row of rows) {
    const name = row.fields.Reference;
    const previous = byReference.get(name);
    if (previous) previous.push(row);
    else byReference.set(name, [row]);
  }
  const scopes: Scope[] = [];
  const unbound: Comparable[] = [];
  for (const [name, group] of byReference) {
    const claimants = group.filter(({ fields }) => fields.Kind === "Issuer");
    const issuer = claimants.length === 1 ? claimants[0] : undefined;
    if (stated(name) && issuer?.fields.Comparator === name)
      scopes.push({
        name,
        issuer: issuer.fields,
        rows: group,
        originMatches: originMatches(issuer.fields),
      });
    else unbound.push(...group);
  }
  return { scopes, unbound };
}

function groupRows(rows: Comparable[], unbound = false) {
  return (Object.entries(GROUPS) as [Kind, string][])
    .map(([kind, label]) => ({
      label: unbound ? `Unlinked ${label.toLowerCase()}` : label,
      unbound,
      rows: rows.filter(({ fields }) => fields.Kind === kind),
    }))
    .filter((group) => group.rows.length);
}

function agencyColumns(table: Table) {
  return table.headers.filter(
    (header): header is AgencyColumn =>
      /^Rating \([^()]+\)$/.test(header) && uniqueColumnOf(table, header) >= 0,
  );
}

/** The old retained register uses semicolon-delimited, explicitly labelled facts. */
function legacyFact(clauses: string[], pattern: RegExp) {
  const matches = clauses.flatMap((clause) => pattern.exec(clause)?.[1] ?? []);
  return matches.length === 1 ? (matches[0] ?? "") : "";
}

function legacyRow(line: number, cells: string[]): Comparable {
  const [name = "", terms = "", observation = "", written = "", , source = ""] = cells;
  const facts = terms.split(/;\s*/);
  const basis = observation.split(/;\s*/);
  const rank = legacyFact(facts, /^(1L(?: guaranteed)? senior secured|Distinct 1L facility)$/);
  const mat = legacyFact(facts, /^maturity (\d{4}-\d\d-\d\d)$/i);
  const size = legacyFact(basis, /^size ([A-Z]{3} (?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d+)? million)$/);
  const [currency, amount] = size.split(" ");
  return {
    line,
    fields: {
      Comparator: withoutInstrumentCode(name),
      Kind: basis.includes("aggregate, not a peer loan") ? "Benchmark" : "",
      Reference: "",
      Rank: rank === "Distinct 1L facility" ? "1L" : rank,
      "Moody's": "",
      "S&P": "",
      Fitch: "",
      Mat: day(mat) === null ? "" : mat,
      Size: amount ?? "",
      "Size unit": currency ? `${currency} million` : "",
      YTM: legacyFact(facts, /^YTM (\d+(?:\.\d+)?%)$/i),
      "3Y DM": legacyFact(facts, /^3Y DM ([-+−]?\d+(?:\.\d+)? bp)$/i),
      "Δ vs reference": written,
      "Quote date": legacyFact(basis, /^(Assigned \d{4}-\d\d-\d\d)$/),
      Source: source,
    },
  };
}

function legacyComparables(entry: OutputEntry): Comparison | null {
  const table = namedTable(entry, HEADING, LEGACY);
  if (!table) return null;
  const indexes = LEGACY.map((header) => uniqueColumnOf(table, header));
  if (indexes.includes(-1)) return null;
  const rows = table.rows.map(({ line, cells }) =>
    legacyRow(
      line,
      indexes.map((index) => cells[index]?.trim() ?? ""),
    ),
  );
  if (
    !rows.some(({ fields }) => fields.Comparator && (fields.Mat || fields.YTM || fields["3Y DM"]))
  )
    return null;
  return {
    table,
    notes: sectionParagraphs(entry, HEADING),
    gap: null,
    scopes: [],
    unbound: rows,
    cutoff: null,
    agencies: [],
    legacy: true,
  };
}

export function securityComparables(entry: OutputEntry, asOf: string | null): Comparison | null {
  const table = namedTable(entry, HEADING, REQUIRED);
  if (!table?.rows.length) return legacyComparables(entry);
  const agencies = agencyColumns(table);
  const headers = [...REQUIRED, ...agencies];
  const indexes = headers.map((header) => uniqueColumnOf(table, header));
  if (indexes.includes(-1)) return null;
  const source = uniqueColumnOf(table, "Source");
  const rows: Comparable[] = table.rows.map(({ line, cells }) => ({
    line,
    fields: {
      ...Object.fromEntries(
        headers.map((header, at) => [header, cells[indexes[at] ?? -1]?.trim() ?? ""]),
      ),
      Source: cells[source]?.trim() ?? "",
    } as Fields,
  }));
  const only = rows[0];
  const gap =
    rows.length === 1 && only?.fields.Comparator === "No comparable assessed"
      ? {
          line: only.line,
          reason: statedGap(only.fields.Kind)?.reason ?? "No comparable assessed.",
        }
      : null;
  const notes = sectionParagraphs(entry, HEADING);
  const layout = { table, notes, gap, agencies, legacy: false };
  if (gap) return { ...layout, scopes: [], unbound: [], cutoff: null };
  if (rows.some(({ fields }) => !Object.hasOwn(GROUPS, fields.Kind))) return null;
  const cutoff = day(asOf ?? "");
  return { ...layout, ...referenceScopes(rows, instrumentOrigin(entry, cutoff)), cutoff };
}

type Href = (line: number) => string;

function value(fields: Fields, column: Column) {
  const text = fields[column] ?? "";
  if (column === "Mat" && day(text) !== null) return periodLabel(text);
  if (column === "Size" && !statedGap(fields["Size unit"]))
    return withStatedUnit(text, fields["Size unit"]);
  if (column === "YTM") return percentFigure(text, "table");
  return text;
}

function TextCell({ text }: { text: string }) {
  const gap = statedGap(text);
  if (gap) return <GapCell word={gap.word} reason={readerCell(gap.reason)} />;
  return text ? <>{readerCell(text)}</> : <MissingMark label="Not stated" />;
}

function quoted(fields: Fields, cutoff: number | null) {
  const date = day(fields["Quote date"]);
  return date !== null && cutoff !== null && date <= cutoff && stated(fields.Source);
}

function comparisonBasis(fields: Fields, source: Fields) {
  return (
    stated(fields.Comparator) &&
    (fields.Kind === "Issuer" || fields.Comparator !== source.Comparator) &&
    stated(fields.Source) &&
    fields["Quote date"] === source["Quote date"] &&
    fields.Reference === source.Comparator
  );
}

/** The signed comparison is supplied by the module. Arithmetic checks the basis before drawing it. */
function delta(fields: Fields, source: Fields) {
  if (fields.Kind === "Issuer") return null;
  const written = signed(fields["Δ vs reference"]);
  const exact = difference(signed(source["3Y DM"]), signed(fields["3Y DM"]));
  const residual = exact === null ? null : difference(written, exact);
  return residual !== null && zero(residual) ? bps(written) : null;
}

function ReferenceDelta({ written, value }: { written: string; value: number }) {
  const sign = value > 0 ? 1 : value < 0 ? -1 : 0;
  const text = displayNumber(sign === 1 ? `+${signed(written)}` : written, "bp");
  const label =
    sign === 0
      ? "0 basis points difference from issuer reference"
      : `Issuer reference ${text.slice(1).replace("bps", " basis points")} ${sign === 1 ? "above" : "below"} comparator`;
  return <DeltaBadge text={text} sign={sign} tone="none" label={label} />;
}

const CELL = "border-b border-border-hairline px-2.5 py-2 align-top";
const NUMBER = "text-right font-mono tabular-nums";
const NUMBER_COLUMNS = new Set<Column>(MARKET_COLUMNS);

function ComparableRows({
  group: { label, rows, unbound },
  issuer,
  columns,
  marks,
  href,
}: {
  group: ReturnType<typeof groupRows>[number];
  issuer: Fields | undefined;
  columns: Column[];
  marks: ReadonlyMap<number, number>;
  href: Href;
}) {
  return (
    <tbody aria-label={label}>
      <tr className="bg-surface-subtle text-small text-text-secondary">
        <th
          colSpan={columns.length + 1}
          scope="rowgroup"
          className="px-2.5 py-1.5 text-left font-medium"
        >
          {label}
        </th>
      </tr>
      {rows.map(({ line, fields }) => {
        const name = readerCell(fields.Comparator) || "Unnamed comparator";
        const mark = marks.get(line);
        const date = fields["Quote date"];
        return (
          <tr key={line} className={fields === issuer ? "bg-surface-selected" : undefined}>
            <th scope="row" className={cx(CELL, "min-w-32 text-left font-medium")}>
              {name}
              {date && (
                <span className="mt-0.5 block text-caption font-normal text-text-secondary">
                  <TextCell text={day(date) === null ? date : periodLabel(date)} />
                </span>
              )}
              {unbound && fields.Reference && (
                <span className="mt-0.5 block text-caption font-normal wrap-anywhere text-text-secondary">
                  Reference <TextCell text={fields.Reference} />
                </span>
              )}
            </th>
            {columns.slice(1, -1).map((column) => (
              <td
                key={column}
                className={cx(CELL, "min-w-12", NUMBER_COLUMNS.has(column) && NUMBER)}
              >
                <TextCell text={value(fields, column)} />
              </td>
            ))}
            <td className={cx(CELL, "min-w-28", NUMBER)}>
              {mark === undefined ? (
                <TextCell text={fields["Δ vs reference"]} />
              ) : (
                <ReferenceDelta written={fields["Δ vs reference"]} value={mark} />
              )}
            </td>
            <td className={CELL}>
              <Trace href={href(line)} name={name} />
            </td>
          </tr>
        );
      })}
    </tbody>
  );
}

function columnLabel(column: Column, legacy: boolean) {
  if (column === "Δ vs reference" && legacy) return "J minus comparator";
  if (!legacy && (column === "3Y DM" || column === "Δ vs reference")) return `${column} (bp)`;
  return readerCell(column);
}

export function Comparables({ data, href }: { data: Comparison; href: Href }) {
  const [reference, setReference] = useState("");
  const scope = data.scopes.find(({ name }) => name === reference) ?? data.scopes[0];
  const issuer = scope?.issuer;
  const source = scope?.originMatches && issuer && quoted(issuer, data.cutoff) ? issuer : null;
  const columns = [...IDENTITY_COLUMNS, ...data.agencies, ...MARKET_COLUMNS];
  const unbound = data.legacy
    ? [
        {
          label: "Comparisons",
          unbound: false,
          rows: data.unbound.filter(({ fields }) => !fields.Kind),
        },
        ...groupRows(data.unbound),
      ].filter((group) => group.rows.length)
    : groupRows(data.unbound, true);
  const groups = groupRows(scope?.rows ?? []);
  const rows = source
    ? groups.flatMap((group) => group.rows.filter(({ fields }) => comparisonBasis(fields, source)))
    : [];
  const marks = new Map<number, number>();
  if (source) {
    for (const { line, fields } of rows) {
      const mark = delta(fields, source);
      if (mark === null) continue;
      marks.set(line, mark);
    }
  }
  return (
    <div className="flex min-w-0 flex-col gap-4">
      <LeadTile
        span={12}
        label="Comparables"
        title="Comparables"
        className="cs-mod-card w-full"
        trace={<Trace href={href(data.table.line)} name="Comparables" />}
      >
        <SecurityBasis notes={data.notes} href={href} label="Comparison basis" />
        {data.scopes.length > 1 && (
          <label className="grid max-w-xs gap-1 text-small font-medium text-text-secondary">
            Reference instrument
            <select
              className="min-h-11 min-w-0 rounded-ds-sm border border-border-subtle bg-surface-card px-2.5 text-text-primary focus-visible:outline-2 focus-visible:outline-focus"
              value={scope?.name}
              onChange={(event) => {
                setReference(event.target.value);
              }}
            >
              {data.scopes.map(({ name }) => (
                <option value={name} key={name}>
                  {readerCell(name)}
                </option>
              ))}
            </select>
          </label>
        )}
        <div
          role="region"
          aria-label="Comparables table"
          // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex
          tabIndex={0}
          className="cs-mod-table-wrap max-w-full min-w-0 overflow-x-auto focus-visible:outline-2 focus-visible:outline-focus"
        >
          <table className="w-full border-collapse text-small">
            <caption className="sr-only">
              {data.legacy
                ? "Comparables, J minus comparator"
                : "Comparables, issuer reference minus comparator in basis points"}
            </caption>
            <thead className="text-text-secondary">
              <tr>
                {columns.map((column) => (
                  <th key={column} scope="col" className={cx(CELL, "text-left font-medium")}>
                    {columnLabel(column, data.legacy)}
                  </th>
                ))}
                <th scope="col" className={CELL}>
                  <span className="sr-only">Source</span>
                </th>
              </tr>
            </thead>
            {[...groups, ...unbound].map((group) => (
              <ComparableRows
                key={group.label}
                group={group}
                issuer={issuer}
                columns={columns}
                marks={marks}
                href={href}
              />
            ))}
          </table>
        </div>
      </LeadTile>
      {!data.legacy && (
        <div className="cs-mod-card min-w-0 p-5 sm:p-6">
          <DiscountMargin line={data.table.line} comparables={rows} source={source} href={href} />
        </div>
      )}
    </div>
  );
}

function dateTicks(points: ScatterPoint[]) {
  const days = points.flatMap(({ x }) => (x === null ? [] : [x]));
  const low = Math.min(...days);
  const high = Math.max(...days);
  // Four compact ticks need at least a month between dates to keep their labels distinct.
  const pad = Math.max(47 * 86_400_000, (high - low) / 8);
  return Array.from({ length: 4 }, (_, at) => {
    const value = low - pad + ((high - low + 2 * pad) * at) / 3;
    return { value, label: periodLabel(new Date(value).toISOString().slice(0, 10)) };
  });
}

function scatterPoint(fields: Fields, source: Fields): ScatterPoint {
  const x = day(fields.Mat);
  const y = bps(fields["3Y DM"]);
  return {
    name: readerCell(fields.Comparator),
    x,
    y,
    xText: x === null ? null : fields.Mat,
    yText: y === null ? null : fields["3Y DM"],
    emphasis: fields === source,
  };
}

const placed = ({ x, y }: ScatterPoint) => x !== null && y !== null;

function uniquePoints(rows: { point: ScatterPoint }[]) {
  const points = new Map<string, ScatterPoint>();
  for (const { point } of rows) {
    const earlier = points.get(point.name);
    if (!earlier || (!placed(earlier) && placed(point))) points.set(point.name, point);
  }
  return [...points.values()];
}

function marginTicks(points: ScatterPoint[]) {
  const values = points.map(({ y }) => y);
  const { min, max } = values.reduce(
    ({ min, max }, value) => ({ min: Math.min(min, value ?? 0), max: Math.max(max, value ?? 0) }),
    { min: 0, max: 0 },
  );
  const axis = ticks(Math.max(Math.abs(min), Math.abs(max)) < 1e-90 ? [0, 1] : values);
  return (axis[0]?.value ?? 0) > min || (axis.at(-1)?.value ?? 0) < max
    ? rangeTicks(values, true)
    : axis;
}

function DiscountMargin({
  line,
  comparables,
  source,
  href,
}: {
  line: number;
  comparables: Comparable[];
  source: Fields | null;
  href: Href;
}) {
  const rows = source
    ? comparables.map((row) => ({ ...row, point: scatterPoint(row.fields, source) }))
    : [];
  const points = uniquePoints(rows);
  const title = "3Y DM against maturity";
  if (!points.some(placed))
    return (
      <CompactGap>
        No distinct, dated maturity and 3Y DM pairs are available on the reference basis.
      </CompactGap>
    );
  const head = ["Comparator", "Maturity", "3Y DM (bp)"];
  return (
    <ScatterPlot
      as="h4"
      title={title}
      x={{ title: "Maturity", short: "maturity", ticks: dateTicks(points) }}
      y={{ title: "3Y DM (bp)", short: "3Y DM", ticks: marginTicks(points) }}
      othersName="Comparators"
      points={points}
      actions={<Trace href={href(line)} name={title} />}
      table={{
        head,
        rows: points.map(({ name, xText, yText }) => ({
          label: name,
          cells: [xText, yText],
        })),
      }}
      detailTable={{
        head,
        endHeading: "Source",
        rows: rows.map(({ line, fields, point: { name } }) => ({
          label: name,
          cells: [readerCell(fields.Mat) || null, readerCell(fields["3Y DM"]) || null],
          end: <Trace href={href(line)} name={name} />,
        })),
      }}
    />
  );
}
