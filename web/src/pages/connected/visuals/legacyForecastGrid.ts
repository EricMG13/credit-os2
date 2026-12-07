import { items, record, word } from "./visualData";

interface GridColumn {
  caseKey?: string;
  writtenGroup?: string;
  label: string;
  group: string;
  start: string;
  end: string;
}

interface GridRow {
  id?: string;
  writtenUnit?: string;
  kind?: string;
  label: string;
  band: string;
  total: boolean;
  cells: Record<string, unknown>[];
}

export interface Grid {
  columns: GridColumn[];
  rows: GridRow[];
}

export function gridOf(raw: unknown): Grid | null {
  const data = record(raw);
  const columns = items(data.columns).map((rawColumn) => {
    const column = record(rawColumn);
    return {
      caseKey: word(column.case) || undefined,
      label: word(column.label),
      group: word(column.group),
      start: word(column.start),
      end: word(column.end),
    };
  });
  if (!columns.length || columns.some((column) => !column.label || !column.group)) return null;
  const rows = items(data.rows).map((rawRow) => {
    const row = record(rawRow);
    return {
      id: word(row.id) || undefined,
      label: word(row.label),
      band: word(row.band),
      kind: word(row.kind),
      total: row.total === true,
      cells: items(row.cells).map(record),
    };
  });
  if (
    !rows.length ||
    rows.some(
      (row) =>
        !row.label ||
        row.cells.length !== columns.length ||
        row.cells.some((cell) => !word(cell.display)),
    )
  )
    return null;
  return { columns, rows };
}
