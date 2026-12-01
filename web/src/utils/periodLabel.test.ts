import fc from "fast-check";
import { expect, it } from "vitest";
import cases from "./periodLabel.cases.json";
import { periodLabel, type PeriodNotation } from "./periodLabel";
import { orderPeriods } from "./periodOrder";

const answerKey = cases as [string, PeriodNotation | null, string][];

it.each(answerKey)("draws %s (%j) as %s", (written, notation, expected) => {
  expect(periodLabel(written, notation ?? undefined)).toBe(expected);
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
