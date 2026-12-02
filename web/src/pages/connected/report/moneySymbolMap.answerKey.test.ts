import { describe, expect, it } from "vitest";
import { changeBadge } from "./leads/foundation/earningsDebtGeometry";
import { readCell } from "./leads/kit/numbers";

// Answer key (controller's, item P). Ruling: docs/rulings/2026-11-26-money-unit-symbols.md.
// The one-to-one table: $ USD, CA$ CAD, A$ AUD, £ GBP, € EUR, ¥ JPY; code-only units (CHFm, SEKm)
// and "USD millions" are passed as written. Any other unit draws its change as plain text
// exactly as written: no badge (changeBadge returns null). Expected strings are written by hand:
// revenue 1,000 -> 1,071 between FY2023 and FY2024 is +7.1%.

const values = [
  { label: "FY2023", cell: readCell("1000"), line: null },
  { label: "FY2024", cell: readCell("1071"), line: null },
];
const comparison = { from: "FY2023", to: "FY2024" };
const badge = (unit: string) => changeBadge(values, comparison, unit, "revenue");

describe("the symbol-to-code map is the ruled table, no wider", () => {
  it.each(["$m", "CA$m", "A$m", "£m", "€m", "¥m"])(
    "%s draws a currency-free percentage badge",
    (unit) => {
      expect(badge(unit)?.text).toBe("+7.1% YoY");
    },
  );

  // Controller amendment: US$m is the stored USD unit (2026-11-16 reporting-currency ruling) and is passed as written.
  it.each(["CHFm", "SEKm", "USD millions", "US$m"])(
    "code-only %s is passed as written and draws the badge",
    (unit) => {
      expect(badge(unit)?.text).toBe("+7.1% YoY");
    },
  );

  it.each(["R$m", "HK$m", "kr m", "$bn", "₹m", "₩m", "₽m", "฿m"])(
    "unlisted %s draws no badge (plain text as written)",
    (unit) => {
      expect(badge(unit)).toBeNull();
    },
  );
});
