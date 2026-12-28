import { decimalMagnitude, decimalText, halfUp, readDecimal, tenTo } from "./decimalText";
import { moneyCode, symbolFigure } from "./moneyNotation";

export type NumberContext = "inline" | "table" | "grid";

export const MISSING =
  /^(?:[-–—]|not (?:stated|reported|supplied|available|calculated|calculable|applicable)(?::.*)?)?$/i;

const percentage = (unit: string) => /^(?:%|percent|percentage)$/i.test(unit);
const multiple = (unit: string) => /^x$/i.test(unit);
export const fractionUnit = (unit: string) => /^fraction$/i.test(unit);

function precision(unit: string, monetary: boolean) {
  if (monetary || /^bps?$/i.test(unit)) return 0;
  if (multiple(unit)) return 2;
  if (percentage(unit) || fractionUnit(unit)) return 1;
  return null;
}

function withSuffix(figure: string, unit: string, code: string | undefined) {
  if (code) return symbolFigure("", code, figure);
  if (fractionUnit(unit) || percentage(unit)) return `${figure}%`;
  if (multiple(unit)) return `${figure}x`;
  if (/^bps?$/i.test(unit)) return `${figure}bps`;
  return unit ? `${figure} ${unit}` : figure;
}

/** A formatted magnitude with its negative mark, in the convention of its display surface. */
export function displayMinus(magnitude: string, context: NumberContext) {
  return context === "inline" ? `–${magnitude}` : `(${magnitude})`;
}

/** Display notation only. Input must be the written text; do not use the result as a key. */
export function displayNumber(
  written: string | null | undefined,
  unit?: string | null,
  context: NumberContext = "inline",
): string {
  const text = written?.trim() ?? "";
  if (MISSING.test(text)) return "–";
  const value = readDecimal(text);
  if (!value) return written ?? text;
  const label = unit?.trim() ?? "";
  const code = moneyCode(label);
  const places = value.places - (fractionUnit(label) ? 2 : 0);
  const kept = precision(label, code !== undefined) ?? places;
  const magnitude = decimalMagnitude(value.n);
  const cut = places - kept;
  const rounded = cut > 0 ? halfUp(magnitude, tenTo(cut)) : magnitude * tenTo(-cut);
  const tiny = rounded === 0n && magnitude !== 0n;
  const figure = withSuffix(decimalText(tiny ? 1n : rounded, kept, true), label, code);
  const display = tiny ? `<${figure}` : figure;
  if (value.n < 0n) return displayMinus(display, context);
  return value.n > 0n && text.startsWith("+") ? `+${display}` : display;
}
