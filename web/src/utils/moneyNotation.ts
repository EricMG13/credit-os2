const MONEY_UNIT = /^(USD|US\$|[A-Z]{3})(?: millions?|m)$/;

export const moneyCode = (unit?: string | null) => (unit ? MONEY_UNIT.exec(unit)?.[1] : undefined);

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
