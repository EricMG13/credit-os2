import { expect, it } from "vitest";
import { basisTag } from "./basisTag";
import { creditTemperature, signColour } from "./creditColour";
import cases from "./creditColour.cases.json";

it.each(cases as [Parameters<typeof creditTemperature>[0], string | null, string][])(
  "colours %s %s as %s",
  (metric, value, expected) => {
    expect(creditTemperature(metric, value)).toBe(expected);
  },
);

it("uses admin bands where supplied and defaults for the other metrics", () => {
  const bands = { netLeverage: { risk: "higher", warm: "6", hot: "6.5" } } as const;
  expect(creditTemperature("netLeverage", "6.53", bands)).toBe("hot");
  expect(creditTemperature("grossLeverage", "6.53", bands)).toBe("warm");
  expect(
    creditTemperature("netLeverage", "6.53", { netLeverage: { ...bands.netLeverage, hot: "5" } }),
  ).toBe("none");
});

it.each([
  ["0.000000000001", "text-pastel-blue-ink"], // O-25
  ["(0.01)", "text-worse-mark"],
  ["-0.0", "text-text-secondary"],
  [null, "text-text-secondary"],
])("uses model sign colour for %s", (value, expected) => {
  expect(signColour(value)).toBe(expected);
});

it.each([
  ["LTM reported EBITDA over LTM cash interest for debt 776; calculation C34", "Reported"],
  ["Net debt / adjusted EBITDA", "Adjusted"],
  ["Covenant-defined EBITDA", "Covenant"],
  ["Pro forma for the acquisition", "PF"],
  ["Run-rate basis", "RR"],
  ["Legal & covenants (CP-4); calculation A10", null],
  ["Reported EBITDA and adjusted EBITDA", null],
  ["Reported", "Reported"],
  ["Adjusted basis not available", null],
  ["Not a pro forma basis", null],
  ["Basis not established", null],
  [null, null],
])("reads the written basis %s", (written, expected) => {
  expect(basisTag(written)).toBe(expected);
});
