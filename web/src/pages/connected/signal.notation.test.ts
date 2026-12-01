import { expect, it } from "vitest";
import { changeText } from "./signal";
import cases from "./signal.notation.cases.json";

it.each(cases)("draws $change $unit as $expected", ({ change, unit, expected, ...comparison }) => {
  expect(changeText(change, unit, comparison)).toBe(expected);
});
