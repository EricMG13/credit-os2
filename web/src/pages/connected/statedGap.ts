/**
 * A cell a module wrote as a stated gap: `Not supplied:`, `Not calculable:` or `Not applicable:`
 * (any letter case) and then its reason. Mirrors `READER_STATED_GAP` in
 * src/deploy_workflow/credit_os/handoff_fields.py for ASCII and common BMP text;
 * tests/fixtures/stated-gap/cases.json holds the cases both languages are checked against. Known
 * Unicode differences: `i`-flag case folding of ſ and ı, and BOM, \x1c-\x1f and \x85 as `\s`
 * (JavaScript and Python disagree on which count as whitespace).
 */
export const STATED_GAP_CELL = /^(?:Not supplied|Not calculable|Not applicable):\s*\S/i;

/**
 * The exact, case-sensitive `Not supplied:` that text cells needing a stated name use: other words
 * (`Not calculable: x`) are names there. Mirrors Python `STATED_GAP` in handoff_fields.py.
 */
export const STATED_GAP_EXACT = /^Not supplied:\s*\S/;

const WORDS = /^(Not supplied|Not calculable|Not applicable):\s*(\S[\s\S]*)$/i;

/** A stated-gap cell's lead words and reason, both as the module wrote them; null for any other cell. */
export const statedGapWords = (cell: string) => {
  const match = WORDS.exec(cell);
  return match ? { words: match[1] ?? "", reason: match[2] ?? "" } : null;
};

/** The reason a stated-gap cell gives, in the module's words; null for any other cell. */
export const statedGapReason = (cell: string) => statedGapWords(cell)?.reason ?? null;
