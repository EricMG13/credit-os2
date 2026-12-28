import { cx } from "@/utils/cx";
import { displayNumber } from "@/utils/displayNumber";
import { periodLabel } from "@/utils/periodLabel";
import { ticks, type SourceTable } from "../../visuals/visualData";
import { basisNotes, blockedReason, readFigureCell } from "../overview/figureData";
import { Key } from "../overview/figureParts";
import { handoffBlockAt } from "../../ReportContent";
import { PublishedSource } from "../PublishedTrace";
import { withDraws } from "./draws";
import { slotSections } from "./foundation/financialSlots";
import { clauses } from "./kit/reader";
import { slotPassages } from "./kit/slotContent";
import {
  CompactGap,
  Disclosure,
  GapCell,
  KeyValues,
  LeadFigure,
  LeadGap,
  LeadTile,
  Trace,
  statedGap,
} from "./parts";
import {
  chartOf,
  uniqueColumnOf,
  CELL_IN_EVIDENCE,
  leadHref,
  readerCell,
  readerCellOf,
  registerTable,
  rowName,
  drawsNothing,
  statedInProse,
  withStatedUnit,
} from "./read";
import type { LeadProps, ModuleSlot, ModuleSlotContent } from "./types";
import { ChartGap, writtenTable } from "./written";

type Href = (line?: number) => string;

const TITLE = "Yield against maturity";
const DEFAULT = "Market-implied default";
const COLUMNS = [
  "Instrument",
  "Maturity date",
  "Yield",
  "Spread",
  "Quote date",
  "Source class",
  "Reporting unit",
] as const;
const DAY = 86_400_000;
/** The fewest points a date axis is drawn for; fewer are a list of figures. */
const AXIS_FROM = 3;
const CURVE_GAP = "This page could not read the issuer curve.";
const NO_YIELDS = "This page could not read the yields by maturity.";
/** A key longer than this goes above its value, so the value keeps its measure. */
const LONG_KEY = 16;

/** A stated calendar date as a time, or null for any other text. */
function dayOf(text: string) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(text)) return null;
  const time = Date.parse(`${text}T00:00:00Z`);
  return Number.isFinite(time) && new Date(time).toISOString().slice(0, 10) === text ? time : null;
}

const SOURCE_CLASS = "Source class";
const BASIS = "Basis and limitation";

// Filing labels can be plain words in this column. Require an explicit document label
// so a finding such as "available positions start at 10K" remains intact.
const FILING_NAME = String.raw`(?:the\s+)?(?:SEC filing|annual report|10-[KQ]|Form 10-?[KQ])`;
const FILING_LINK = String.raw`(?:per|see|from|in)\s+`;
const FILING_LABEL = new RegExp(String.raw`^(?:${FILING_LINK})?${FILING_NAME}[.,;]?$`, "i");
const FILING_SUFFIX = new RegExp(String.raw`\s+${FILING_LINK}${FILING_NAME}(?=[.,;]?$)`, "i");

const FILE_LOCATOR =
  /^(?:(?:see|per|from|in|source:)\s+)?[\w./-]+\.(?:pdf|txt|md|jsonl?|xlsx?|html?)(?:[, ]+\s*(?:lines?|pp?\.|pages?|rows?)\s+\d+(?:(?:\s+and\s+|\s*[,–-]\s*)\d+)*)?[.,;]?$/i;
const SOURCE_MARK = /\s*\[E\d+[a-z]?(?:\s*,\s*E\d+[a-z]?)*\]/gi;
const citationOnly = (text: string) => FILE_LOCATOR.test(text) || FILING_LABEL.test(text);

/** Compare the authored basis, removing only standalone citations and citation-only brackets. */
function pricingWords(text: string) {
  const withoutCitations = text
    .replace(/\s*\(([^()]*)\)/g, (group, contents: string) =>
      citationOnly(contents.trim()) ? "" : group,
    )
    .replace(SOURCE_MARK, "");
  return clauses(withoutCitations)
    .filter((clause) => !citationOnly(clause))
    .join(" ")
    .replace(/;$/, "")
    .trim();
}

const declaredYieldBasis = (text: string) =>
  /^yield basis:\s*([^.;]+)(?:[.;]|$)/i.exec(text)?.[1]?.trim();

/** Keep each qualification beside its quote even if another clause names a source. */
function quoteDetail(text: string) {
  const plain = text.replace(/\s*\(([^()]*)\)/g, (_group, contents: string) => {
    if (FILING_LABEL.test(contents.trim())) return "";
    const detail = readerCell(contents);
    return detail && detail !== CELL_IN_EVIDENCE ? ` (${detail})` : "";
  });
  const kept = clauses(plain)
    .filter((clause) => !FILING_LABEL.test(clause))
    .map((clause) => readerCell(clause.replace(FILING_SUFFIX, "")))
    .filter((clause) => clause && clause !== CELL_IN_EVIDENCE);
  return kept.join(" ").replace(/[;,]$/, "") || (text.trim() ? CELL_IN_EVIDENCE : "");
}

function quoteTable(table: SourceTable): SourceTable {
  const columns = new Set([uniqueColumnOf(table, SOURCE_CLASS), uniqueColumnOf(table, BASIS)]);
  return {
    ...table,
    rows: table.rows.map((row) =>
      row.map((text, at) => (columns.has(at) ? quoteDetail(text) : text)),
    ),
  };
}

function quotes(table: SourceTable, sharedBasis: string) {
  const at = COLUMNS.map((name) => uniqueColumnOf(table, name));
  if (at.some((column) => column < 0)) return null;
  const [name = 0, maturity = 1, yieldAt = 2, , , source = -1, unitAt = -1] = at;
  const basis = uniqueColumnOf(table, BASIS);
  const scope = table.rows.map((row) => row[yieldAt] ?? "");
  return table.rows.map((row, index) => {
    const unit = row[unitAt] ?? "";
    const cell = readerCellOf(readFigureCell(row[yieldAt] ?? "", scope, unit));
    const sourceClass = quoteDetail(row[source] ?? "");
    const qualification = quoteDetail(row[basis] ?? "");
    const details = [
      ...new Set([
        /^last trade$/i.test(sourceClass) ? "" : sourceClass,
        qualification === sharedBasis ? "" : qualification,
      ]),
    ].filter((text) => text && text !== CELL_IN_EVIDENCE);
    return {
      instrument: row[name]?.trim() ?? "",
      sourceClass: pricingWords(row[source] ?? ""),
      observationBasis: pricingWords(row[basis] ?? ""),
      name: readerCell(row[name] ?? "") || "Instrument not stated",
      maturity: readerCell(row[maturity] ?? ""),
      day: dayOf(row[maturity] ?? ""),
      cell,
      unit,
      details,
      line: table.rowLines?.[index] ?? table.line,
      index,
    };
  });
}

type Quote = NonNullable<ReturnType<typeof quotes>>[number];
type Placed = Quote & { day: number; value: number };
type KeyedPoint = Placed & { marker: number };

const DIFFERENT_BASES = "The yields have different quote bases and cannot be compared here.";

/** Group only written, compatible observations. Instrument identity is the exact register key. */
function comparisonGap(entry: LeadProps["entry"], candidates: readonly Placed[]) {
  const [first] = candidates;
  if (!first) return "No instrument has both a stated yield and a maturity date.";
  const units = new Set(candidates.map(({ unit }) => unit));
  if (units.size > 1) return "The yields are stated in more than one unit.";
  if (units.has("")) return "A reporting unit was not stated for every yield.";
  const register = registerTable(entry, "T3E.1", ["security_id", "currency", "quote_type"]);
  const allowSizeQualification =
    register && candidates.every(({ observationBasis }) => declaredYieldBasis(observationBasis));
  // The typed register does not override conflicting prose. Only this approved, standalone
  // liquidity qualification can differ; every other written pricing word still has to agree.
  const comparisonBases = candidates.map(({ observationBasis }) =>
    allowSizeQualification
      ? clauses(observationBasis)
          .filter((clause) => !/^No observed size[.;]?$/i.test(clause))
          .join(" ")
      : observationBasis,
  );
  if (
    candidates.some(
      ({ sourceClass }, index) =>
        sourceClass !== first.sourceClass || comparisonBases[index] !== comparisonBases[0],
    )
  )
    return DIFFERENT_BASES;

  if (!register) return null;
  const instrumentAt = uniqueColumnOf(register, "security_id");
  const currencyAt = uniqueColumnOf(register, "currency");
  const typeAt = uniqueColumnOf(register, "quote_type");
  const rowsByInstrument = new Map<string, string[] | null>();
  for (const { cells } of register.rows) {
    const instrument = cells[instrumentAt]?.trim();
    if (instrument)
      rowsByInstrument.set(instrument, rowsByInstrument.has(instrument) ? null : cells);
  }
  const bases = new Set<string>();
  for (const { instrument } of candidates) {
    const cells = rowsByInstrument.get(instrument);
    const currency = cells?.[currencyAt]?.trim();
    const quoteType = cells?.[typeAt]?.trim();
    if (!currency || !quoteType || statedGap(currency) || statedGap(quoteType))
      return "A currency and quote type could not be matched to every yield.";
    bases.add(JSON.stringify([currency.toLowerCase(), quoteType.toLowerCase()]));
  }
  return bases.size > 1 ? DIFFERENT_BASES : null;
}

function curveGaps(entry: LeadProps["entry"]) {
  const curve = registerTable(entry, "T3E.3", ["curve residual"]);
  if (!curve) return [];
  const residual = uniqueColumnOf(curve, "curve residual");
  return curve.rows.flatMap(({ line, cells }) => {
    const written = cells[residual] ?? "";
    const explicit =
      statedGap(written) ||
      /\b(?:no fitted (?:issuer )?curve|fitted (?:issuer )?curve (?:is )?(?:not|unavailable))\b/i.test(
        written,
      );
    return explicit ? [{ line, reason: quoteDetail(written) }] : [];
  });
}

/** Why a quote is not placed, in the figure's place: its stated gap, or what the page could not read. */
function Unplaced({ row }: { row: Quote }) {
  const gap = row.cell.value === null ? statedGap(row.cell.text) : null;
  if (gap) return <GapCell word={gap.word} reason={gap.reason} />;
  const maturityGap = row.day === null ? statedGap(row.maturity) : null;
  if (maturityGap) return <GapCell word={maturityGap.word} reason={maturityGap.reason} />;
  const reason =
    row.cell.value === null
      ? `This page could not read the yield “${row.cell.text}” as a number.`
      : row.cell.value < 0
        ? "Stated yield below zero; not placed."
        : `This page could not read the maturity date “${row.maturity}” as a date.`;
  return <span className="text-caption wrap-anywhere text-gap-text">{reason}</span>;
}

/**
 * The date axis: 1 January of each year inside the domain, at most five labels; within one year,
 * the earliest and latest stated maturity dates (points are sorted by date).
 */
function dateTicks(low: number, high: number, points: readonly Placed[]) {
  const first = new Date(low).getUTCFullYear() + 1;
  const last = new Date(high).getUTCFullYear();
  const years = Array.from({ length: Math.max(0, last - first + 1) }, (_, at) => first + at);
  const step = Math.ceil(years.length / 5) || 1;
  if (years.length)
    return years
      .filter((_, at) => at % step === 0)
      .map((year) => ({ label: String(year), time: Date.UTC(year, 0, 1) }));
  const ends = [points[0], points.at(-1)].flatMap((point) => (point ? [point] : []));
  return [...new Map(ends.map((point) => [point.maturity, point.day])).entries()].map(
    ([label, time]) => ({ label, time }),
  );
}

const pct = (share: number) => `${String(Number((share * 100).toFixed(6)))}%`;

/** A date label's anchor near an edge of the plot, so it stays inside the tile. */
const anchor = (share: number) =>
  share < 0.08 ? "" : share > 0.92 ? "-translate-x-full" : "-translate-x-1/2";

/** Coincident observations keep their original coordinates and share their first row's marker. */
function keyPoints(points: readonly Placed[]): KeyedPoint[] {
  const markers = new Map<string, number>();
  return points.map((point, at) => {
    const coordinate = `${String(point.day)}:${String(point.value)}`;
    const marker = markers.get(coordinate) ?? at + 1;
    markers.set(coordinate, marker);
    return { ...point, marker };
  });
}

/** The points on a true date axis, yield from zero; every label is page text over the plot. */
function Scatter({ points, label }: { points: readonly KeyedPoint[]; label: string }) {
  const days = points.map((point) => point.day);
  const pad = Math.max(120 * DAY, (Math.max(...days) - Math.min(...days)) * 0.06);
  const low = Math.min(...days) - pad;
  const high = Math.max(...days) + pad;
  const scale = ticks(points.map((point) => point.value));
  const top = scale.at(-1)?.value || 1;
  const x = (time: number) => (time - low) / (high - low);
  const y = (value: number) => value / top;
  return (
    <div
      role="img"
      aria-label={label}
      className="grid min-w-0 grid-cols-[auto_minmax(0,1fr)] gap-x-2"
    >
      <div aria-hidden="true" className="relative h-52 min-w-8">
        {scale.map((tick) => (
          <span
            key={tick.value}
            className="absolute right-0 translate-y-1/2 font-mono text-caption text-text-small-strong tabular-nums"
            style={{ bottom: pct(y(tick.value)) }}
          >
            {tick.label}
          </span>
        ))}
      </div>
      <div className="relative h-52 border-b border-connector">
        {scale.map((tick) => (
          <span
            key={tick.value}
            aria-hidden="true"
            className="absolute inset-x-0 h-px bg-border-hairline"
            style={{ bottom: pct(y(tick.value)) }}
          />
        ))}
        {points
          .filter((point, at) => point.marker === at + 1)
          .map((point) => (
            <span
              key={point.index}
              data-point={point.name}
              aria-hidden="true"
              className="absolute flex -translate-x-1/2 translate-y-1/2 flex-col items-center"
              style={{ left: pct(x(point.day)), bottom: pct(y(point.value)) }}
            >
              <span className="absolute bottom-full mb-0.5 font-mono text-caption font-medium text-text-primary">
                {point.marker}
              </span>
              <span className="size-2.5 rounded-ds-full bg-chart-1" />
            </span>
          ))}
      </div>
      <span />
      <div aria-hidden="true" className="relative h-6">
        {dateTicks(low, high, points).map(({ label: date, time }) => (
          <span
            key={date}
            className={cx(
              "absolute top-1 font-mono text-caption whitespace-nowrap text-text-small-strong",
              anchor(x(time)),
            )}
            style={{ left: pct(x(time)) }}
          >
            {date}
          </span>
        ))}
      </div>
    </div>
  );
}

/** Compact a plain decimal percent. Other written number conventions retain their existing notation. */
function yieldLabel({ cell, unit }: Placed) {
  const decimal = /^([+-]?\d+(?:\.\d+)?)\s*%?$/.exec(cell.text)?.[1];
  return decimal && unit === "%" ? displayNumber(decimal, unit) : withStatedUnit(cell.text, unit);
}

/** The placed instruments, numbered as on the plot, each with its maturity and stated yield. */
function Points({
  points,
  href,
}: {
  points: readonly (Placed & { marker?: number })[];
  href: Href;
}) {
  return (
    <ol aria-label="Instruments by maturity" className="flex min-w-0 flex-col">
      {points.map((point, at) => (
        <li
          key={point.index}
          className="grid grid-cols-[1.5rem_minmax(0,1fr)_auto_auto] items-baseline gap-2 border-t border-border-hairline py-2 first:border-t-0 first:pt-0"
        >
          <span className="font-mono text-small text-text-small-strong">
            {point.marker ?? at + 1}
          </span>
          <span className="flex min-w-0 flex-col">
            <span className="text-small wrap-anywhere text-text-primary">{point.name}</span>
            <time
              dateTime={point.maturity}
              className="font-mono text-caption text-text-small-strong"
            >
              {periodLabel(point.maturity)}
            </time>
            <QuoteDetails details={point.details} />
          </span>
          <span className="font-mono text-small font-medium whitespace-nowrap text-text-primary tabular-nums">
            {yieldLabel(point)}
          </span>
          <span className="inline-flex shrink-0 whitespace-nowrap">
            <Trace href={href(point.line)} name={point.name} />
          </span>
        </li>
      ))}
    </ol>
  );
}

function QuoteDetails({ details }: { details: readonly string[] }) {
  return details.map((detail) => (
    <span key={detail} className="text-caption wrap-anywhere text-text-small-strong">
      {detail}
    </span>
  ));
}

function sharedBasis(table: SourceTable) {
  const basis = uniqueColumnOf(table, BASIS);
  const notes = new Set(table.rows.map((row) => row[basis] ?? ""));
  const [note] = notes;
  return notes.size === 1 && note !== CELL_IN_EVIDENCE ? (note ?? "") : "";
}

function blockedYield(entry: LeadProps["entry"], href: Href, table: SourceTable | null) {
  const written = table && writtenTable(quoteTable(table), href);
  const bottom = entry.sections
    .find(({ heading }) => heading === "Bottom line")
    ?.blocks.find(({ type }) => type === "text");
  return (
    <LeadGap
      span={12}
      label={TITLE}
      title={TITLE}
      reason={`Not drawn. ${firstSentence(blockedReason(entry))}`}
      trace={<Trace href={href(table?.line ?? bottom?.line)} name={TITLE} />}
    >
      {written && <Disclosure label={TITLE} summary="The table as written" table={written} />}
    </LeadGap>
  );
}

function yieldSlot(lead: LeadProps): ModuleSlotContent | null {
  const { entry } = lead;
  const href = leadHref(lead);
  const chart = chartOf(entry, TITLE);
  const written = chart.state === "ready" || chart.state === "withheld" ? chart.table : null;
  const declared = entry.output.chartGaps?.find(
    ({ title, gap }) => title === TITLE && typeof gap === "string" && gap.trim(),
  );
  const line = written?.line ?? declared?.table;
  const slot = { presentation: "tile", sectionLines: slotSections(entry, [line]) } as const;
  if (
    chart.state === "gap" &&
    declared &&
    typeof declared.gap === "string" &&
    handoffBlockAt(entry, declared.table)
  ) {
    return {
      ...slot,
      indicator: "gap",
      content: (
        <LeadGap
          span={12}
          label={TITLE}
          title={TITLE}
          reason={chart.reason}
          trace={
            <PublishedSource
              name={TITLE}
              href={href(declared.table)}
              context={{
                heading: TITLE,
                statement: "",
                details: [],
                notes: { gaps: [declared.gap] },
              }}
            >
              View source
            </PublishedSource>
          }
        />
      ),
    };
  }
  if (drawsNothing(entry))
    return { ...slot, indicator: "gap", content: blockedYield(entry, href, written) };
  const heading = `Chart data: ${TITLE}`;
  if (statedInProse(entry, heading)) return slotPassages(lead, [heading.toLowerCase()]);
  if (chart.state === "absent") return null;
  const table = chart.state === "ready" ? quoteTable(chart.table) : null;
  const basis = table ? sharedBasis(table) : "";
  const rows = chart.state === "ready" ? quotes(chart.table, basis) : null;
  if (!table || !rows)
    return {
      ...slot,
      indicator: "gap",
      content: (
        <ChartGap
          chart={chart}
          span={12}
          label={TITLE}
          title={TITLE}
          href={href}
          unread={NO_YIELDS}
          absent={NO_YIELDS}
        />
      ),
    };
  const candidates: Placed[] = [];
  const unplaced: Quote[] = [];
  for (const row of rows) {
    const {
      day,
      cell: { value },
    } = row;
    if (day !== null && value !== null && value >= 0) candidates.push({ ...row, day, value });
    else unplaced.push(row);
  }
  const gap = comparisonGap(entry, candidates);
  const placed = gap === null ? candidates.sort((a, b) => a.day - b.day) : [];
  const curve = placed.length ? curveGaps(entry) : [];
  const unit = placed[0]?.unit ?? "";
  const reading = `Yield against maturity date${unit ? `, in ${unit}` : ""}. ${placed
    .map(
      (point) =>
        `${point.name} matures ${point.maturity} at ${withStatedUnit(point.cell.text, point.unit)}.${point.details.length ? ` ${point.details.join("; ")}` : ""}`,
    )
    .join(" ")}`;
  const axis = placed.length >= AXIS_FROM;
  const keyed = axis ? keyPoints(placed) : [];
  const content = (
    <LeadFigure
      span={12}
      label={TITLE}
      title={TITLE}
      basis={
        unit
          ? axis
            ? `Yield in ${unit}, from zero; maturity on a date axis`
            : `Yield in ${unit}, by maturity date`
          : undefined
      }
      legend={axis && <Key tone="primary">Stated yield</Key>}
      trace={<Trace href={href(table.line)} name={TITLE} />}
      figure={
        <div className="flex min-w-0 flex-col gap-3">
          {gap ? (
            <CompactGap>{gap}</CompactGap>
          ) : axis ? (
            <div className="grid min-w-0 grid-cols-1 items-start gap-4 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)]">
              <Scatter points={keyed} label={reading} />
              <Points points={keyed} href={href} />
            </div>
          ) : (
            <Points points={placed} href={href} />
          )}
          {placed.length > 0 &&
            (curve.length ? (
              <ul aria-label="Issuer curve gaps" className="flex flex-col gap-1.5">
                {curve.map(({ line: rowLine, reason }) => (
                  <li key={rowLine} className="flex min-w-0 items-start justify-between gap-2">
                    <div className="min-w-0 flex-1">
                      <CompactGap>{reason}</CompactGap>
                    </div>
                    <span className="inline-flex shrink-0 whitespace-nowrap">
                      <Trace href={href(rowLine)} name="Issuer curve" />
                    </span>
                  </li>
                ))}
              </ul>
            ) : (
              <CompactGap>{CURVE_GAP}</CompactGap>
            ))}
          {unplaced.length > 0 && (
            <ul aria-label="Instruments not placed" className="flex flex-col gap-1.5">
              {unplaced.map((row) => (
                <li key={row.index} className="flex min-w-0 items-start justify-between gap-2">
                  <div className="flex min-w-0 flex-1 flex-wrap items-baseline gap-x-2 gap-y-1">
                    <span className="text-caption wrap-anywhere text-text-small-strong">
                      {row.name}
                    </span>
                    <Unplaced row={row} />
                    <QuoteDetails details={row.details} />
                  </div>
                  <span className="inline-flex shrink-0 whitespace-nowrap">
                    <Trace href={href(row.line)} name={row.name} />
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>
      }
      table={writtenTable(table, href)}
      notes={basis ? [basis] : gap && candidates.length ? basisNotes(table) : []}
    />
  );
  return {
    ...slot,
    sectionLines: slotSections(entry, [line, ...curve.map((row) => row.line)]),
    indicator: gap ? "gap" : undefined,
    content,
  };
}

const ESTIMATE_HEADER = /^implied\b/i;
const IMPLIED_FIELDS = [
  { name: "Model", test: /^model$/i },
  { name: "Horizon", test: /^horizon$/i },
  { name: "Recovery", test: /^recovery$/i },
  { name: "Implied", test: ESTIMATE_HEADER },
] as const;

/** A default estimate can be absent even when a model-boundary row is present. */
const NO_ESTIMATE =
  /^(?:[-–—]|N\/?A|NM|Not (?:supplied|calculable|calculated|applied|assessed|applicable|stated|available|reported)(?::.*)?)?$/i;

function impliedSlot(lead: LeadProps): ModuleSlotContent | null {
  const { entry } = lead;
  const href = leadHref(lead);
  const table = registerTable(entry, "T3E.5", ["model", "horizon"]);
  if (!table?.rows.length) return null;
  const estimate = table.headers.findIndex((header) => ESTIMATE_HEADER.test(header.trim()));
  const gap = table.rows.every(({ cells }) => NO_ESTIMATE.test((cells[estimate] ?? "").trim()));
  const slot = {
    presentation: "tile",
    sectionLines: slotSections(entry, [table.line]),
  } as const;
  if (!gap && drawsNothing(entry))
    return {
      ...slot,
      indicator: "gap",
      content: (
        <LeadGap
          span={12}
          label={DEFAULT}
          title={DEFAULT}
          reason={firstSentence(blockedReason(entry))}
          trace={<Trace href={href(table.line)} name={DEFAULT} />}
        />
      ),
    };
  const security = table.headers.findIndex((header) => /^security/i.test(header.trim()));
  const fields = IMPLIED_FIELDS.flatMap(({ name, test }) => {
    const at = table.headers.findIndex((header) => test.test(header.trim()));
    const header = (table.headers[at] ?? name).trim();
    return at < 0
      ? []
      : [{ name: name === "Implied" ? header.replace(/^implied/i, name) : name, at }];
  });
  const stacked = fields.some((field) => field.name.length > LONG_KEY);
  const content = (
    <LeadTile span={12} label={DEFAULT} title={DEFAULT} className="w-full self-start">
      <ul
        aria-label={DEFAULT}
        className="grid min-w-0 grid-cols-[repeat(auto-fit,minmax(min(100%,20rem),1fr))] gap-x-6 gap-y-3"
      >
        {table.rows.map(({ line, cells }, index) => {
          const name = rowName(security < 0 ? "" : readerCell(cells[security] ?? ""), index);
          return (
            <li
              key={line}
              className="flex min-w-0 items-start justify-between gap-3 border-t border-border-hairline pt-2.5"
            >
              <span className="flex min-w-0 flex-1 flex-col gap-1">
                <span className="text-small font-medium wrap-anywhere text-text-primary">
                  {name}
                </span>
                <KeyValues
                  stacked={stacked}
                  className="[&_dt]:text-text-small-strong"
                  items={fields.map((field) => {
                    const value = readerCell(cells[field.at] ?? "");
                    const missing = statedGap(value);
                    return {
                      key: field.name,
                      value: missing ? <GapCell {...missing} /> : value || "–",
                    };
                  })}
                />
              </span>
              <span className="inline-flex shrink-0 whitespace-nowrap">
                <Trace href={href(line)} name={name} />
              </span>
            </li>
          );
        })}
      </ul>
    </LeadTile>
  );
  return { ...slot, indicator: gap ? "gap" : undefined, content };
}

/** The module's first whole sentence: its reason for not being assessable, in its own words. */
const firstSentence = (text: string) => text.split(/(?<=[.!?])\s+(?=[A-Z])/u)[0] ?? text;

const SLOTS: readonly ModuleSlot[] = [
  { id: "yield-against-maturity", size: "table", label: TITLE, title: TITLE, read: yieldSlot },
  {
    id: "market-implied-default",
    size: "table",
    label: DEFAULT,
    title: DEFAULT,
    read: impliedSlot,
  },
];

/** CP-3D: where the market prices the issuer's debt, and what that implies. */
export const MarketLead = withDraws(() => null, ["figures"]);
MarketLead.slots = SLOTS;
