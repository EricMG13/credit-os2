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
      authored?.type ?? file.origin?.documentType ?? null,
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

function namedPeriodKey(label: string, parsed = parsePeriod(label)): OrderKey | null {
  return parsed?.end && parsed.span !== "date" ? periodKey(label) : null;
}

// A compound label can describe a single end, e.g. Q3 FY2024 and 9M to 2024-06-29.
// Accept that end only when both spans reach the same point in the fiscal year.
function sharedPeriodKey(name: string) {
  const [first, through, ...other] = name.split(/\s+and\s+/i);
  if (!first || other.length > 0) return null;
  const named = namedPeriodKey(first);
  if (!named || !through) return named;
  if (!/^(?:H[12]|[369]M)$/i.test(through)) return null;
  const second = parsePeriod(`${through} FY${String(named[1])}`);
  return second?.end?.[1] === named[2] ? named : null;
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

  const keyed = [...periods.values()].map((period) => ({ period, ...coverageKeys(period.period) }));
  // Use real ends when they can order the whole timeline. Otherwise use the fiscal labels' order
  // and keep dates without a comparable label apart. The keys never supply a date for display.
  const useNamed = keyed.some(({ named, dated }) => named && !dated);
  const ordered = (key: "named" | "dated", items: typeof keyed) =>
    items
      .flatMap((item) => (item[key] ? [{ period: item.period, key: item[key] }] : []))
      .sort((a, b) => comparePeriodKeys(a.key, b.key))
      .map(({ period }) => period);
  return {
    timeline: ordered(useNamed ? "named" : "dated", keyed),
    datesOnly: useNamed
      ? ordered(
          "dated",
          keyed.filter(({ named }) => !named),
        )
      : [],
    unplaced: keyed.filter(({ named, dated }) => !named && !dated).map(({ period }) => period),
  };
}
