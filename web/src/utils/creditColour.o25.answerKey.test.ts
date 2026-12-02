// S2 answer key T14 (O-25): positive figures in text-primary, not saturated blue.
import { expect, it } from "vitest";
import { signColour } from "./creditColour";

it("colours a positive figure text-primary", () => {
  expect(signColour("1.5")).toBe("text-text-primary");
});
it("colours a negative figure worse-mark", () => {
  expect(signColour("-1")).toBe("text-worse-mark");
});
it("colours zero text-secondary", () => {
  expect(signColour("0")).toBe("text-text-secondary");
});
