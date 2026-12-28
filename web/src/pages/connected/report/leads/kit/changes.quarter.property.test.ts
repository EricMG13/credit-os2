import fc from "fast-check";
import { describe, expect, it } from "vitest";
import { changeBetween, changePeriodLabel } from "./changes";

const side = (period: string, cell: string, unit = "$m") => ({ period, cell, unit });

/** Digits of a plain decimal scaled to an integer at `scale` places, by string arithmetic. */
const scaled = (text: string, scale: number) => {
  const [whole = "0", fraction = ""] = text.replace("-", "").split(".");
  const value = BigInt(whole + fraction.padEnd(scale, "0"));
  return text.startsWith("-") ? -value : value;
};

/** The exact `to − from`, written at the finer of the two cells' decimal places. */
function expectedDifference(from: string, to: string) {
  const places = Math.max(from.split(".")[1]?.length ?? 0, to.split(".")[1]?.length ?? 0);
  const diff = scaled(to, places) - scaled(from, places);
  const digits = (diff < 0n ? -diff : diff).toString().padStart(places + 1, "0");
  const whole = digits.slice(0, digits.length - places);
  const text = places > 0 ? `${whole}.${digits.slice(digits.length - places)}` : whole;
  return diff < 0n ? `-${text}` : text;
}

const decimal = fc
  .tuple(
    fc.boolean(),
    fc.integer({ min: 0, max: 999999 }),
    fc.integer({ min: 0, max: 9999 }),
    fc.integer({ min: 0, max: 4 }),
  )
  .map(([negative, whole, fraction, places]) => {
    const tail = String(fraction).padStart(4, "0").slice(0, places);
    const text = places > 0 ? `${String(whole)}.${tail}` : String(whole);
    return negative && /[1-9]/.test(text) ? `-${text}` : text;
  });

const quarter = fc.record({
  year: fc.integer({ min: 1990, max: 2060 }),
  q: fc.integer({ min: 1, max: 4 }),
});
type Form = 0 | 1 | 2;
const form = fc.constantFrom<Form>(0, 1, 2);
/** One quarter written in one of the three forms: `Q3 2024`, `2024-Q3`, `Q3 FY2024`. */
const label = (at: { year: number; q: number }, written: Form = 0) => {
  const [q, year] = [String(at.q), String(at.year)];
  return written === 0 ? `Q${q} ${year}` : written === 1 ? `${year}-Q${q}` : `Q${q} FY${year}`;
};
const next = ({ year, q }: { year: number; q: number }) =>
  q === 4 ? { year: year + 1, q: 1 } : { year, q: q + 1 };

describe("changeBetween on quarters", () => {
  it("is the exact decimal difference of consecutive quarters", () => {
    fc.assert(
      fc.property(quarter, form, decimal, decimal, (at, written, from, to) => {
        const change = changeBetween(
          side(label(at, written), from),
          side(label(next(at), written), to),
        );
        expect(change?.text).toBe(expectedDifference(from, to));
        expect(change?.stated).toBe(false);
      }),
    );
  });

  it("is null for quarters that are not consecutive", () => {
    fc.assert(
      fc.property(
        quarter,
        form,
        fc.constantFrom(2, 3, 5, 6, 7, 8, 9, 10, 11, 12),
        decimal,
        decimal,
        (at, written, gap, a, b) => {
          let later = at;
          for (let step = 0; step < gap; step += 1) later = next(later);
          expect(
            changeBetween(side(label(at, written), a), side(label(later, written), b)),
          ).toBeNull();
          expect(
            changeBetween(side(label(later, written), a), side(label(at, written), b)),
          ).toBeNull();
        },
      ),
    );
  });

  it("is null for consecutive quarters written in two different forms", () => {
    fc.assert(
      fc.property(quarter, form, form, decimal, decimal, (at, first, second, a, b) => {
        fc.pre(first !== second);
        expect(
          changeBetween(side(label(at, first), a), side(label(next(at), second), b)),
        ).toBeNull();
        expect(changePeriodLabel(label(at, first), label(next(at), second))).not.toBe("QoQ");
      }),
    );
  });

  it("is null between a quarter and a fiscal year", () => {
    fc.assert(
      fc.property(quarter, decimal, decimal, (at, a, b) => {
        expect(changeBetween(side(label(at), a), side(`FY${String(at.year + 1)}`, b))).toBeNull();
        expect(changeBetween(side(`FY${String(at.year)}`, a), side(label(at), b))).toBeNull();
      }),
    );
  });

  it("is null between different units", () => {
    fc.assert(
      fc.property(quarter, decimal, decimal, (at, a, b) => {
        expect(changeBetween(side(label(at), a, "$m"), side(label(next(at)), b, "x"))).toBeNull();
      }),
    );
  });

  it("crosses a year end: Q4 2024 to Q1 2025", () => {
    expect(changeBetween(side("Q4 2024", "100.5"), side("Q1 2025", "98.25"))).toMatchObject({
      text: "-2.25",
      stated: false,
      sign: -1,
    });
  });
});

describe("quarter forms", () => {
  it.each([
    ["Q4 FY2024", "Q1 2025"],
    ["Q4 2024", "Q1 FY2025"],
    ["2024-Q4", "Q1 2025"],
    ["Q4 2024", "2025-Q1"],
  ])("C-S2-OI1: draws no change and no QoQ between %s and %s", (from, to) => {
    expect(changeBetween(side(from, "1"), side(to, "2"))).toBeNull();
    expect(changePeriodLabel(from, to)).not.toBe("QoQ");
  });
});
