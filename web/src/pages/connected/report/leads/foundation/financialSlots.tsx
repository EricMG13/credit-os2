import { displayNumber } from "@/utils/displayNumber";
import { PublishedTable } from "../../../ReportContent";
import { evidencePath, type OutputEntry, type Table } from "../../../publishedReport";
import { traceKey } from "../../../reportView";
import { readCell } from "../kit/numbers";
import type { LeadProps, ModuleSlotContent } from "../types";

export function slotSections(entry: OutputEntry, lines: readonly (number | null | undefined)[]) {
  return entry.sections.flatMap(({ line, blocks }) =>
    blocks.some(
      (block) =>
        lines.includes(block.line) ||
        (block.type === "table" && block.rows.some((row) => lines.includes(row.line))),
    )
      ? [line]
      : [],
  );
}

/** Read the published money notation without changing magnitude, currency or sign. */
export function financialCell(cell: string) {
  if (readCell(cell).kind === "gap") return "–";
  return cell
    .split("; ")
    .map((part) => {
      const money = /^(USD|[A-Z]{3}) ([-−]?\d[\d,]*(?:\.\d+)?) millions?$/u.exec(part);
      if (money?.[1] && money[2]) return displayNumber(money[2], `${money[1]} millions`, "table");
      const ratio = /^([+−-]?\d+(?:\.\d+)?)(%|x)$/iu.exec(part);
      return ratio?.[1] ? displayNumber(ratio[1], ratio[2], "table") : part;
    })
    .join("; ");
}

type TableProps = { lead: LeadProps; table: Table; heading: string; numeric: ReadonlySet<number> };

export function FinancialPublishedTable({ lead, table, heading, numeric }: TableProps) {
  return (
    <PublishedTable
      table={table}
      heading={`${heading} table`}
      pathway={lead.run.pathway}
      numeric={numeric}
      region
      traceAt={(line) => traceKey(lead.entry, line)}
      rowHref={(line) => evidencePath(lead.run.folder, lead.entry, line)}
      drawCell={(_column, cell) => {
        const drawn = financialCell(cell);
        return drawn === cell ? undefined : drawn;
      }}
    />
  );
}

export function financialTable(
  lead: LeadProps,
  table: Table,
  heading: string,
  numeric: ReadonlySet<number>,
  lines: readonly number[] = [table.line],
): ModuleSlotContent | null {
  if (table.rows.length === 0) return null;
  return {
    sectionLines: slotSections(lead.entry, lines),
    content: (
      <FinancialPublishedTable lead={lead} table={table} heading={heading} numeric={numeric} />
    ),
  };
}
