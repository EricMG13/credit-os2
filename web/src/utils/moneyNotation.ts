const MONEY_UNIT = /^(USD|US\$|[A-Z]{3})(?: millions?|m)$/;
const ISO_CURRENCIES = new Set(Intl.supportedValuesOf("currency"));

/** The code of a money unit: `US$` or an ISO 4217 currency, so "BTU millions" is no currency. */
export function moneyCode(unit?: string | null) {
  const code = unit ? MONEY_UNIT.exec(unit)?.[1] : undefined;
  return code === "US$" || (code && ISO_CURRENCIES.has(code)) ? code : undefined;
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
