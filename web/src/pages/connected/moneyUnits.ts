import { displayNumber, type NumberContext } from "@/utils/displayNumber";
import { currencySymbol, moneyCode, symbolFigure } from "@/utils/moneyNotation";

const moneyUnitSource = "(USD|US\\$|[A-Z]{3})(?: millions?|m)";
const endsInMoneyUnit = new RegExp(`^(.+) (${moneyUnitSource})$`);

/** Headers that identify a table column containing a currency or unit. */
export const UNIT_HEADER = /^(?:currency|unit|reporting unit|units?|ccy)$/i;

/** A table's cell drawer for its unit columns: a money unit as the currency's symbol ("$m"); any
 * other cell undefined, so the cell is drawn as written. */
export function unitCells(table: { headers: readonly string[] }) {
  const columns = new Set(
    table.headers.flatMap((header, column) => (UNIT_HEADER.test(header.trim()) ? [column] : [])),
  );
  return (column: number, cell: string) => {
    const written = cell.trim();
    const drawn = columns.has(column) ? unitLabel(written) : written;
    return drawn === written ? undefined : drawn;
  };
}

/** Splits a text ending in a money unit ("200 US$m") into its amount and that unit. */
export function splitMoneyUnit(text: string) {
  const match = endsInMoneyUnit.exec(text);
  return match ? { amount: match[1] ?? "", unit: match[2] ?? "" } : null;
}

/** A figure with a unit that is not money: "x" and "%" stay attached, any other unit follows a space. */
const plainUnit = (value: string, unit?: string | null) =>
  unit ? `${value}${/^[x%]$/.test(unit) ? "" : " "}${unit}` : value;

export function unitLabel(unit: string) {
  const code = moneyCode(unit);
  return code ? `${currencySymbol(code)}m` : unit;
}

/** Specify a display context outside Evidence, tracing, or preparation of a download. */
export function withUnit(
  value: string | number | null | undefined,
  unit?: string | null,
  context?: NumberContext,
) {
  if (context) return displayNumber(value == null ? value : String(value), unit, context);
  if (value == null) return "";
  const code = moneyCode(unit);
  if (code) {
    const text = String(value);
    if (!/^[-−]?(\d+|\d{1,3}(,\d{3})+)(\.\d+)?$/.test(text)) return text;
    const [plain = "", fraction] = text.replace(/^[-−]/, "").split(".");
    const integer = plain.replace(/,/g, "");
    const grouped = integer.replace(/\B(?=(\d{3})+$)/g, ",");
    const sign = /^[-−]/.exec(text)?.[0] ?? "";
    return symbolFigure(sign, code, `${grouped}${fraction === undefined ? "" : `.${fraction}`}`);
  }
  return plainUnit(String(value), unit);
}

/**
 * A figure exactly as the module wrote it, with its unit: a money unit and a bare written number
 * draw the symbol before it ("$1,250m", digits never regrouped); any other text takes the unit
 * after it ("n.m. $m"). Pass the raw unit, never a `unitLabel` result.
 */
export function writtenUnit(text: string, unit?: string | null) {
  const code = moneyCode(unit);
  if (!code) return plainUnit(text, unit);
  const bare = /^([-−]?)(\d+|\d{1,3}(?:,\d{3})+)(\.\d+)?$/.exec(text);
  if (!bare) return `${text} ${unitLabel(unit ?? "")}`;
  const [, sign = "", digits = "", fraction = ""] = bare;
  return symbolFigure(sign, code, `${digits}${fraction}`);
}
