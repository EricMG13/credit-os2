import { displayNumber } from "@/utils/displayNumber";

/** A cell as the RV book reply gives it: the saved text, or null when the book supplies none. */
export type RvCell = string | null;

const LONE_DASH = /^[-–—]$/;

/**
 * True when the RV book supplied no value: null, undefined, blank after trim, a lone dash
 * ("-", "–", "—"), or any spreadsheet error token — text that, trimmed, starts with "#"
 * (`#N/A N/A`, `#N/A Field Not Applicable`, `#NAME?`, `#VALUE!`, `#REF!`, `#DIV/0!`, ...;
 * spec §6.2). A real "0" is supplied.
 */
export function isNotSupplied(written: RvCell | undefined): boolean {
  if (written === null || written === undefined) return true;
  const text = written.trim();
  return text === "" || LONE_DASH.test(text) || text.startsWith("#");
}

/** "–" when not supplied; otherwise `displayNumber(written, unit ?? null, "table")`. */
export function rvCellText(written: RvCell | undefined, unit?: string | null): string {
  if (isNotSupplied(written)) return "–";
  return displayNumber(written, unit ?? null, "table");
}
