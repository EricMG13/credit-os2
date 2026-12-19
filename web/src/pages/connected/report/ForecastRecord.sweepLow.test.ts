import { expect, it } from "vitest";
import { percent } from "./ForecastRecord";

// REPORTS-Q-007: half-up on the written decimal text, not a binary float
// (old code drew 0.12355 as 12.35%).
it("rounds a written share half-up on its decimal text", () => {
  expect(percent("0.12355")).toBe("12.36%");
  expect(percent("0.2")).toBe("20.00%");
  expect(percent("0.00005")).toBe("0.01%");
  expect(percent("1")).toBe("100.00%");
  expect(percent("-0.1")).toBe("n.a.");
});
