import { displayNumber } from "@/utils/displayNumber";
import { moneyCode } from "@/utils/moneyNotation";
import { lenderMoney } from "./forecastLenderRows";
import { word } from "./visualData";

const DECIMAL = /^-?\d+(?:\.\d+)?$/u;

/** Extract a cell's exact numeric/string representation cleanly across string and finite-number payloads. */
export function exactValueText(value: unknown): string {
  if (typeof value === "string") return value.trim();
  if (typeof value === "number" && Number.isFinite(value)) return String(value);
  return "";
}

function finiteDecimal(text: string): string {
  const normalized = text.replaceAll("−", "-").replace(/,/gu, "").trim();
  return DECIMAL.test(normalized) && Number.isFinite(Number(normalized)) ? normalized : "";
}

function suffixNumber(shown: string, pattern: RegExp): string {
  const raw = pattern.exec(shown)?.[1] ?? "";
  return raw ? finiteDecimal(raw) : "";
}

function isFractionScale(numericExact: string, pctStr: string): boolean {
  if (!numericExact) return false;
  const exactVal = Number(numericExact);
  const pctVal = Number(pctStr);
  if (!Number.isFinite(exactVal) || !Number.isFinite(pctVal)) return false;
  if (exactVal === 0 || pctVal === 0) return false;
  const errFrac = Math.abs(exactVal * 100 - pctVal);
  const errPct = Math.abs(exactVal - pctVal);
  return errFrac < errPct && errFrac <= Math.max(0.05, Math.abs(pctVal) * 0.01);
}

function formatSuffixedValue(shown: string, numericExact: string): string | null {
  const mult = suffixNumber(shown, /^(-?[\d,]+(?:\.\d+)?)\s*x$/iu);
  if (mult) return displayNumber(numericExact || mult, "x", "table");
  const pct = suffixNumber(shown, /^(-?[\d,]+(?:\.\d+)?)\s*%$/u);
  if (pct) {
    if (isFractionScale(numericExact, pct)) return displayNumber(numericExact, "fraction", "table");
    return displayNumber(numericExact || pct, "%", "table");
  }
  const bps = suffixNumber(shown, /^(-?[\d,]+(?:\.\d+)?)\s*bps$/iu);
  if (bps) return displayNumber(numericExact || bps, "bps", "table");
  return null;
}

export type FormattedCellResult = {
  display: string;
  exactForTitle: string;
  setExactIfOmitted?: string;
};

/**
 * Format a numeric value cell via `displayNumber` (`D-18`), handling string and finite number
 * `cell.exact`, preserving non-finite values untouched, and keeping unrounded source text for
 * tooltips / Trace.
 */
export function formatForecastCellValue({
  cell,
  kind,
  reportingUnit,
  scaleThousandsToMillions = false,
  requireExplicitValueStatus = true,
}: {
  cell: Record<string, unknown> | undefined;
  kind?: string;
  reportingUnit: string;
  scaleThousandsToMillions?: boolean;
  requireExplicitValueStatus?: boolean;
}): FormattedCellResult {
  if (!cell) return { display: "", exactForTitle: "" };
  const status = word(cell.status);
  if (requireExplicitValueStatus ? status !== "value" : status !== "" && status !== "value") {
    return { display: word(cell.display), exactForTitle: exactValueText(cell.exact) };
  }
  const rawExact =
    typeof cell.exact === "number"
      ? String(cell.exact)
      : typeof cell.exact === "string"
        ? cell.exact.trim()
        : "";
  const shown = word(cell.display);
  const numericExact = rawExact ? finiteDecimal(rawExact) : "";
  // Keep explicit non-finite or non-numeric exact values untouched (e.g. non-finite overflow guards).
  if (rawExact !== "" && !numericExact) {
    return { display: shown, exactForTitle: rawExact };
  }

  let formatted = shown;
  if (kind === "money") {
    const candidate = numericExact || finiteDecimal(shown);
    if (candidate) {
      if (scaleThousandsToMillions) {
        const amount = lenderMoney(candidate, reportingUnit);
        if (amount) formatted = displayNumber(amount.exact, amount.unit, "table");
      } else if (moneyCode(reportingUnit)) {
        formatted = displayNumber(candidate, reportingUnit, "table");
      }
    }
  } else if (kind === "percent") {
    if (numericExact) {
      formatted = displayNumber(numericExact, "fraction", "table");
    } else {
      const pct = suffixNumber(shown, /^(-?[\d,]+(?:\.\d+)?)\s*%$/u);
      if (pct) formatted = displayNumber(pct, "%", "table");
    }
  } else if (kind === "multiple") {
    const mult = numericExact || suffixNumber(shown, /^(-?[\d,]+(?:\.\d+)?)\s*x$/iu);
    if (mult) formatted = displayNumber(mult, "x", "table");
  } else if (kind === "bps") {
    const bps = numericExact || suffixNumber(shown, /^(-?[\d,]+(?:\.\d+)?)\s*bps$/iu);
    if (bps) formatted = displayNumber(bps, "bps", "table");
  } else {
    formatted = formatSuffixedValue(shown, numericExact) ?? shown;
  }

  const changedFromShown = formatted !== shown && shown !== "";
  return {
    display: formatted,
    exactForTitle: numericExact || (changedFromShown ? shown : ""),
    ...(cell.exact === undefined && changedFromShown ? { setExactIfOmitted: shown } : {}),
  };
}
