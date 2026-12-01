import { orderPeriods } from "@/utils/periodOrder";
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

export function sourceCoverage(groups: SourceGroup[], entries: OutputEntry[], module?: string) {
  const files = groups
    .flatMap(({ rows }) => rows)
    .filter((row) => !module || row.readBy.includes(module));
  const coverage = suppliedCoverage(files, entries, module);
  return orderPeriods(coverage, ({ period }) => period ?? "").ordered;
}
