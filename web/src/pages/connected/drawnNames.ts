/**
 * The one rule for market identifiers in drawn names (owner, D216): a Bloomberg code closing a
 * security or instrument name leaves every page; Evidence and the trace drawer keep the written
 * cell. Pages read the drawn handoff, which carries the written one for those two.
 */
import type { Block, OutputEntry, Section, Table } from "./publishedReport";

/** A code after "/" or "," ("StandardAero B1 / BL4793859", "… / I38940US Index", "Tranche J,
 * BL466719 Corp"), or after "sheet" ("provisional sheet BL466719 Corp"); closing bold marks kept. */
const CLOSING = [
  /^(.*?\S)(?: \/ |, )(BL\d+(?: Corp)?|I\d+US(?: Index)?)(\*\*)?$/,
  /^(.*\bsheet) (BL\d+ Corp)(\*\*)?$/,
];
/** A code standing in a name: what is left of such a name is no name without it. */
const HOLDS_CODE = /\b(?:BL\d{4,}|I\d{4,}US)\b/;

function closing(text: string) {
  for (const pattern of CLOSING) {
    const [, base = "", code = "", marks = ""] = pattern.exec(text) ?? [];
    // A name that is only a code, or opens with one or lists them, stays as written.
    if (code && !HOLDS_CODE.test(base))
      return { base, code: code.replace(/ (?:Corp|Index)$/, ""), marks };
  }
  return null;
}

/** A name without the code that closes it; any other text as it is. */
export function withoutInstrumentCode(text: string) {
  const found = closing(text);
  return found ? `${found.base}${found.marks}` : text;
}

const bare = (name: string) => name.replaceAll("**", "");

/** Each base name's codes in the order the handoff writes them. */
function codesByName(tables: readonly Table[]) {
  const codes = new Map<string, string[]>();
  for (const { headers, rows } of tables)
    for (const text of [headers, ...rows.map(({ cells }) => cells)].flat()) {
      const found = closing(text);
      if (!found) continue;
      const known = codes.get(bare(found.base)) ?? [];
      if (!known.includes(found.code)) codes.set(bare(found.base), [...known, found.code]);
    }
  return codes;
}

/**
 * One column's (or the header row's) names as drawn. Two names that differ only by their code, or
 * from a name the column also writes without one, are told apart by their place (" · 2"), so rows
 * and chart points keyed by name never merge.
 */
function drawnList(values: readonly string[], codes: ReadonlyMap<string, string[]>) {
  const plain = new Set(values.filter((text) => !closing(text)).map(bare));
  return values.map((text) => {
    const found = closing(text);
    if (!found) return text;
    const name = bare(found.base);
    const place = (codes.get(name)?.indexOf(found.code) ?? 0) + (plain.has(name) ? 2 : 1);
    return `${found.base}${place > 1 ? ` · ${String(place)}` : ""}${found.marks}`;
  });
}

function drawnTable(table: Table, codes: ReadonlyMap<string, string[]>): Table {
  if (!codes.size) return table;
  const headers = drawnList(table.headers, codes);
  const rows = table.rows.map(({ line, cells }) => ({ line, cells: [...cells] }));
  const width = Math.max(0, ...rows.map(({ cells }) => cells.length));
  for (let column = 0; column < width; column += 1) {
    const drawn = drawnList(
      rows.map(({ cells }) => cells[column] ?? ""),
      codes,
    );
    rows.forEach(({ cells }, at) => {
      if (column < cells.length) cells[column] = drawn[at] ?? "";
    });
  }
  return { ...table, headers, rows };
}

const tablesOf = (sections: readonly Section[]) =>
  sections.flatMap(({ blocks }) =>
    blocks.filter((block): block is Table => block.type === "table"),
  );

const WRITTEN = Symbol("written handoff");
type Drawn = OutputEntry & { [WRITTEN]?: OutputEntry };
const drawnEntries = new WeakMap<OutputEntry, OutputEntry>();

/** The handoff as it was written: what Evidence and the trace drawer read. */
export const writtenEntry = (entry: OutputEntry) => (entry as Drawn)[WRITTEN] ?? entry;

function read(entry: OutputEntry): OutputEntry {
  const codes = codesByName(tablesOf(entry.sections));
  if (!codes.size) return entry;
  const sections = entry.sections.map((section) => ({
    ...section,
    blocks: section.blocks.map((block) =>
      block.type === "table" ? drawnTable(block, codes) : block,
    ),
  }));
  const drawn: Drawn = { ...entry, sections, [WRITTEN]: entry };
  return drawn;
}

/** The handoff as the pages draw it: the same object for a handoff already drawn or with no code. */
export function drawnEntry(entry: OutputEntry): OutputEntry {
  if (writtenEntry(entry) !== entry) return entry;
  const known = drawnEntries.get(entry) ?? read(entry);
  drawnEntries.set(entry, known);
  return known;
}

/** A section and one of its blocks as written, by their handoff lines; rows keep their selection. */
export function writtenPlace(entry: OutputEntry, section: Section, block: Block) {
  const written = writtenEntry(entry);
  if (written === entry) return { entry, section, block };
  const tables = new Map(tablesOf(written.sections).map((table) => [table.line, table]));
  const restore = (item: Block): Block => {
    const source = item.type === "table" ? tables.get(item.line) : undefined;
    if (item.type !== "table" || !source) return item;
    const rows = new Map(source.rows.map((row) => [row.line, row]));
    return { ...item, headers: source.headers, rows: item.rows.map((r) => rows.get(r.line) ?? r) };
  };
  return {
    entry: written,
    section: { ...section, blocks: section.blocks.map(restore) },
    block: restore(block),
  };
}

type Entries = {
  entries: OutputEntry[];
  modules: { outputs: OutputEntry[] }[];
  lead?: OutputEntry | undefined;
};

/** A run's view with every handoff read through `read`. */
function viewThrough<View extends Entries>(view: View, read: (entry: OutputEntry) => OutputEntry) {
  if (view.entries.every((entry) => read(entry) === entry)) return view;
  return {
    ...view,
    entries: view.entries.map(read),
    modules: view.modules.map((module) => ({ ...module, outputs: module.outputs.map(read) })),
    lead: view.lead && read(view.lead),
  };
}

export const drawnView = <View extends Entries>(view: View) => viewThrough(view, drawnEntry);
export const writtenView = <View extends Entries>(view: View) => viewThrough(view, writtenEntry);
