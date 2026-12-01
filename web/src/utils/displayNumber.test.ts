import fc from "fast-check";
import { expect, it } from "vitest";
import cases from "./displayNumber.cases.json";
import { displayNumber, type NumberContext } from "./displayNumber";

it.each(cases as [string | null, string | null, NumberContext, string][])(
  "draws %s %s in %s",
  (value, unit, context, expected) => {
    expect(displayNumber(value, unit, context)).toBe(expected);
  },
);

it("rounds random digit strings by the first discarded digit, without losing large integers", () => {
  const digits = fc
    .array(fc.integer({ min: 0, max: 9 }), { minLength: 1, maxLength: 28 })
    .map((xs) => xs.join(""));
  fc.assert(
    fc.property(digits, digits, fc.boolean(), (whole, fraction, negative) => {
      const written = `${negative ? "-" : ""}${whole}.${fraction}`;
      const kept = BigInt(whole + fraction.padEnd(2, "0").slice(0, 2));
      const rounded = kept + (Number(fraction[2] ?? "0") >= 5 ? 1n : 0n);
      const nonzero = /[1-9]/.test(whole + fraction);
      const integer = (rounded / 100n).toLocaleString("en-US");
      const cents = String(rounded % 100n).padStart(2, "0");
      const amount = rounded === 0n && nonzero ? "<0.01x" : `${integer}.${cents}x`;
      expect(displayNumber(written, "x", "table")).toBe(
        negative && nonzero ? `(${amount})` : amount,
      );
    }),
  );
});
