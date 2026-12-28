import { creditTemperature, type CreditBands } from "@/utils/creditColour";
import { decimalText, exactDifference, readDecimal } from "@/utils/decimalText";
import { displayNumber } from "@/utils/displayNumber";
import { moneyCode } from "@/utils/moneyNotation";

export const lenderSections = ["P&L", "Cash flow", "Balance sheet", "Credit stats"];

const publishedSections: Readonly<Record<string, string>> = {
  Revenue: "P&L",
  Profitability: "P&L",
  "Profit and loss": "P&L",
  "Adjusted EBITDA": "P&L",
  "Add-backs to issuer EBITDA": "P&L",
  "Earnings to cash proxy": "Cash flow",
  "Cash and liquidity": "Cash flow",
  Debt: "Balance sheet",
  "Credit metrics": "Credit stats",
};

export function lenderSection(label: string, band: string) {
  if (
    band === "Cash and liquidity" &&
    /^(?:Opening cash|Closing cash|Undrawn facility|Accessible liquidity)$/u.test(label)
  )
    return "Balance sheet";
  return Object.hasOwn(publishedSections, band) ? (publishedSections[band] ?? band) : band;
}

/** Classify only ratios with the cited denominator and basis. A cash proxy is not issuer FCF. */
export function lenderTemperature(
  label: string,
  kind: string | undefined,
  exact: string,
  forecast: boolean,
  bands?: CreditBands,
) {
  if (kind === "multiple") {
    if (/^(?:Gross|Total) leverage \(debt \/ (?:Adj )?EBITDA\)$/u.test(label))
      return creditTemperature("grossLeverage", exact, bands);
    if (/^Net leverage \(net debt \/ (?:Adj )?EBITDA\)$/u.test(label))
      return creditTemperature("netLeverage", exact, bands);
    if (
      /^Interest coverage \((?:Adj )?EBITDA \/ cash interest\)$/u.test(label) ||
      (forecast && /^Interest coverage \((?:Adj )?EBITDA \/ interest\)$/u.test(label))
    )
      return creditTemperature("interestCover", exact, bands);
  }
  if (kind === "percent" && /^FCF \/ (?:closing )?debt$/iu.test(label)) {
    const value = readDecimal(exact);
    if (value) return creditTemperature("fcfDebt", decimalText(value.n, value.places - 2), bands);
  }
  return "none";
}

/** R07 amount rows may publish thousands. Whole millions are display notation only. */
export function lenderMoney(exact: string, unit: string) {
  if (moneyCode(unit)) return { exact, unit };
  const thousands = /^([A-Z]{3}) thousands$/u.exec(unit)?.[1];
  if (!thousands) return null;
  const value = readDecimal(exact);
  return value
    ? { exact: decimalText(value.n, value.places + 3), unit: `${thousands} millions` }
    : null;
}

/** The change between the exact published endpoints, displayed in the corresponding unit. */
export function lenderChange(first: string, last: string, kind: string | undefined, units: string) {
  const exact = exactDifference(last, first);
  if (exact === null) return undefined;
  const delta = readDecimal(exact);
  if (!delta) return undefined;
  if (kind === "money") {
    const money = lenderMoney(exact, units);
    if (!money) return undefined;
    return displayChange(money.exact, money.unit, delta.n);
  }
  const unit = kind === "percent" ? "bps" : kind === "multiple" ? "x" : "";
  if (!unit) return undefined;
  const written = decimalText(delta.n, delta.places - (unit === "bps" ? 4 : 0));
  return displayChange(written, unit, delta.n);
}

function displayChange(written: string, unit: string, sign: bigint) {
  return {
    display: displayNumber(sign > 0n ? `+${written}` : written, unit, "table"),
    sign: sign > 0n ? "positive" : sign < 0n ? "negative" : "zero",
  } as const;
}
