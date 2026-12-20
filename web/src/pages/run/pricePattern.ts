/** Shared currency and run-pricing patterns excluded from UI prose and record tables (ruling 2026-12-16, coverage/F-5). */
export const PRICE_CURRENCY_SOURCE = "\\p{Sc}\\s*\\d|\\b(?:USD|EUR|GBP|CAD|AUD|JPY)\\s*\\d";

/** Shared price, spend, cap, fee and charge keywords (used in run prose, record tables, and testkit). */
export const PRICE_CORE_WORDS_SOURCE =
  "cap(?:s|ped)?|budget|spend(?:s|ing)?|costs?|paid|fees?|charg(?:es?|ed)";

/** Full price-word pattern for record tables and the no-price testkit (includes unrestricted prices/pricing). */
export const PRICE_PATTERN = new RegExp(
  `\\b(?:${PRICE_CORE_WORDS_SOURCE}|spent|prices?|pricing)\\b|${PRICE_CURRENCY_SOURCE}`,
  "iu",
);

/** Global variant of `PRICE_PATTERN` for collecting every match in rendered text. */
export const PRICE_PATTERN_GLOBAL = new RegExp(PRICE_PATTERN.source, "giu");
