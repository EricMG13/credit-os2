import fc from "fast-check";
import { expect, it } from "vitest";
import cases from "./periodLabel.cases.json";
import { periodLabel, type PeriodNotation } from "./periodLabel";
import { orderPeriods } from "./periodOrder";

const answerKey = cases as [string, PeriodNotation | null, string][];

it.each(answerKey)("draws %s (%j) as %s", (written, notation, expected) => {
  expect(periodLabel(written, notation ?? undefined)).toBe(expected);
});

it.each<[string, PeriodNotation, string]>([
  ["Q1 2026E", {}, "Q1-26E"],
  ["1H26F", {}, "H1-26F"],
  ["9M26E", {}, "9M-26E"],
  ["9M26A", {}, "9M-26"],
  ["Q1 2026 (E)", {}, "Q1-26E"],
  ["Q1 2026 forecast", {}, "Q1-26E"],
  ["Jun 2026E", {}, "Jun-26E"],
  ["PF Q1 2026E", {}, "PF Q1-26E"],
  ["LTM Jun 2026E", {}, "LTM Jun-26E"],
  ["Prior LTM Sep 2025", {}, "Prior LTM Sep-25"],
  ["Prior\u00a0LTM Sep 2025", {}, "Prior LTM Sep-25"],
  ["Prior (LTM) Sep 2025", {}, "Prior LTM Sep-25"],
  ["Prior TTM Sep 2025", {}, "Prior LTM Sep-25"],
  ["Prior\tTTM Sep 2025", {}, "Prior LTM Sep-25"],
  ["PF Prior LTM Sep 2025", {}, "PF Prior LTM Sep-25"],
  ["PF Prior (LTM) Sep 2025", {}, "PF Prior LTM Sep-25"],
  ["NTM Jun 2026", {}, "NTM Jun-26"],
  ["Jun 2026E", { end: "2026-06-30", showEndMonth: true }, "Jun-26E"],
  // A day-precision event or as-of date takes no marker glued to its year.
  ["Guidance 2026-03-31", { kind: "event" }, "31 Mar 2026"],
  ["2026-03-31 forecast", { kind: "as-of" }, "31 Mar 2026"],
  ["Budget 2026-12-31", {}, "Dec-26E"],
])("draws the interim or dated label %s (%j) as %s", (written, notation, expected) => {
  expect(periodLabel(written, notation)).toBe(expected);
});

it("orders the untouched written labels even when a compact label loses an exact date", () => {
  const labels = fc.oneof(
    fc.integer({ min: 1900, max: 2099 }).map((year) => `FY${String(year)}`),
    fc.constantFrom(...answerKey.map(([written]) => written)),
    fc.string(),
  );
  fc.assert(
    fc.property(labels, labels, (a, b) => {
      const original = [a, b];
      const drawn = orderPeriods(
        original.map((written) => ({ written, label: periodLabel(written) })),
        ({ written }) => written,
      );
      const exactly = orderPeriods(original, (written) => written);
      expect(drawn.ordered.map(({ written }) => written)).toEqual(exactly.ordered);
      expect(drawn.gaps.map(({ written }) => written)).toEqual(exactly.gaps);
    }),
  );
});
