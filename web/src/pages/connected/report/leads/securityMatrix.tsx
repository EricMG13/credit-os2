import { ChevronDown } from "@untitledui/icons";
import { Badge } from "@/components/base/badges/badges";
import { StatusChip, recommendationRole, relativeValueRole } from "@/components/kit/StatusChip";
import { periodLabel } from "@/utils/periodLabel";
import type { OutputEntry, Table } from "../../publishedReport";
import { namedTable } from "../../reportView";
import { withoutInstrumentCode } from "../../drawnNames";
import { SecurityBasis } from "../Securities";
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
  return {
    label:
      present(amount) && qualifier && qualifier !== CELL_IN_EVIDENCE
        ? joined(qualifier, heading)
        : heading || measure,
    text: unit === "%" ? percentFigure(amount) : withStatedUnit(amount, unit),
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
    const written = cell(cells, indexes[0]);
    const name = agencies ? written : withoutInstrumentCode(written);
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
    const agencies = [
      "Moody's",
      "S&P",
      "Fitch",
      ...typed.headers.filter(
        (name) => /^Rating \([^)]+\)$/.test(name) && uniqueColumnOf(typed, name) >= 0,
      ),
    ];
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

function Facts({ label, data }: { label: string; data: Fact[] }) {
  return (
    <dl aria-label={label} className="flex flex-wrap gap-x-4 gap-y-1 text-small">
      {data.map(({ label, text }) => (
        <div className="flex min-w-0 items-baseline gap-1.5" key={label}>
          <dt className="shrink-0 text-text-secondary">{label}</dt>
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
  const text = chipWord(bucket);
  return <StatusChip role={recommendationRole(text)}>{text}</StatusChip>;
}

const VIEWS = ["Fundamental", "RV", "Structural"];
const SUPPORTS = /^(?:Supportive|Strong|Positive|Favourable|Favorable|Cheap)$/i;
const PRESSURES = /^(?:Under pressure|Weak|Negative|Unfavourable|Unfavorable|Expensive|Rich)$/i;

function ViewChips({ views }: { views: string[] }) {
  return (
    <dl className="grid gap-2 sm:grid-cols-3">
      {views.map((word, index) => {
        const text = chipWord(word);
        if (index === 1) {
          return (
            <div key={index} className="min-w-0">
              <dt className="mb-1 text-caption font-medium text-text-secondary">{VIEWS[index]}</dt>
              <dd>
                <StatusChip role={relativeValueRole(text)}>{text}</StatusChip>
              </dd>
            </div>
          );
        }
        const tone = SUPPORTS.test(word) ? "brand" : PRESSURES.test(word) ? "error" : "gray";
        return (
          <div key={index} className="min-w-0">
            <dt className="mb-1 text-caption font-medium text-text-secondary">{VIEWS[index]}</dt>
            <dd>
              <Badge color={tone} className="max-w-full whitespace-normal text-left wrap-anywhere">
                {text}
              </Badge>
            </dd>
          </div>
        );
      })}
    </dl>
  );
}

function DecisionRationale({ text }: { text: string }) {
  const gap = statedGap(text);
  if (gap) return <GapCell word={gap.word} reason={readerCell(gap.reason)} />;
  return <p className="text-body wrap-anywhere text-text-secondary">{readerCell(text)}</p>;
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
  return (
    <LeadTile
      span={12}
      label="Instrument matrix"
      title="Instrument matrix"
      className="cs-mod-card w-full"
      trace={<Trace href={href(data.table.line)} name="Instrument matrix" />}
    >
      <SecurityBasis notes={data.notes} href={href} label="Instrument basis" />
      <ul className="flex min-w-0 flex-col divide-y divide-border-hairline">
        {data.rows.map(({ line, name, views, bucket, rationale, terms }) => (
          <li key={line} className="grid min-w-0 gap-3 py-4 first:pt-0 last:pb-0">
            <header className="flex flex-wrap items-start justify-between gap-x-6 gap-y-2">
              <h4 className="min-w-0 flex-1 text-body font-semibold wrap-anywhere text-text-primary">
                {name}
              </h4>
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                {bucket && <BucketChip bucket={bucket} />}
                <Trace href={href(line)} name={name} />
              </div>
            </header>
            {terms && (
              <div className="grid gap-1.5">
                <Facts label="Instrument terms" data={terms.header} />
                <Facts label="Market quote" data={terms.quotes} />
                <Facts label="Agency ratings" data={terms.ratings} />
              </div>
            )}
            <ViewChips views={views} />
            {rationale && (
              <details className="group min-w-0">
                <summary className="inline-flex min-h-8 w-fit gap-1 list-none [&::-webkit-details-marker]:hidden cursor-pointer items-center rounded-ds-xs text-small font-medium text-text-link focus-visible:outline-2 focus-visible:outline-focus">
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
        ))}
      </ul>
    </LeadTile>
  );
}
