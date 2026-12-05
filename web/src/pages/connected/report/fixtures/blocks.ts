import type { Section, Table } from "../../publishedReport";

/** A table block whose rows follow its header by one line each. */
export const table = (line: number, headers: string[], rows: string[][]): Table => ({
  type: "table",
  line,
  headers,
  rows: rows.map((cells, at) => ({ line: line + 2 + at, cells })),
});

/** A one-line text block. */
export const text = (line: number, value: string) => ({
  type: "text" as const,
  line,
  end: line,
  text: value,
});

/** A section with a heading, level, line and blocks. */
export const section = (
  heading: string,
  level: number,
  line: number,
  blocks: Section["blocks"] = [],
) => ({
  heading,
  level,
  line,
  blocks,
});
