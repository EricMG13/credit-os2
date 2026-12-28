import { expect, it } from "vitest";
import { bridgeOf } from "./bridge";

const chart = (amount: string) => ({
  state: "ready" as const,
  descriptor: {} as never,
  table: {
    line: 1,
    headers: ["Step", "Amount", "Reporting unit", "Basis"],
    rows: [
      ["Opening", "900", "US$m", "b"],
      ["EBITDA", amount, "US$m", "b"],
      ["Closing", "570", "US$m", "b"],
    ],
  },
});

// Delivery keeps the module's qualification: the gap's own lead words, never "not supplied".
it.each([
  ["Not calculable: negative EBITDA", "EBITDA is not calculable: negative EBITDA"],
  ["Not applicable: x", "EBITDA is not applicable: x"],
  ["Not supplied: x", "EBITDA is not supplied: x"],
])("states %s as written", (amount, why) => {
  expect(bridgeOf(chart(amount))?.why).toBe(why);
});
