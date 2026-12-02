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
