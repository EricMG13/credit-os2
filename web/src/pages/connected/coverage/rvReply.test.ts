import { describe, expect, it } from "vitest";
import {
  deskState,
  instrumentStale,
  rvCellOf,
  RV_UNITS,
  sectorAverageBlockOf,
  sectorAverageBlocks,
  sectorOf,
} from "./rvReply";
import { build, CORTAAR_RV, instrument, sectorEntry } from "./replyFixture";

const issuerA = (data: ReturnType<typeof build>) => {
  const found = data.issuers[0];
  if (!found) throw new Error("the fixture has no issuer");
  return found;
};

describe("rvReply, beside K-RV", () => {
  it("marketError wins over a market that is also present", () => {
    const data = { ...build(["a"], []), marketError: "market data unavailable" };
    expect(deskState(data)).toEqual({ kind: "not known", why: "market data unavailable" });
    expect(sectorOf(data, issuerA(data))).toEqual({ kind: "not known" });
    expect(sectorAverageBlocks(data)).toEqual([]);
    expect(instrumentStale(data, instrument("a", 1, { tab: "book", rv: CORTAAR_RV }))).toBe(false);
  });

  it("a desk that is not known yields no cell and no block id", () => {
    const data = { ...build(["a"], []), market: null };
    const row = instrument("a", 1, { tab: "book", rv: CORTAAR_RV });
    expect(rvCellOf(data, row, "Mid 3Y DM")).toBeNull();
    expect(sectorAverageBlockOf(data, issuerA(data))).toBeNull();
  });

  it("a column absent from the tab's headings is drawn under its canonical name", () => {
    const row = instrument("a", 1, { tab: "elsewhere", rv: CORTAAR_RV });
    const data = build(["a"], [], { instruments: [row] });
    expect(rvCellOf(data, row, "Mid 3Y DM")?.header).toBe("Mid 3Y DM");
    expect(rvCellOf(data, row, "Mid 3Y DM")?.stale).toBe(false);
  });

  it("a known sector with no L2 has no sector-mapped average block", () => {
    const data = build(["a"], [], {
      rv: { sectors: { a: sectorEntry({ l2: null, tab: null }) } },
    });
    expect(sectorAverageBlockOf(data, issuerA(data))).toBeNull();
  });

  it("the block units are the approved four", () => {
    expect(RV_UNITS).toEqual({ "Mid 3Y DM": "bps", "3Y DM": "bps", "Mid YTM": "%", YTM: "%" });
  });
});
