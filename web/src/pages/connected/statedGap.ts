/**
 * A cell a module wrote as a stated gap: `Not supplied:`, `Not calculable:` or `Not applicable:`
 * (any letter case) and then its reason. Mirrors `READER_STATED_GAP` in
 * src/deploy_workflow/credit_os/handoff_fields.py; tests/fixtures/stated-gap/cases.json holds the
 * cases both languages are checked against.
 */
export const STATED_GAP_CELL = /^(?:Not supplied|Not calculable|Not applicable):\s*\S/i;

/** The reason a stated-gap cell gives, in the module's words; null for any other cell. */
export const statedGapReason = (cell: string) =>
  /^(?:Not supplied|Not calculable|Not applicable):\s*(\S.*)$/i.exec(cell)?.[1] ?? null;
