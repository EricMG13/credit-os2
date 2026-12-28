import { comparePeriodKeys, parsePeriod, periodKey } from "@/utils/periodOrder";
import type { OutputEntry, Row, Table } from "../publishedReport";
import type { SourceGroup } from "./EvidenceSources";
import { drawnSections } from "./evidenceDrawn";

type CoverageRow = {
  period: string | null;
  type: string | null;
  supplied: number | null;
  required: string | null;
};
type InventoryFile = SourceGroup["rows"][number];

const value = (text: string | undefined) => {
  const item = text?.trim();
  return item && !/^(?:[-–—]|not (?:stated|supplied|available)\b|n\/?a$)/i.test(item) ? item : null;
};

function fields(table: Table) {
  const find = (pattern: RegExp) =>
    table.headers.findIndex((heading) => pattern.test(heading.trim()));
  const file = find(/^(?:source|source file(?: name)?|file(?:name)?|document)$/i);
  const period = find(/^(?:document period|period(?: coverage)?|reporting period)$/i);
  const type = find(/^document type$/i);
  const required = find(/^(?:required|documents required|required documents)$/i);
  if (type < 0 || (file < 0 && required < 0)) return null;
  return (row: Row) => ({
    file: value(row.cells[file]),
    period: value(row.cells[period]),
    type: value(row.cells[type]),
    required: value(row.cells[required]),
  });
}

function suppliedCoverage(files: InventoryFile[], entries: OutputEntry[], module?: string) {
  const metadata = new Map<string, Pick<CoverageRow, "period" | "type">>();
  const required = new Map<string, { period: string; type: string; counts: Set<string> }>();
  const exactFiles = new Set(files.map(({ name }) => name));
  const keyOf = (period: string | null, type: string | null) => JSON.stringify([period, type]);

  // Compare only matching authored period/type labels. File extensions and document dates are
  // separate fields: neither establishes a document's type or coverage period.
  for (const entry of entries) {
    if (!entry.selected) continue;
    for (const section of drawnSections(entry)) {
      for (const table of section.blocks) {
        if (table.type !== "table") continue;
        const read = fields(table);
        if (!read) continue;
        for (const row of table.rows) {
          const { file, period, type, required: count } = read(row);
          if (file && exactFiles.has(file) && (period || type)) {
            const prior = metadata.get(file);
            if (!prior || (!prior.period && period))
              metadata.set(file, { period, type: type ?? prior?.type ?? null });
          }
          if (
            entry.output.module === (module ?? "CP-0") &&
            period &&
            type &&
            count &&
            /^\d+$/.test(count)
          ) {
            const key = keyOf(period, type);
            const request = required.get(key) ?? { period, type, counts: new Set<string>() };
            request.counts.add(count);
            required.set(key, request);
          }
        }
      }
    }
  }

  const rows = new Map<string, CoverageRow>();
  const group = (period: string | null, type: string | null) => {
    const key = keyOf(period, type);
    const row = rows.get(key) ?? { period, type, supplied: null, required: null };
    rows.set(key, row);
    return row;
  };
  for (const file of files) {
    const authored = metadata.get(file.name);
    const row = group(
      authored?.period ?? null,
      authored?.type ??
        (file.origin && "documentType" in file.origin ? file.origin.documentType : null),
    );
    row.supplied = (row.supplied ?? 0) + 1;
  }
  for (const { period, type, counts } of required.values()) {
    const row = group(period, type);
    row.required = counts.size === 1 ? ([...counts][0] ?? null) : null;
  }
  return [...rows.values()];
}

type CoveragePeriod = {
  period: string | null;
  documents: Omit<CoverageRow, "period">[];
};

type OrderKey = NonNullable<ReturnType<typeof periodKey>>;

function namedPeriodKey(label: string, parsed = parsePeriod(label)) {
  if (!parsed?.end || parsed.span === "date") return null;
  const key = periodKey(label);
  if (!key) return null;
  // A calendar month is not a fiscal month ordinal. Compare only explicitly labelled fiscal ends.
  const duration = /\b[369]M\b/i.test(label);
  const fiscal = /\bFYE?\s*\d/i.test(label) && (parsed.span !== "month" || duration);
  return { key, fiscalEnd: fiscal ? parsed.end.slice(0, 2) : null };
}

// A compound label can describe a single end, e.g. Q3 FY2024 and 9M to 2024-06-29.
// Accept that end only when both spans reach the same point in the fiscal year.
function sharedPeriodKey(name: string) {
  const [first, through, ...other] = name.split(/\s+and\s+/i);
  if (!first || other.length > 0) return null;
  const named = namedPeriodKey(first);
  if (!named || !through) return named;
  if (!/^(?:H[12]|[369]M)$/i.test(through)) return null;
  const second = parsePeriod(`${through} FY${String(named.key[1])}`);
  return second?.end?.[1] === named.key[2] ? named : null;
}

function coverageKeys(period: string | null) {
  if (!period) return { named: null, dated: null };
  const parsed = parsePeriod(period);
  const suffix =
    /^(.*?)\s+(?:\/|to|ended|ending|end)\s+(\d{4}-\d{2}-\d{2})$/i.exec(period) ??
    /^(.*?)\s+\((\d{4}-\d{2}-\d{2})\)$/.exec(period);
  const name = suffix?.[1];
  const date = suffix?.[2];
  const dated = parsed?.span === "date" ? parsed.end : null;
  if (!name || !date) return { named: namedPeriodKey(period, parsed), dated };

  const named = sharedPeriodKey(name);
  const end = named ? (parsePeriod(date)?.end ?? null) : null;
  return { named: end ? named : null, dated: dated ?? end };
}

type KeyedCoverage = { period: CoveragePeriod } & ReturnType<typeof coverageKeys>;
type DatedCoverage = KeyedCoverage & { dated: OrderKey };

function compareFiscalEnds(a: OrderKey, b: OrderKey) {
  // The shared key starts with a chart display class. Only year and fiscal position locate an end.
  return comparePeriodKeys(a.slice(1, 3), b.slice(1, 3));
}

function fiscalPosition(named: OrderKey, dated: DatedCoverage[]) {
  let first = 0;
  let last = dated.length;
  for (const [index, anchor] of dated.entries()) {
    const fiscalEnd = anchor.named?.fiscalEnd;
    if (!fiscalEnd) continue;
    const order = comparePeriodKeys(fiscalEnd, named);
    if (order <= 0) first = Math.max(first, order < 0 ? index + 1 : index);
    if (order >= 0) last = Math.min(last, order > 0 ? index : index + 1);
  }
  // Only insert into a unique slot with room between the written dates.
  if (first !== last) return null;
  const before = dated[first - 1];
  const after = dated[first];
  return before && after && comparePeriodKeys(before.dated, after.dated) === 0 ? null : first;
}

function orderCoverage(keyed: KeyedCoverage[]) {
  const dated = keyed
    .flatMap((item) => (item.dated ? [{ ...item, dated: item.dated }] : []))
    .sort((a, b) => comparePeriodKeys(a.dated, b.dated));
  const undated = keyed
    .flatMap((item) => (item.named && !item.dated ? [{ ...item, named: item.named }] : []))
    .sort((a, b) => compareFiscalEnds(a.named.key, b.named.key));
  const unplaced = keyed.filter(({ named, dated }) => !named && !dated).map(({ period }) => period);
  if (dated.length === 0) {
    const fiscal = undated.filter(({ named }) => named.fiscalEnd);
    return {
      timeline: (fiscal.length > 0 ? fiscal : undated).map(({ period }) => period),
      namedOnly:
        fiscal.length > 0
          ? undated.filter(({ named }) => !named.fiscalEnd).map(({ period }) => period)
          : [],
      unplaced,
    };
  }

  const slots = new Map<number, CoveragePeriod[]>();
  const namedOnly: CoveragePeriod[] = [];
  for (const { period, named } of undated) {
    const slot = named.fiscalEnd && fiscalPosition(named.fiscalEnd, dated);
    if (slot === null) {
      namedOnly.push(period);
    } else {
      const group = slots.get(slot) ?? [];
      group.push(period);
      slots.set(slot, group);
    }
  }
  const timeline = dated.flatMap(({ period }, index) => [...(slots.get(index) ?? []), period]);
  timeline.push(...(slots.get(dated.length) ?? []));
  return { timeline, namedOnly, unplaced };
}

export function sourceCoverage(groups: SourceGroup[], entries: OutputEntry[], module?: string) {
  const files = groups
    .flatMap(({ rows }) => rows)
    .filter((row) => !module || row.readBy.includes(module));
  const periods = new Map<string | null, CoveragePeriod>();
  for (const { period, ...document } of suppliedCoverage(files, entries, module)) {
    const group = periods.get(period) ?? { period, documents: [] };
    group.documents.push(document);
    periods.set(period, group);
  }

  return orderCoverage(
    [...periods.values()].map((period) => ({ period, ...coverageKeys(period.period) })),
  );
}
