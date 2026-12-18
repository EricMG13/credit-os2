import { expect, it } from "vitest";
import { amount } from "./visualData";

// REPORTS-Q-008: the unit may sit outside the accounting brackets, as overview/read.ts reads it.
it("reads a bracketed negative whose unit follows the bracket", () => {
  expect(amount("(5.0)%", "%")).toBe(-5);
  expect(amount("(5.0)x", "x")).toBe(-5);
  expect(amount("(5.0)", "%")).toBe(-5);
  expect(amount("(5.0)%", "x")).toBeNull();
  expect(amount("–5.0", "%")).toBeNull();
});
