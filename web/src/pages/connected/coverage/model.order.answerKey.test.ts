// K-ORD, order and identity of instruments (phase-c-plan.md 3.11 and 6.2), items 1 and 3.
// Item 2 is K-S1 case `u`, in tests/fixtures/coverage/membership.cases.json (C5c). Expected values
// are worked by hand from the plan, never read from production output. Both items fail first:
// `bySenior` ends on `a.line - b.line` (model.ts:123) and `marketPosition`'s key is
// `${issuer}#${line}` (model.ts:214).
import { describe, expect, it } from "vitest";
import { allColumns, dmMark, groupOf, rowsOf, shownIn } from "./model";
import { build, instrument } from "./replyFixture";

const dm = (text: string) => ({ text, unit: "bps" });

/** The grid's 3Y DM cell for one issuer, as the grid draws it. */
function dmCell(data: ReturnType<typeof build>, key: string): string {
  const group = groupOf(data.periodGroups, null);
  if (!group) throw new Error("the fixture lacks a period group");
  const row = rowsOf(data, group).find((item) => item.issuer.key === key);
  const column = allColumns(data).find((item) => item.id === "mkt:dm");
  if (!row || !column) throw new Error("the fixture lacks the row or the column");
  return shownIn(data, row, column).text;
}

describe("K-ORD 1. the 3Y pick breaks a tie by book order, not by line (3.11)", () => {
  it("equal seniority, tenor and size: the earlier row in market.instruments, though its line is larger", () => {
    // x: first in the reply {tab software, line 40} DM 300; second {tab telecoms, line 3} DM 500.
    const data = build(["x"], [], {
      instruments: [
        instrument("x", 40, { tab: "software", size: { text: "500" }, dm: dm("300") }),
        instrument("x", 3, { tab: "telecoms", size: { text: "500" }, dm: dm("500") }),
      ],
    });
    expect(dmCell(data, "x")).toBe("300bps");
    expect(dmMark(data, "x").held?.dm.text).toBe("300");
  });

  it("(pin) the other book order gives the other row (the rule is the position, not the tab)", () => {
    const data = build(["x"], [], {
      instruments: [
        instrument("x", 3, { tab: "telecoms", size: { text: "500" }, dm: dm("500") }),
        instrument("x", 40, { tab: "software", size: { text: "500" }, dm: dm("300") }),
      ],
    });
    expect(dmCell(data, "x")).toBe("500bps");
  });
});

describe("K-ORD 3. a market-group member is identified by issuer, tab and line (3.11)", () => {
  it("two rows of one issuer with the same line on two tabs: the target is its own pick's distance", () => {
    // x: {software, line 5, size 100} DM 300 and {telecoms, line 5, size 200} DM 900; y, z, w one each,
    // DM 600, 700, 650; all 1L, "3 to 5 years", "B", "USD". x's pick is the telecoms row (the larger
    // size). The group is 300, 600, 650, 700, 900: median 650, so 900 is +250 (hand-worked).
    const data = build(["x", "y", "z", "w"], [], {
      instruments: [
        instrument("x", 5, { tab: "software", size: { text: "100" }, dm: dm("300") }),
        instrument("x", 5, { tab: "telecoms", size: { text: "200" }, dm: dm("900") }),
        instrument("y", 1, { tab: "telecoms", dm: dm("600") }),
        instrument("z", 1, { tab: "telecoms", dm: dm("700") }),
        instrument("w", 1, { tab: "telecoms", dm: dm("650") }),
      ],
    });
    const mark = dmMark(data, "x");
    expect(mark.held?.dm.text).toBe("900");
    expect(mark.place?.text).toBe("+250bps vs median of 5 (1L · 3–5y · B), computed");
    expect(mark.place?.sign).toBe(1);
    expect(mark.why).toBeNull();
    expect(dmCell(data, "x")).toBe("900bps");
  });
});
