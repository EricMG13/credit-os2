import { PublishedTable } from "../../ReportContent";
import { traceKey } from "../../reportView";
import type { OutputEntry, Table } from "../../publishedReport";
import { financialCell, slotSections } from "./foundation/financialSlots";
import { tableWith } from "./kit/tables";
import { readerCell, registerTable, uniqueColumnOf } from "./read";
import type { LeadProps, ModuleSlotContent } from "./types";

const BASKETS = "Baskets and capacity";
const CORE = ["Basket", "Type", "Floor", "Share of EBITDA", "Ratio test"] as const;
const GROWER =
  /^(?:Grower:\s*)?greater of ([A-Z]{3} [\d,.]+ millions?) and (\d+(?:\.\d+)?%)(?: (?:of )?(?:general )?EBITDA)$/i;
const QUANTITY = /^([\d,]+(?:\.\d+)?) ([A-Z]{3}) (millions?)$/;

function stated(cell: string) {
  const value = readerCell(cell);
  return /^(?:not (?:supplied|assessed|calculable|calculated|applicable|stated|available)\b.*|[–—-]|n\/?a|unknown|unclear)$/i.test(
    value,
  )
    ? ""
    : value;
}

function valueOf(cell: string) {
  const value = stated(cell);
  const amount = QUANTITY.exec(value);
  return financialCell(amount ? `${amount[2]} ${amount[1]} ${amount[3]}` : value);
}

function legacyFacts(formula: string) {
  const grower = GROWER.exec(formula);
  const ratio = /^Ratio:\s*(.+)$/i.exec(formula)?.[1];
  return [grower?.[1] ?? "", grower?.[2] ?? "", ratio ?? ""];
}

function basketTable(entry: OutputEntry): Table | null {
  const typed = tableWith(entry, CORE);
  const legacy = registerTable(entry, "T4C.5", ["Basket / Test", "Capacity Type", "Formula"]);
  const table = typed ?? legacy;
  if (!table?.rows.length) return null;
  const names = typed ? CORE : ["Basket / Test", "Capacity Type", "Formula"];
  const columns = [...names, "Estimated Capacity", "Usage"].map((name) =>
    uniqueColumnOf(table, name),
  );
  if (columns.slice(0, names.length).some((at) => at < 0)) return null;
  const headers = [...CORE, "Capacity", "Usage", ...(typed ? [] : ["Written formula"])];
  return {
    ...table,
    headers,
    rows: table.rows.map(({ line, cells }) => {
      const written = columns.map((at) => cells[at] ?? "");
      const [basket = "", type = ""] = written;
      const formula = typed ? "" : stated(written[2] ?? "");
      const [floor = "", share = "", test = ""] = typed
        ? written.slice(2, 5)
        : legacyFacts(formula);
      const capacity = written[names.length] ?? "";
      const usage = written[names.length + 1] ?? "";
      return {
        line,
        cells: [
          stated(basket) || "–",
          stated(type),
          valueOf(floor),
          valueOf(share),
          stated(test),
          stated(capacity).toLowerCase() === formula.toLowerCase() ? "" : valueOf(capacity),
          valueOf(usage),
          ...(typed ? [] : [formula]),
        ].map((cell) => cell || "–"),
      };
    }),
  };
}

export function covenantBaskets(lead: LeadProps): ModuleSlotContent | null {
  const { entry } = lead;
  const table = basketTable(entry);
  if (!table) return null;
  return {
    sectionLines: slotSections(entry, [table.line]),
    content: (
      <>
        <PublishedTable
          table={table}
          heading={`${BASKETS} table`}
          numeric={new Set([2, 3, 5, 6])}
          traceAt={(line) => traceKey(entry, line)}
          pathway={lead.run.pathway}
          drawCell={(_column, cell) =>
            cell === "–" ? <span aria-label="Value not available">–</span> : null
          }
          region
        />
        <p className="text-caption text-text-secondary">
          A dash marks an unstated value. A floor or formula alone gives no available capacity.
        </p>
      </>
    ),
  };
}
