// Shared by the "no price anywhere" tests (ruling 2026-12-16, coverage/F-5): what no page may draw
// for any role is a price, a cost estimate, settled spend or a monetary spending cap. Test-only.
const PRICE_WORDS =
  /\b(?:cap(?:s|ped)?|budget|spend(?:s|ing)?|spent|costs?|prices?|pricing|paid)\b|\p{Sc}\s*\d|\b(?:USD|EUR|GBP|CAD|AUD|JPY)\s*\d/giu;

/** Wording the rulings accept: the no-cost test and time spent waiting are not prices. */
const ACCEPTED = /no-cost test|time spent waiting/giu;

/** Every price-like match in `text`, after the accepted wording is set aside. */
export function priceMatches(text: string): string[] {
  return [...text.replace(ACCEPTED, "").matchAll(PRICE_WORDS)].map((m) => m[0]);
}

/** Fails (by returning the matches) when the rendered page draws a price, spend or cap; also a bar named with a figure. */
export function pricesDrawn(root: HTMLElement = document.body): string[] {
  const bars = [...root.querySelectorAll('[role="progressbar"]')].map(
    (bar) => `${bar.getAttribute("aria-label") ?? ""} ${bar.getAttribute("aria-valuetext") ?? ""}`,
  );
  return priceMatches(`${root.textContent} ${bars.join(" ")}`);
}
