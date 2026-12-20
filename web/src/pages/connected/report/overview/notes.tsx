import { ArrowRight } from "@untitledui/icons";
import { Button } from "@/components/base/buttons/button";
import { containsReference } from "../../publishedReport";
import type { SourceTable } from "../../visuals/visualData";
import type { Cell } from "./figureData";
import { Reason, readerReason } from "./reason";

/**
 * A note a figure draws: an optional lead the page writes ("FY2027: "), then the module's words,
 * closed with `end` when the page composed the sentence. `line` is where the handoff wrote them.
 */
export type Note = { lead?: string; text: string; line?: number; end?: string };

/** Where a note's reason is read in Evidence, by the handoff line it was written on. */
export type NoteHref = (line?: number) => string | undefined;

const sentence = (words: string, end: string) =>
  end && !/[.!?]$/.test(words) ? words + end : words;

/** One note: the lead and the module's words as one sentence, or the lead and a link to Evidence. */
export function NoteText({ note, href }: { note: Note; href: NoteHref }) {
  const words = readerReason(note.text);
  if (words !== null) return <>{`${note.lead ?? ""}${sentence(words, note.end ?? "")}`}</>;
  return (
    <>
      {note.lead}
      <Reason text={note.text} href={href(note.line)} />
    </>
  );
}

/** The notes under a figure, each through the reader rule, set apart by a hairline. */
export function ReasonNotes({ notes, href }: { notes: readonly Note[]; href: NoteHref }) {
  if (!notes.length) return null;
  // Notes that cite a source are read in Evidence. Several of them with no lead of their own
  // would be the same link over and over, so they are one link that says how many there are.
  const cited = notes.filter((note) => !note.lead && readerReason(note.text) === null);
  const together = cited.length > 1;
  const shown = together ? notes.filter((note) => !cited.includes(note)) : notes;
  const to = href(cited[0]?.line);
  const count = `${String(cited.length)} notes on this figure cite a source`;
  return (
    <ul className="mt-auto flex flex-col gap-1.5 border-t border-border-hairline pt-3 text-caption font-normal text-text-small-strong">
      {shown.map((note, at) => (
        <li key={at} className="wrap-anywhere">
          <NoteText note={note} href={href} />
        </li>
      ))}
      {together && (
        <li className="min-w-0">
          {to ? (
            <Button
              // The sentence wraps in a narrow tile; a link on one line would push the page wide.
              className="min-h-8 max-w-full text-left whitespace-normal max-[480px]:min-h-11"
              color="link-gray"
              size="sm"
              href={to}
              iconTrailing={ArrowRight}
            >
              {`${count}: read them in Evidence`}
            </Button>
          ) : (
            `${count}; they are read in Evidence.`
          )}
        </li>
      )}
    </ul>
  );
}

/** A trailing bracketed citation: " (credit_agreement.pdf page 3)", " [E3]", " (CP-4-CALC-01)". */
const TRAILING = /\s*(\([^()]*\)|\[[^\]]*\])$/;
const CITED = (text: string) => containsReference(text) || /^[([]\s*CP-[A-Z0-9]+-/i.test(text);

/**
 * A label or cell a tile draws, through the reader rule: a trailing citation set aside, the rest
 * as `readerReason` reads it; null when what is left still cites a source.
 */
export function readerCell(text: string): string | null {
  let rest = text.trim();
  for (let match = TRAILING.exec(rest); match && CITED(match[1] ?? ""); match = TRAILING.exec(rest))
    rest = rest.slice(0, match.index).trimEnd();
  return readerReason(rest);
}

const TRAILING_LINK = /\s+(?:per|see|from|in|at|on|of|for|and|by|-|–|—)$/i;

/**
 * The readable words of a name that cites a source: the longest leading run of its words the
 * reader rule draws, without a dangling "per" or "see". Null when no word can be drawn.
 */
export function readableWords(text: string): string | null {
  const whole = readerCell(text);
  if (whole !== null) return whole;
  const words = text.trim().split(/\s+/);
  for (let count = words.length - 1; count > 0; count -= 1) {
    const lead = words
      .slice(0, count)
      .join(" ")
      .replace(TRAILING_LINK, "")
      .replace(/[\s,;:(]+$/, "");
    const drawn = lead && readerCell(lead);
    if (drawn) return drawn;
  }
  return null;
}

/** A stated figure's cell as drawn: through the reader rule, else its leading figure alone. */
export const figureText = (text: string) => readerCell(text) ?? text.trim().split(/\s+/)[0] ?? "";

/** A label as drawn: through the reader rule, else what it names, held in Evidence. */
export const labelText = (text: string, what: string) =>
  readerCell(text) ?? `${what} named in Evidence`;

const GAP_WORD = /^(Not (?:supplied|calculated|calculable|applicable))\b/i;
const SHORT_WORD = 16;

/**
 * The word a cell with no figure is drawn with: the module's "Not supplied", "Not calculable", "Not applicable" or "Not calculated";
 * a short word of its own ("n.m."); "Not supplied" for an empty cell; otherwise "No figure", its
 * words then drawn as its reason.
 */
export function gapWord(text: string) {
  const trimmed = text.trim();
  const stated = GAP_WORD.exec(trimmed)?.[1];
  if (stated) return stated.charAt(0).toUpperCase() + stated.slice(1).toLowerCase();
  if (!trimmed) return "Not supplied";
  const words = readerCell(trimmed);
  return words !== null && words === trimmed && words.length <= SHORT_WORD ? words : "No figure";
}

/** The gap word as a reading says it mid-sentence: "not calculated", "no figure", "n.m.". */
export const gapReading = (text: string) => {
  const word = gapWord(text);
  return GAP_WORD.test(word) || word === "No figure" ? word.toLowerCase() : word;
};

/** A cell that is one bare number, signed or not ("0.0755…", "-0.0035…"): a stated value. */
const BARE_NUMBER = /^[-\u2212]?\d[\d,]*(?:\.\d+)?$/u;
const STATED_NOT_DRAWN = "Stated, not drawn";

/**
 * The word a stress cell with no bar is drawn with: `gapWord`'s, except for a value the module
 * states as one bare number in a measure with no unit to place it on a scale, which is stated and
 * not drawn (its full value is in the note beneath), never "No figure".
 */
export function cellWord(cell: Cell) {
  return cell.reason === null && BARE_NUMBER.test(cell.text.trim())
    ? STATED_NOT_DRAWN
    : gapWord(cell.text);
}

/** `cellWord` as a reading says it mid-sentence. */
export function cellReading(cell: Cell) {
  const word = cellWord(cell);
  return word === STATED_NOT_DRAWN ? word.toLowerCase() : gapReading(cell.text);
}

/** The words a cell with no figure stands for, beyond its gap word; null when the word is all. */
export function gapText(cell: Cell) {
  if (cell.reason) return cell.reason;
  const trimmed = cell.text.trim();
  if (!trimmed) return "No value stated";
  return gapWord(trimmed) === trimmed ? null : trimmed;
}

/**
 * The words a stress cell with no bar owes beneath its panel: `gapText`, and for a cell labelled
 * "Stated, not drawn" its value as written, so the label's promise holds for a short bare number.
 */
export const stressNoteText = (cell: Cell) =>
  cellWord(cell) === STATED_NOT_DRAWN ? cell.text.trim() : gapText(cell);

/** Plain notes (a table's own basis notes) as notes with no lead. */
export const plainNotes = (texts: readonly string[]): Note[] => texts.map((text) => ({ text }));

/** The table's own notes on its basis, each once, at the first row that states it, with the index
 * of every row that does. Drawn through `ReasonNotes`, one that cites a source is a link to
 * Evidence. */
export function basisNoteList(table: SourceTable): (Note & { rows: number[] })[] {
  const column = table.headers.findIndex((header) => /^Basis and limitation$/i.test(header));
  if (column < 0) return [];
  const seen = new Map<string, Note & { rows: number[] }>();
  table.rows.forEach((row, at) => {
    const text = (row[column] ?? "").trim();
    if (!text) return;
    const note = seen.get(text);
    if (note) note.rows.push(at);
    else seen.set(text, { text, line: table.rowLines?.[at], rows: [at] });
  });
  return [...seen.values()];
}
