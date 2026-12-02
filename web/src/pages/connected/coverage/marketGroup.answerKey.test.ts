// K-CUR items 1-4, the currency rule of phase-c-plan.md 3.10 (C-S4-T5b-3, the lead): an instrument
// that states no currency (null, "", or only blanks) joins no market group, and two of them do not
// form one. Items 5-10 are the grid and side-panel keys (C5b). Every expected value is worked by
// hand from the points below. `currency: null` does not typecheck until C6 widens
// `MarketPoint.currency` to `string | null` (coverageMath.ts:282); that is expected.
// "(pin)" marks a case that passes today.
import { describe, expect, it } from "vitest";
import { marketGroup, type MarketPoint } from "./coverageMath";

const point = (key: string, currency: string | null, value: string): MarketPoint => ({
  key,
  seniority: "1L",
  seniorityGroup: "1L",
  tenor: "3 to 5 years",
  bucket: "B",
  currency,
  measure: "dm",
  value,
});
const target = (currency: string | null) => ({
  seniority: "1L",
  seniorityGroup: "1L",
  tenor: "3 to 5 years",
  bucket: "B",
  currency,
  measure: "dm",
});

describe("K-CUR 1-4. marketGroup and an instrument with no stated currency", () => {
  it("1. (pin) a null and a blank currency are out of the USD group of three", () => {
    const points = [
      point("u1", "USD", "400"),
      point("u2", "USD", "410"),
      point("u3", "USD", "430"),
      point("n1", null, "500"),
      point("e1", "", "600"),
    ];
    // median of 400, 410, 430 is 410; distances -10, 0, +20
    expect(marketGroup(points, target("USD"))).toEqual({
      count: 3,
      median: "410",
      members: [
        { key: "u1", value: "400", distance: "-10" },
        { key: "u2", value: "410", distance: "0" },
        { key: "u3", value: "430", distance: "20" },
      ],
    });
  });

  it("2. (pin) as the target, a null or an empty currency gives null", () => {
    const points = [
      point("u1", "USD", "400"),
      point("u2", "USD", "410"),
      point("u3", "USD", "430"),
      point("n1", null, "500"),
      point("e1", "", "600"),
    ];
    expect(marketGroup(points, target(null))).toBeNull();
    expect(marketGroup(points, target(""))).toBeNull();
  });

  it("3. (fails first) instruments that all state no currency do not form a group", () => {
    const values = ["400", "410", "430"];
    const allNull = values.map((v, at) => point(`n${String(at)}`, null, v));
    const allEmpty = values.map((v, at) => point(`e${String(at)}`, "", v));
    const mixed = [point("n1", null, "400"), point("n2", null, "410"), point("e1", "", "430")];
    const blank = values.map((v, at) => point(`b${String(at)}`, "  ", v));
    for (const points of [allNull, allEmpty, mixed, blank]) {
      for (const aim of [null, "", "  "]) expect(marketGroup(points, target(aim))).toBeNull();
    }
  });

  it("3. (pin) a blank currency among three is no member of the USD group, and as the target gives null", () => {
    const points = [
      point("u1", "USD", "400"),
      point("u2", "USD", "410"),
      point("u3", "USD", "430"),
      point("b1", "  ", "500"),
    ];
    expect(marketGroup(points, target("  "))).toBeNull();
    expect(marketGroup(points, target("USD"))?.count).toBe(3); // (pin) b1 is not counted
  });

  it("4. (pin) two currencies are two groups", () => {
    const points = [
      point("u1", "USD", "400"),
      point("u2", "USD", "410"),
      point("u3", "USD", "430"),
      point("e1", "EUR", "500"),
      point("e2", "EUR", "510"),
      point("e3", "EUR", "530"),
    ];
    const usd = marketGroup(points, target("USD"));
    expect([usd?.count, usd?.median]).toEqual([3, "410"]);
    const eur = marketGroup(points, target("EUR"));
    expect([eur?.count, eur?.median]).toEqual([3, "510"]);
    expect(eur?.members.map((m) => m.key)).toEqual(["e1", "e2", "e3"]);
  });
});
