// S2 answer key T14 (O-25, REVISED G-27): saturated action blue only on primary actions; links,
// focus ring, current-tab underline and positive figures use pastel-blue-ink.
import { expect, it } from "vitest";
import { signColour } from "./creditColour";

it("colours a positive figure pastel-blue-ink", () => {
  expect(signColour("1.5")).toBe("text-pastel-blue-ink");
});
it("colours a negative figure worse-mark", () => {
  expect(signColour("-1")).toBe("text-worse-mark");
});
it("colours zero text-secondary", () => {
  expect(signColour("0")).toBe("text-text-secondary");
});
