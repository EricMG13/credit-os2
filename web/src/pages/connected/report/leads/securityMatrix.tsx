import { ChevronDown, InfoCircle } from "@untitledui/icons";
import { useContext } from "react";
import { recommendationRole, relativeValueRole } from "@/components/kit/StatusChip";
import { TraceCitations } from "@/pages/library/parts/TraceCitations";
import { LocalTrace } from "@/pages/library/parts/TraceDrawer";
import {
  isSourceReference,
  localTrace,
  type TraceNotes,
  type WrittenGap,
} from "@/pages/library/parts/TraceParts";
import { periodLabel } from "@/utils/periodLabel";
import { decimalMagnitude, decimalText, halfUp, readDecimal, tenTo } from "@/utils/decimalText";
import { displayMinus } from "@/utils/displayNumber";
import {
  containsReference,
  displayColumns,
  type OutputEntry,
  type Table,
} from "../../publishedReport";
import { namedTable } from "../../reportView";
import { withoutInstrumentCode } from "../../drawnNames";
import { readerTrace } from "../PublishedTrace";
import { InstrumentStatus, SecurityBasis } from "../Securities";
import { GapCell, LeadGap, LeadTile, Trace, statedGap } from "./parts";
import {
  CELL_IN_EVIDENCE,
  percentFigure,
  readerCell,
  rowName,
  sectionParagraphs,
  uniqueColumnOf,
  withStatedUnit,
} from "./read";

const LEGACY = [
  "Security / Issuer",
  "Fundamental View",
  "Relative-Value View",
  "Structural / Recovery View",
  "Final Matrix Bucket",
  "Rationale",
] as const;

const MATRIX = ["Instrument", "Fundamental", "RV", "Structural", "Bucket", "Rationale"] as const;
const TERMS = [
  "Rank",
  "Coupon",
  "Margin",
  "Margin index",
  "Maturity",
  "Size",
  "Size unit",
  "Price",
  "Price basis",
  "Yield",
  "Yield basis",
  "DM",
  "DM tenor",
  "Spread",
  "Spread basis",
  "Quote date",
  "Moody's",
  "S&P",
  "Fitch",
] as const;

function columns(table: Table, headers: readonly string[]) {
  const indexes = headers.map((header) => uniqueColumnOf(table, header));
  return indexes.includes(-1) ? null : indexes;
}

const cell = (cells: string[], index: number | undefined) => cells[index ?? -1]?.trim() ?? "";
const present = (text: string) => text.length > 0 && !statedGap(text);
const joined = (...parts: string[]) => parts.filter(Boolean).join(" ");

function priceFigure(written: string, unit: string): string {
  const trimmed = written.trim();
  const stripped = trimmed.replace(/\s*%(\)?)$/u, "$1");
  const hasPercent = stripped !== trimmed;
  const value = readDecimal(stripped);
  if (!value) {
    return unit === "%" ? percentFigure(written) : withStatedUnit(written, unit);
  }
  const places = Math.min(value.places, 2);
  const magnitude = decimalMagnitude(value.n);
  const cut = value.places - places;
  const scaled = cut > 0 ? halfUp(magnitude, tenTo(cut)) : magnitude;
  const tiny = scaled === 0n && magnitude !== 0n;
  const digits = decimalText(tiny ? 1n : scaled, places, true);
  const suffix = hasPercent || unit === "%" ? "%" : unit ? ` ${unit}` : "";
  const figure = `${tiny ? "<" : ""}${digits}${suffix}`;
  if (value.n < 0n) return displayMinus(figure, "table");
  return !tiny && value.n > 0n && trimmed.startsWith("+") ? `+${figure}` : figure;
}

function quote(
  fields: Record<string, string>,
  heading: string,
  measure: string,
  basis: string,
  unit: string,
) {
  const amount = fields[measure] ?? "";
  const written = fields[basis] ?? "";
  const qualifier = present(written) ? readerCell(written) : "";
  const text =
    measure === "Price"
      ? priceFigure(amount, unit)
      : unit === "%"
        ? percentFigure(amount)
        : withStatedUnit(amount, unit);
  return {
    label:
      present(amount) && qualifier && qualifier !== CELL_IN_EVIDENCE
        ? joined(qualifier, heading)
        : heading || measure,
    text,
  };
}

function rates(fields: Record<string, string>) {
  const fixed = fields.Coupon ?? "";
  const floating = fields.Margin ?? "";
  const index = fields["Margin index"] ?? "";
  const coupon = { label: "Coupon", text: percentFigure(fixed) };
  const margin = {
    label: "Margin",
    text: joined(present(index) && present(floating) ? index : "", withStatedUnit(floating, "bp")),
  };
  return [
    (!present(floating) || present(fixed)) && coupon,
    (!present(fixed) || present(floating)) && margin,
  ].flatMap((term) => (term ? [term] : []));
}

function terms(table: Table, headers: readonly string[], cells: string[]) {
  const fields = Object.fromEntries(
    table.headers.map((header, index) => [header, cell(cells, index)]),
  );
  const header = [
    { label: "Rank", text: fields.Rank ?? "" },
    ...rates(fields),
    { label: "Maturity", text: periodLabel(fields.Maturity ?? "") },
    {
      label: "Size",
      text: withStatedUnit(
        fields.Size ?? "",
        present(fields["Size unit"] ?? "") ? (fields["Size unit"] ?? "") : "",
      ),
    },
  ];
  const quotes = [
    quote(fields, "price", "Price", "Price basis", "points"),
    quote(fields, "", "Yield", "Yield basis", "%"),
    quote(fields, "DM", "DM", "DM tenor", "bp"),
    quote(fields, "spread", "Spread", "Spread basis", "bp"),
    { label: "Quote date", text: periodLabel(fields["Quote date"] ?? "") },
  ];
  return {
    header,
    quotes,
    ratings: headers.map((header) => ({
      label: /^Rating \(([^)]+)\)$/.exec(header)?.[1] ?? header,
      text: fields[header] ?? "",
    })),
  };
}

function instrumentRows(table: Table, indexes: number[], agencies?: string[]) {
  return table.rows.map(({ line, cells }, at) => {
    const name = withoutInstrumentCode(cell(cells, indexes[0]));
    return {
      line,
      name: rowName(readerCell(name), at),
      views: indexes.slice(1, 4).map((index) => cell(cells, index)),
      bucket: cell(cells, indexes[4]),
      rationale: cell(cells, indexes[5]),
      terms: agencies ? terms(table, agencies, cells) : null,
    };
  });
}

function matrixBasis(entry: OutputEntry, table: Table) {
  const section = entry.sections.find(({ blocks }) => blocks.includes(table));
  return section ? sectionParagraphs(entry, section.heading) : [];
}

export function instrumentMatrix(entry: OutputEntry, legacy: Table | null | undefined) {
  const typed = namedTable(entry, "Instrument data", [...MATRIX, ...TERMS]);
  const typedColumns = typed?.rows.length && columns(typed, [...MATRIX, ...TERMS]);
  if (typed && typedColumns) {
    const only = typed.rows[0];
    const gap =
      typed.rows.length === 1 &&
      only &&
      cell(only.cells, typedColumns[0]) === "No instrument assessed"
        ? {
            line: only.line,
            reason:
              statedGap(cell(only.cells, typedColumns[1]))?.reason ?? "No instrument assessed.",
          }
        : null;
    const agencies = ratingHeaders(typed);
    return {
      table: typed,
      rows: gap ? [] : instrumentRows(typed, typedColumns, agencies),
      notes: matrixBasis(entry, typed),
      gap,
    };
  }
  const legacyColumns = legacy?.rows.length && columns(legacy, LEGACY);
  return legacy && legacyColumns
    ? {
        table: legacy,
        rows: instrumentRows(legacy, legacyColumns),
        notes: matrixBasis(entry, legacy),
        gap: null,
      }
    : null;
}

type Matrix = NonNullable<ReturnType<typeof instrumentMatrix>>;
type Fact = { label: string; text: string };

function compactGapReason(data: readonly Fact[]): string {
  const words = data
    .map(({ text }) => statedGap(text)?.word)
    .filter((word): word is string => Boolean(word));
  const unique = [...new Set(words)];
  return unique.length === 1 ? (unique[0] ?? "Not stated") : "Not stated";
}

function Facts({ label, data }: { label: string; data: Fact[] }) {
  const hasPresent = data.some(({ text }) => present(text));
  if (!hasPresent) {
    return (
      <dl aria-label={label} className="flex flex-wrap gap-x-4 gap-y-1 text-small">
        <div className="flex min-w-0 items-baseline gap-1.5">
          <dt className="shrink-0 text-text-small-strong">{label}</dt>
          <dd className="min-w-0 wrap-anywhere text-text-primary tabular-nums">
            <span aria-label={compactGapReason(data)}>–</span>
          </dd>
        </div>
      </dl>
    );
  }
  return (
    <dl aria-label={label} className="flex flex-wrap gap-x-4 gap-y-1 text-small">
      {data.map(({ label, text }) => (
        <div className="flex min-w-0 items-baseline gap-1.5" key={label}>
          <dt className="shrink-0 text-text-small-strong">{label}</dt>
          <dd className="min-w-0 wrap-anywhere text-text-primary tabular-nums">
            {present(text) ? (
              readerCell(text)
            ) : (
              <span aria-label={statedGap(text)?.word ?? "Not stated"}>–</span>
            )}
          </dd>
        </div>
      ))}
    </dl>
  );
}

/** A chip's word as written: a stated gap keeps its gap word; a source citation is stripped. */
function chipWord(word: string) {
  return present(word) ? readerCell(word) : (statedGap(word)?.word ?? "Not stated");
}

function BucketChip({ bucket }: { bucket: string }) {
  return <InstrumentStatus role={recommendationRole} word={chipWord(bucket)} />;
}

const VIEWS = ["Fundamental", "RV", "Structural"];

function InstrumentViews({ views }: { views: string[] }) {
  return (
    <dl className="grid gap-x-5 gap-y-2 text-small text-text-primary sm:grid-cols-[minmax(0,1fr)_minmax(0,0.8fr)_minmax(0,1fr)]">
      {views.map((word, index) => (
        <div key={index} className="min-w-0">
          <dt className="text-caption font-medium text-text-small-strong">{VIEWS[index]}</dt>
          <dd className="wrap-anywhere">
            {index === 1 ? (
              <InstrumentStatus role={relativeValueRole} word={chipWord(word)} />
            ) : (
              chipWord(word)
            )}
          </dd>
        </div>
      ))}
    </dl>
  );
}

function DecisionRationale({ text }: { text: string }) {
  const gap = statedGap(text);
  if (gap) return <GapCell word={gap.word} reason={readerCell(gap.reason)} />;
  return <p className="text-body wrap-anywhere text-text-secondary">{readerCell(text)}</p>;
}

const QUOTE_COLUMNS = new Set([
  "Price",
  "Price basis",
  "Yield",
  "Yield basis",
  "DM",
  "DM tenor",
  "Spread",
  "Spread basis",
  "Quote date",
]);
const PRIMARY_QUOTE_COLUMNS = ["Price", "Yield", "DM", "Spread", "Quote date"] as const;
const COMPANION_QUOTE_COLUMNS = new Set(["Price basis", "Yield basis", "DM tenor", "Spread basis"]);
const QUALIFIED_BASIS =
  /\b(?:adjusted|mismatched basis|different bas(?:is|es)|not comparable|pro forma|run[- ]rate|not read|not stated|exclud(?:es|ing))\b/i;
const BASIS_HEADER = /^basis(?: (?:and|\/) limitation)?$/i;
const LIMITATION_HEADER = /^(?:limitations?|qualification)$/i;
const MIXED_LIMITATION_HEADER = /^sources?\s*\/\s*limitation$/i;
const TABLE_LOCATOR_HEADER =
  /^(?:sources?|source\(s\)|evidence|references?|citations?|locators?|sha256)$/i;

type SharedGap = { key: string; raw: string; display: string };

function sentence(text: string): string {
  const trimmed = text.trim();
  return /[.!?]$/.test(trimmed) ? trimmed : `${trimmed}.`;
}

function normalizeGap(raw: string): SharedGap | null {
  const parsed = statedGap(raw);
  if (!parsed) return null;
  const cleanedReason = readerCell(parsed.reason).trim();
  const display =
    cleanedReason && !containsReference(cleanedReason)
      ? `${parsed.word}: ${cleanedReason}`
      : `${parsed.word}: not supplied for this run`;
  return {
    key: raw.trim().replace(/\s+/g, " ").replace(/\.+$/, "").toLowerCase(),
    raw: raw.trim(),
    display: sentence(display),
  };
}

function singleGapForColumns(table: Table, headers: readonly string[]): SharedGap | null {
  const indexes = headers
    .map((header) => uniqueColumnOf(table, header))
    .filter((index) => index >= 0);
  if (!indexes.length) return null;
  let shared: SharedGap | null = null;
  for (const { cells } of table.rows) {
    for (const at of indexes) {
      const text = cell(cells, at);
      if (present(text)) return null;
      const gap = normalizeGap(text);
      if (!gap) continue;
      if (shared === null) shared = gap;
      else if (shared.key !== gap.key) return null;
    }
  }
  return shared;
}

function ratingHeaders(table: Table): string[] {
  return [
    "Moody's",
    "S&P",
    "Fitch",
    ...table.headers.filter(
      (name) => /^Rating \([^)]+\)$/.test(name) && uniqueColumnOf(table, name) >= 0,
    ),
  ];
}

type SharedMatrixGaps = {
  quoteGap: SharedGap;
  ratingGap: SharedGap | null;
  ratingCols: ReadonlySet<string>;
};

function sharedMatrixGaps(data: Matrix): SharedMatrixGaps | null {
  if (data.gap || data.rows.length < 2) return null;
  if (
    !data.rows.every(
      (row) => row.terms !== null && !row.terms.quotes.some(({ text }) => present(text)),
    )
  ) {
    return null;
  }
  const quoteGap =
    singleGapForColumns(data.table, [...QUOTE_COLUMNS]) ??
    singleGapForColumns(data.table, PRIMARY_QUOTE_COLUMNS);
  if (!quoteGap) return null;
  const ratingCols = new Set(ratingHeaders(data.table));
  const ratingGap = singleGapForColumns(data.table, [...ratingCols]);
  return { quoteGap, ratingGap, ratingCols };
}

function rowRateState(cells: string[], couponAt: number, marginAt: number, marginIndexAt: number) {
  const fixed = present(cell(cells, couponAt));
  const floating = present(cell(cells, marginAt));
  return {
    skipFloating: fixed && !floating && !present(cell(cells, marginIndexAt)),
    skipFixed: floating && !fixed,
  };
}

function shouldCollapseGap(
  header: string,
  raw: string,
  ratesState: { skipFloating: boolean; skipFixed: boolean },
  shared: SharedMatrixGaps,
): boolean {
  const key = normalizeGap(raw)?.key;
  if (QUOTE_COLUMNS.has(header)) {
    return key === shared.quoteGap.key || COMPANION_QUOTE_COLUMNS.has(header);
  }
  if (shared.ratingGap && shared.ratingCols.has(header)) {
    return key === shared.ratingGap.key;
  }
  if (ratesState.skipFloating && (header === "Margin" || header === "Margin index")) return true;
  return ratesState.skipFixed && header === "Coupon";
}

function columnRole(header: string, value: string, visible: boolean) {
  if (
    LIMITATION_HEADER.test(header) ||
    (MIXED_LIMITATION_HEADER.test(header) && !isSourceReference(value))
  ) {
    return "limitation" as const;
  }
  if (BASIS_HEADER.test(header)) {
    return QUALIFIED_BASIS.test(value) ? ("limitation" as const) : ("basis" as const);
  }
  if (!visible || TABLE_LOCATOR_HEADER.test(header) || MIXED_LIMITATION_HEADER.test(header)) {
    return "reference" as const;
  }
  return statedGap(value) ? ("gap" as const) : ("written" as const);
}

function collectRowNotes(table: Table, line: number, shared: SharedMatrixGaps): TraceNotes {
  const isWhole = line === table.line;
  const retained = displayColumns(table.headers, true, table.rows);
  const visible = new Set(displayColumns(table.headers, false, table.rows));
  const targetRows = isWhole ? table.rows : table.rows.filter((row) => row.line === line);
  const instrumentAt = uniqueColumnOf(table, "Instrument");
  const couponAt = uniqueColumnOf(table, "Coupon");
  const marginAt = uniqueColumnOf(table, "Margin");
  const marginIndexAt = uniqueColumnOf(table, "Margin index");

  const gaps: WrittenGap[] = [];
  const limitations = new Set<string>();
  const basis = new Set<string>();
  const references = new Set<string>();
  const recorded: { label: string; value: string }[] = [];

  for (const row of targetRows) {
    const ratesState = rowRateState(row.cells, couponAt, marginAt, marginIndexAt);
    const rowNameValue = isWhole
      ? withoutInstrumentCode(readerCell(cell(row.cells, instrumentAt)))
      : "";
    for (const at of retained) {
      const label = table.headers[at] ?? "";
      const header = label.trim();
      const raw = row.cells[at]?.trim() ?? "";
      if (!raw) continue;
      switch (columnRole(header, raw, visible.has(at))) {
        case "gap":
          if (shouldCollapseGap(header, raw, ratesState, shared)) break;
          gaps.push({
            label: [rowNameValue, label].filter(Boolean).join(" · "),
            value: raw,
            rowLabel: rowNameValue || undefined,
          });
          break;
        case "limitation":
          limitations.add(raw);
          break;
        case "basis":
          basis.add(raw);
          break;
        case "reference":
          references.add(raw);
          break;
        case "written":
          if (!isWhole) recorded.push({ label, value: raw });
          break;
      }
    }
  }

  const sharedNotes: TraceNotes = {
    limitations: [...limitations],
    basis: [...basis],
    references: [...references],
    basisSeparated: Boolean(basis.size || limitations.size || references.size),
  };

  if (!isWhole) return { ...sharedNotes, gaps, recorded };

  const collapsed: WrittenGap[] = [
    { label: "Market quotes (all rows)", value: shared.quoteGap.raw },
    ...(shared.ratingGap && shared.ratingGap.key !== shared.quoteGap.key
      ? [{ label: "Agency ratings (all rows)", value: shared.ratingGap.raw }]
      : []),
  ];
  return { ...sharedNotes, gaps: [...collapsed, ...gaps] };
}

function MatrixTrace({
  table,
  line,
  name,
  href,
  shared,
}: {
  table: Table;
  line: number;
  name: string;
  href: string;
  shared: SharedMatrixGaps | null;
}) {
  const lookupCitations = useContext(TraceCitations);
  if (!shared || !lookupCitations) {
    return <Trace href={href} name={name} />;
  }
  const notes = collectRowNotes(table, line, shared);
  const citations = lookupCitations(href) ?? [];
  const prepared = readerTrace(
    {
      ...localTrace(name, notes),
      subtitle: line === table.line ? "Source table" : `Source table row ${String(line)}`,
      evidenceItem: href,
      citations,
    },
    undefined,
    { cleanSheet: true, isTable: true },
  );
  return <LocalTrace label={`Show sources for ${name}`} trace={prepared} evidenceHref={href} />;
}

function SharedMatrixNotice({ shared }: { shared: SharedMatrixGaps }) {
  const sameReason = shared.ratingGap && shared.ratingGap.key === shared.quoteGap.key;
  return (
    <div
      role="note"
      className="flex items-start gap-2 rounded-ds-sm border border-border-hairline bg-surface-subtle px-3 py-2 text-small text-text-small-strong"
    >
      <InfoCircle aria-hidden="true" className="mt-0.5 size-4 shrink-0 text-text-tertiary" />
      <div className="grid min-w-0 gap-0.5">
        <p className="wrap-anywhere">
          <span className="font-medium text-text-primary">
            {sameReason ? "Market quotes and agency ratings" : "Market quotes"}:
          </span>{" "}
          {shared.quoteGap.display}
        </p>
        {shared.ratingGap && !sameReason && (
          <p className="wrap-anywhere">
            <span className="font-medium text-text-primary">Agency ratings:</span>{" "}
            {shared.ratingGap.display}
          </p>
        )}
      </div>
    </div>
  );
}

export function InstrumentMatrix({ data, href }: { data: Matrix; href: (line: number) => string }) {
  if (data.gap) {
    return (
      <LeadGap
        span={12}
        label="Instrument matrix"
        title="Instrument matrix"
        reason={data.gap.reason}
        trace={<Trace href={href(data.gap.line)} name="No instrument assessed" />}
      >
        <SecurityBasis notes={data.notes} href={href} label="Instrument basis" />
      </LeadGap>
    );
  }
  const shared = sharedMatrixGaps(data);
  return (
    <LeadTile
      span={12}
      label="Instrument matrix"
      title="Instrument matrix"
      className="cs-mod-card w-full"
      trace={
        <MatrixTrace
          table={data.table}
          line={data.table.line}
          name="Instrument matrix"
          href={href(data.table.line)}
          shared={shared}
        />
      }
    >
      <SecurityBasis notes={data.notes} href={href} label="Instrument basis" />
      {shared && <SharedMatrixNotice shared={shared} />}
      <ul className="flex min-w-0 flex-col divide-y divide-border-hairline">
        {data.rows.map(({ line, name, views, bucket, rationale, terms }) => {
          const quotesEmpty = terms ? !terms.quotes.some(({ text }) => present(text)) : false;
          const ratingsEmpty = terms ? !terms.ratings.some(({ text }) => present(text)) : false;
          const bothCompact = quotesEmpty && ratingsEmpty;
          return (
            <li key={line} className="grid min-w-0 gap-3 py-4 first:pt-0 last:pb-0">
              <header className="flex flex-wrap items-start justify-between gap-x-6 gap-y-2">
                <h4 className="min-w-0 flex-1 text-body font-semibold wrap-anywhere text-text-primary">
                  {name}
                </h4>
                <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                  {bucket && <BucketChip bucket={bucket} />}
                  <MatrixTrace
                    table={data.table}
                    line={line}
                    name={name}
                    href={href(line)}
                    shared={shared}
                  />
                </div>
              </header>
              {terms && (
                <div className="grid gap-1.5">
                  <Facts label="Instrument terms" data={terms.header} />
                  {bothCompact ? (
                    <div className="flex flex-wrap gap-x-6 gap-y-1">
                      <Facts label="Market quote" data={terms.quotes} />
                      <Facts label="Agency ratings" data={terms.ratings} />
                    </div>
                  ) : (
                    <>
                      <Facts label="Market quote" data={terms.quotes} />
                      <Facts label="Agency ratings" data={terms.ratings} />
                    </>
                  )}
                </div>
              )}
              <InstrumentViews views={views} />
              {rationale && (
                <details className="group min-w-0">
                  <summary className="inline-flex min-h-8 w-fit cursor-pointer list-none items-center gap-1 rounded-ds-xs text-small font-medium text-text-link focus-visible:outline-2 focus-visible:outline-focus [&::-webkit-details-marker]:hidden">
                    Why<span className="sr-only"> {name}</span>
                    <ChevronDown
                      aria-hidden="true"
                      className="size-4 shrink-0 text-current motion-safe:transition-transform group-open:rotate-180"
                    />
                  </summary>
                  <div className="pt-1">
                    <DecisionRationale text={rationale} />
                  </div>
                </details>
              )}
            </li>
          );
        })}
      </ul>
    </LeadTile>
  );
}
