// Answer key S2 L-S2b (C-O10-keys): DESIGN.md's direction table gains "added interest: lower is
// better" and "EBITDA margin: higher is better". A margin not in the table stays ungraded.
import { tone } from "./signal";

describe("tone, the O-10 direction keys", () => {
  it("added interest: lower is better", () => {
    expect(tone("added_interest", "-5")).toBe("better");
    expect(tone("added_interest", "5")).toBe("worse");
  });

  it("EBITDA margin: higher is better", () => {
    expect(tone("ebitda_margin", "1.2")).toBe("better");
    expect(tone("ebitda_margin", "-1.2")).toBe("worse");
  });

  it("another margin is not in the table", () => {
    expect(tone("margin", "1.2")).toBe("none");
  });
});
