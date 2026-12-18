const MONEY_UNIT = /^(USD|US\$|[A-Z]{3})(?: millions?|m)$/;

/** Codes the desk writes as money that are not ISO 4217 (CNH is the offshore yuan, which Intl omits). */
const DESK_MONEY_CODES = new Set(["CNH"]);

let isoCurrencies: Set<string> | undefined;

/**
 * Documented fallback for old browsers: without `Intl.supportedValuesOf` any three-capital code
 * that matches MONEY_UNIT counts as money (the behaviour before WEBAPP-Q-007), so the app loads.
 */
function isCurrencyCode(code: string) {
  if (DESK_MONEY_CODES.has(code)) return true;
  if (typeof Intl.supportedValuesOf !== "function") return true;
  isoCurrencies ??= new Set(Intl.supportedValuesOf("currency"));
  return isoCurrencies.has(code);
}

/** The code of a money unit: `US$` or an ISO 4217 currency, so "BTU millions" is no currency. */
export function moneyCode(unit?: string | null) {
  const code = unit ? MONEY_UNIT.exec(unit)?.[1] : undefined;
  return code === "US$" || (code && isCurrencyCode(code)) ? code : undefined;
}

export const currencySymbol = (code: string) =>
  new Intl.NumberFormat("en-US", {
    style: "currency",
    currency: code === "US$" ? "USD" : code,
  })
    .formatToParts(0)
    .find((part) => part.type === "currency")?.value ?? code;

/** A currency symbol before the figure, with a space when the symbol is a letter ("CHF 5m"). */
export function symbolFigure(sign: string, code: string, figure: string) {
  const symbol = currencySymbol(code);
  return `${sign}${symbol}${/\p{L}$/u.test(symbol) ? " " : ""}${figure}m`;
}
