import { useContext } from "react";
import { MissingMark } from "@/components/gap/MissingValue";
import { RunContext } from "@/pages/library/parts/RunContext";
import { useSourcedTrace } from "@/pages/library/parts/TraceCitations";
import { TraceControl } from "@/pages/library/parts/TraceControl";
import { LocalTrace } from "@/pages/library/parts/TraceDrawer";
import type { SourcedTrace, TraceNotes } from "@/pages/library/parts/TraceParts";
import { PublishedTable } from "../../ReportContent";
import { traceKey } from "../../reportView";
import { evidenceHref, readerText, type OutputEntry, type Table } from "../../publishedReport";
import { readerTrace } from "../PublishedTrace";
import { financialCell, slotSections } from "./foundation/financialSlots";
import { tableWith } from "./kit/tables";
import { readerCell, registerTable, uniqueColumnOf } from "./read";
import type { LeadProps, ModuleSlotContent } from "./types";

const BASKETS = "Baskets and capacity";
const CORE = ["Basket", "Type", "Floor", "Share of EBITDA", "Ratio test"] as const;
const BASKET_HEADERS = [...CORE, "Capacity", "Usage"];
const VISIBLE = BASKET_HEADERS.map((_name, at) => at);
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
  const [, figure, currency, scale] = QUANTITY.exec(value) ?? [];
  return financialCell(figure && currency && scale ? `${currency} ${figure} ${scale}` : value);
}

function legacyFacts(formula: string) {
  const grower = GROWER.exec(formula);
  const ratio = /^Ratio:\s*(.+)$/i.exec(formula)?.[1];
  return [grower?.[1] ?? "", grower?.[2] ?? "", ratio ?? ""];
}

const CAPACITY = ["Estimated Capacity", "Usage"] as const;

/** A basket's name as the CP-4 checker compares it with T4C.5: without Markdown marks. */
// \x60 is the backtick: written literally here, the class guard (scripts/classes.mjs) reads it as
// the start of a template and misreads the class names below.
const basketName = (cell: string) => cell.replace(/[*\x60]/g, "").trim();

/**
 * Formula, capacity and usage as written in the one T4C.5 row that names this basket exactly;
 * empty when none does. Two or more such rows: none is picked and the cells say so.
 */
function registerCapacity(register: Table | undefined, basket: string) {
  if (!register) return { formula: "", written: ["", ""] };
  const name = uniqueColumnOf(register, "Basket / Test");
  const rows = register.rows.filter(
    ({ cells }) => basketName(cells[name] ?? "") === basketName(basket),
  );
  if (rows.length > 1) {
    const notice = `Not drawn: ${String(rows.length)} capacity rows share this name`;
    return { formula: "", written: [notice, notice], notice };
  }
  const [formula = "", ...written] = ["Formula", ...CAPACITY].map(
    (header) => rows[0]?.cells[uniqueColumnOf(register, header)] ?? "",
  );
  return { formula, written, line: rows[0]?.line };
}

function basketTable(entry: OutputEntry): { table: Table; joins: Map<number, number> } | null {
  const typed = tableWith(entry, CORE);
  const register = registerTable(entry, "T4C.5", ["Basket / Test"]);
  const legacy = registerTable(entry, "T4C.5", ["Basket / Test", "Capacity Type", "Formula"]);
  const table = typed ?? legacy;
  if (!table?.rows.length) return null;
  const names = typed ? CORE : ["Basket / Test", "Capacity Type", "Formula"];
  const columns = [...names, ...CAPACITY].map((name) => uniqueColumnOf(table, name));
  if (columns.slice(0, names.length).some((at) => at < 0)) return null;
  const headers = [...BASKET_HEADERS, ...(typed ? [] : ["Written formula"])];
  /** Typed row line to the register line its capacity and usage were joined from. */
  const joins = new Map<number, number>();
  const drawn = {
    ...table,
    headers,
    rows: table.rows.map(({ line, cells }) => {
      const written = columns.map((at) => cells[at] ?? "");
      const [basket = "", type = ""] = written;
      // The checked typed table has no capacity or usage column: the method keeps both in T4C.5.
      const joined = typed ? registerCapacity(register, basket) : undefined;
      if (joined?.line !== undefined) joins.set(line, joined.line);
      const formula = typed ? "" : stated(written[2] ?? "");
      const [floor = "", share = "", test = ""] = typed
        ? written.slice(2, 5)
        : legacyFacts(formula);
      const [capacity = "", usage = ""] = CAPACITY.map((_header, at) => {
        const own = names.length + at;
        return (columns[own] ?? -1) < 0 ? (joined?.written[at] ?? "") : (written[own] ?? "");
      });
      const repeated = stated(joined ? joined.formula : formula).toLowerCase();
      return {
        line,
        cells: [
          stated(basket) || "–",
          stated(type),
          valueOf(floor),
          valueOf(share),
          stated(test),
          stated(capacity).toLowerCase() === repeated ? "" : valueOf(capacity),
          // Written words that qualify a figure ("… not allocated to this basket") stay with it.
          valueOf(usage),
        ]
          .map((cell) => cell || "–")
          .concat(typed ? [] : [test ? "" : formula]),
      };
    }),
  };
  return { table: drawn, joins };
}

/** The page's notes on both rows; absent where the page added none to either. */
function joinedNotes(typed?: TraceNotes, register?: TraceNotes): TraceNotes | undefined {
  if (!typed && !register) return undefined;
  const both = <T,>(read: (notes: TraceNotes) => readonly T[] | undefined) =>
    [typed, register].flatMap((notes) => (notes && read(notes)) ?? []);
  return {
    recorded: both((notes) => notes.recorded),
    gaps: both((notes) => notes.gaps),
    limitations: both((notes) => notes.limitations),
    basis: both((notes) => notes.basis),
    references: both((notes) => notes.references),
    basisSeparated: typed?.basisSeparated || register?.basisSeparated,
  };
}

/** A joined row's two written rows in one pane: the typed row, then the capacity register row. */
function joinedTrace(typed: SourcedTrace, register: SourcedTrace): SourcedTrace {
  const links = [...(typed.sourceLinks ?? []), ...(register.sourceLinks ?? [])];
  const cited = typed.citations ?? register.citations;
  return {
    ...typed,
    notes: joinedNotes(typed.notes, register.notes),
    citations: cited && [...(typed.citations ?? []), ...(register.citations ?? [])],
    statement: `${typed.statement}\n${register.statement}`,
    derivation: {
      ...typed.derivation,
      children: [
        ...typed.derivation.children,
        {
          label: "Capacity and usage, capacity register",
          value: "",
          note: null,
          children: register.derivation.children,
        },
      ],
    },
    sourceLinks: [...new Map(links.map((link) => [link.href, link])).values()],
  };
}

function BasketTrace({
  entry,
  line,
  joined,
  name,
  folder,
  pathway,
}: {
  entry: OutputEntry;
  line: number;
  joined: number | undefined;
  name: string;
  folder: string;
  pathway?: string | null;
}) {
  const run = useContext(RunContext);
  const label = `Show sources for ${name}`;
  const held = (at: number | undefined) => {
    const key = at === undefined ? "" : traceKey(entry, at);
    return run && Object.hasOwn(run.traces, key) ? run.traces[key] : undefined;
  };
  // Each row takes the page's notes and citations for its own line before the two are joined: the
  // pane would otherwise read the typed line alone and drop the register row's written figures.
  const typed = useSourcedTrace(held(line));
  const register = useSourcedTrace(held(joined));
  if (joined === undefined) return <TraceControl trace={traceKey(entry, line)} label={label} />;
  if (!typed || !register)
    throw new RangeError(`the run holds no trace for basket lines ${String([line, joined])}`);
  return (
    <LocalTrace
      trace={readerTrace(joinedTrace(typed, register), pathway)}
      evidenceHref={evidenceHref(folder, typed.evidenceItem)}
      label={label}
    />
  );
}

export function covenantBaskets(lead: LeadProps): ModuleSlotContent | null {
  const { entry } = lead;
  const baskets = basketTable(entry);
  if (!baskets) return null;
  const { table, joins } = baskets;
  const formulas = new Map(
    table.rows.map(({ line, cells }) => [line, cells[BASKET_HEADERS.length]]),
  );
  return {
    sectionLines: slotSections(entry, [table.line]),
    content: (
      <>
        <PublishedTable
          table={table}
          heading={`${BASKETS} table`}
          columns={VISIBLE}
          numeric={new Set([2, 3, 5, 6])}
          rowSource={(line, name) => (
            <BasketTrace
              entry={entry}
              line={line}
              joined={joins.get(line)}
              name={readerText(name, lead.run.pathway)}
              folder={lead.run.folder}
              pathway={lead.run.pathway}
            />
          )}
          pathway={lead.run.pathway}
          drawCell={(column, cell, line) => {
            if (cell === "–") return <MissingMark />;
            const formula = column === 0 ? formulas.get(line) : undefined;
            return formula ? (
              <span className="grid gap-1">
                <span className="font-medium">{cell}</span>
                <span className="text-caption text-text-secondary">{formula}</span>
              </span>
            ) : undefined;
          }}
          region
        />
        <p className="text-caption text-text-secondary">
          A dash marks an unstated value. A floor or formula alone gives no available capacity.
        </p>
      </>
    ),
  };
}
