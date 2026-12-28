// Expected labels written by hand from spec 1.2 (money in whole millions, half-up, a minus sign
// outside a table; a multiple at two places; a fraction as a percentage at one) and the section 4
// Downside example "13.05x · +5.55x over 7.50x".
import { expect, it } from "vitest";
import { levelLabel, nearestReference, referenceCaption } from "./downsideReferences";
import type { DownsideReference } from "./downsideReferences";

const reference = (
  metric: DownsideReference["metric"],
  label: string,
  exact: string,
): DownsideReference => ({ metric, label, exact, value: Number(exact), line: 1 });

const zero = reference("fcf", "FCF reaches zero", "0");

it.each([
  [-5.125, "–$5m below $0m"],
  [10, "+$10m over $0m"],
  [0, "at $0m"],
  [15857.572, "+$15,858m over $0m"],
])("draws a money distance of %s as compact money", (value, label) => {
  expect(nearestReference(value, [zero], "Stressed FCF (USD millions)")).toBe(label);
});

it("names the money level and its caption in the measure's money", () => {
  expect(levelLabel(zero, "Stressed FCF (USD millions)")).toBe("$0m");
  expect(referenceCaption(zero, "Stressed FCF (USD millions)")).toBe("FCF reaches zero · $0m");
});

it("keeps a multiple at two places", () => {
  const covenant = reference("net", "Net leverage covenant 7.5x", "7.5");
  expect(nearestReference(13.05, [covenant], "Net leverage (x)")).toBe(
    "+5.55x over 7.50x covenant",
  );
});

it("draws a fraction measure's distance as a percentage, never as a multiple", () => {
  const level = reference("fcf-debt", "FCF reaches zero", "0");
  expect(nearestReference(-0.0347, [level], "FCF / debt (fraction)")).toBe("–3.5% below 0.0%");
});
