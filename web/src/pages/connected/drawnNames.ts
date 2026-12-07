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

/** Removes a closing instrument code from a display name. */
export function withoutInstrumentCode(text: string) {
  const found = closing(text);
  return found ? `${found.base}${found.marks}` : text;
}

/** RV captions may contain a raw FIGI even when no display name precedes it. */
export function withoutRvInstrumentCode(text: string) {
  return withoutInstrumentCode(text)
    .replace(/(?:\s*[/,]\s*)?\bBBG[A-Z0-9]{9}\b/g, "")
    .trim();
}

const INSTRUMENT_CODE = String.raw`(?:BL\d+(?: Corp)?|I\d+US(?: Index)?)`;
const INSTRUMENT_JOIN = String.raw`(?: / |, )`;
// Keep sentence punctuation and codes that have another instrument on either side.
const PROSE_SUFFIX = new RegExp(
  String.raw`(?:${INSTRUMENT_JOIN}(?<!\b${INSTRUMENT_CODE}${INSTRUMENT_JOIN})${INSTRUMENT_CODE}|(?<=\bsheet) BL\d+ Corp)(?!${INSTRUMENT_JOIN}${INSTRUMENT_CODE}\b)(?=[.,;)]|$)`,
  "g",
);

export function withoutProseInstrumentCodes(text: string) {
  return withoutInstrumentCode(text).replace(PROSE_SUFFIX, "");
}

const bare = (name: string) => name.replaceAll("**", "");

const keyOf = (name: string, code: string) => JSON.stringify([bare(name), code]);

/**
 * The place (" · 2") each coded name is drawn with, decided over the whole handoff, so one written
 * name draws one way in every table (joins by name keep their row) and no coded name draws as a
 * name written or drawn elsewhere in it.
 */
function placesOf(tables: readonly Table[]) {
  const texts = tables.flatMap(({ headers, rows }) => [
    ...headers,
    ...rows.flatMap(({ cells }) => cells),
  ]);
  const taken = new Set(texts.filter((text) => !closing(text)).map(bare));
  const places = new Map<string, string>();
  for (const text of texts) {
    const found = closing(text);
    if (!found || places.has(keyOf(found.base, found.code))) continue;
    const name = bare(found.base);
    let place = "";
    for (let next = 2; taken.has(`${name}${place}`); next += 1) place = ` · ${String(next)}`;
    taken.add(`${name}${place}`);
    places.set(keyOf(found.base, found.code), place);
  }
  return places;
}

function drawnTable(table: Table, places: ReadonlyMap<string, string>): Table {
  const draw = (text: string) => {
    const found = closing(text);
    if (!found) return text;
    return `${found.base}${places.get(keyOf(found.base, found.code)) ?? ""}${found.marks}`;
  };
  return {
    ...table,
    headers: table.headers.map(draw),
    rows: table.rows.map(({ line, cells }) => ({ line, cells: cells.map(draw) })),
  };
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
  const places = placesOf(tablesOf(entry.sections));
  if (!places.size) return entry;
  const sections = entry.sections.map((section) => ({
    ...section,
    blocks: section.blocks.map((block) =>
      block.type === "table" ? drawnTable(block, places) : block,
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
