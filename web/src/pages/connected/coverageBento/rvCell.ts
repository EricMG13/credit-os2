import type { RvValue } from "../coverage/rvReply";
import { displayNumber } from "@/utils/displayNumber";

/** True when the RV book supplied no value: the reply's own `missing` token (S6-Q6). S4 decides, the page never re-derives it. */
export function isNotSupplied(value: RvValue): value is Extract<RvValue, { missing: true }> {
  return "missing" in value;
}

/**
 * "–" when not supplied; a number token through `displayNumber(text, unit, "table")`; a text or date
 * token as written.
 */
export function rvCellText(value: RvValue, unit?: string | null): string {
  if (isNotSupplied(value)) return "–";
  if (value.kind === "number") return displayNumber(value.text, unit ?? null, "table");
  return value.text;
}

/** A written figure as Coverage's figure rows give it: the saved text, or null when none. */
export type FigureText = string | null;

const LONE_DASH = /^[-–—]$/;

/**
 * True when a written figure string supplies no value: null, undefined, blank, a lone dash, or a
 * spreadsheet error token (text starting "#"). A real "0" is supplied. This is the string rule of the
 * figure rows; RV book cells are tokens and use `isNotSupplied`.
 */
export function isNotSuppliedText(written: FigureText | undefined): boolean {
  if (written === null || written === undefined) return true;
  const text = written.trim();
  return text === "" || LONE_DASH.test(text) || text.startsWith("#");
}

/** "–" when not supplied; otherwise `displayNumber(written, unit ?? null, "table")`. */
export function figureCellText(written: FigureText | undefined, unit?: string | null): string {
  if (isNotSuppliedText(written)) return "–";
  return displayNumber(written, unit ?? null, "table");
}
