// K-RV, the reader's key (phase-c-plan.md 3.2, 3.3 and 6.2; C3-Q5 as ruled by the controller and the lead).
// Inputs are hand-written reply fragments in 3.2's shapes, with S4's words as K6 writes them
// (tests/test_rv_reply_answer_key.py, "K6"). Every expected value is written here from the cited
// line or ruling, never read from production output. Red until C4 builds coverage/rvReply.ts.
import { describe, expect, it } from "vitest";
import {
  deskState,
  figiFlagsOf,
  indexStatisticsBlocks,
  instrumentStale,
  readTimeText,
  rvCellOf,
  sectorAverageBlockOf,
  sectorAverageBlocks,
  sectorOf,
} from "./rvReply";
import {
  build,
  CORTAAR_RV,
  INDEX_BLOCK,
  instrument,
  RV_HEADERS,
  sectorEntry,
  TELECOMS_AVERAGE_BLOCK,
  type RvAverageBlock,
  type RvSector,
  type RvTab,
} from "./replyFixture";

const READ_AT = "2026-12-01T12:00:00+00:00"; // K6 :36, :294
const tab = (name: string, over: Partial<RvTab> = {}): RvTab => ({
  tab: name,
  readAt: READ_AT,
  stale: false,
  headers: RV_HEADERS,
  sector: null,
  ...over,
});
const issuerOf = (data: ReturnType<typeof build>, key: string) => {
  const found = data.issuers.find((item) => item.key === key);
  if (!found) throw new Error(`the fixture lacks issuer ${key}`);
  return found;
};
const entry = (over: Partial<RvSector>) => sectorEntry({ tab: "telecoms", ...over });
const UNCLASSIFIED = {
  l1: "Unclassified",
  l2: null,
  l3: null,
  subGroup: null,
  source: "none",
  reason: null,
  tab: null,
} as const;

describe("K-RV 1. deskState", () => {
  it("marketError with market null is not known, with the reply's words", () => {
    const data = { ...build(["a"], []), market: null, marketError: "market data unavailable" };
    expect(deskState(data)).toEqual({ kind: "not known", why: "market data unavailable" });
  });

  it("marketError set is not known whatever else the reply holds (3.3 first rule)", () => {
    const data = { ...build(["a"], []), marketError: "market data unavailable" };
    expect(deskState(data)).toEqual({ kind: "not known", why: "market data unavailable" });
  });

  it("market null and no error is not set up", () => {
    expect(deskState({ ...build(["a"], []), market: null })).toEqual({
      kind: "not known",
      why: "the RV book is not set up",
    });
    expect(deskState({ ...build(["a"], []), market: null, marketError: null })).toEqual({
      kind: "not known",
      why: "the RV book is not set up",
    });
  });

  it("readAt null is not read (K6 :491-501)", () => {
    expect(deskState(build(["a"], [], { rv: { readAt: null } }))).toEqual({
      kind: "not known",
      why: "the RV book has not been read",
    });
  });

  it("a read is read, with readAt and stale as sent (K6 :526)", () => {
    expect(deskState(build(["a"], []))).toEqual({ kind: "read", readAt: READ_AT, stale: false });
    const failed = build(["a"], [], {
      rv: {
        readAt: "2026-11-30T09:00:00+00:00",
        stale: true,
        lastError: "the book could not be read",
      },
    });
    expect(deskState(failed)).toEqual({
      kind: "read",
      readAt: "2026-11-30T09:00:00+00:00",
      stale: true,
    });
  });
});

describe("K-RV 2. sectorOf", () => {
  it("a mapped tab's sector is known (K6 :52-60)", () => {
    const data = build(["a"], [], {
      rv: {
        sectors: { a: entry({ l3: "Cable", subGroup: "Broadband" }) },
        matched: ["a"],
        tabs: [tab("telecoms")],
      },
    });
    expect(sectorOf(data, issuerOf(data, "a"))).toEqual({
      kind: "known",
      l1: "Communications",
      l2: "Telecommunications",
      l3: "Cable",
      subGroup: "Broadband",
      stale: false,
    });
  });

  it("a BICS sector is known with its own L2 (K6 :683-706)", () => {
    const data = build(["a"], [], {
      rv: {
        sectors: { a: entry({ l2: "Media", l3: "Cable", subGroup: "Broadband", source: "bics" }) },
        matched: ["a"],
        tabs: [tab("telecoms")],
      },
    });
    expect(sectorOf(data, issuerOf(data, "a"))).toEqual({
      kind: "known",
      l1: "Communications",
      l2: "Media",
      l3: "Cable",
      subGroup: "Broadband",
      stale: false,
    });
  });

  it("an unmapped tab, with rows, is held with the book's Sub-Sector as L3", () => {
    const data = build(["a"], [], {
      rv: {
        sectors: { a: { ...UNCLASSIFIED, l3: "Cable", tab: "telecoms" } },
        matched: ["a"],
        tabs: [tab("telecoms")],
      },
    });
    expect(sectorOf(data, issuerOf(data, "a"))).toEqual({
      kind: "unclassified",
      held: true,
      l3: "Cable",
      l3From: "RV book",
      stale: false,
    });
  });

  it("sectors that differ are held with no L3", () => {
    const data = build(["a"], [], {
      rv: {
        sectors: { a: { ...UNCLASSIFIED, reason: "sectors differ" } },
        matched: ["a"],
        tabs: [tab("telecoms")],
      },
    });
    expect(sectorOf(data, issuerOf(data, "a"))).toEqual({
      kind: "unclassified",
      held: true,
      l3: null,
      l3From: null,
      stale: false,
    });
  });

  it("no RV book row is not held (O-22): L3 is the run's sector, or nothing", () => {
    const rv = {
      sectors: { a: { ...UNCLASSIFIED, reason: "no RV book row" } },
      matched: [],
      tabs: [tab("telecoms")],
    };
    const withRun = build(["a"], [], { sectors: { a: "Aerospace" }, rv });
    expect(sectorOf(withRun, issuerOf(withRun, "a"))).toEqual({
      kind: "unclassified",
      held: false,
      l3: "Aerospace",
      l3From: "run",
      stale: false,
    });
    const withoutRun = build(["a"], [], { sectors: { a: null }, rv });
    expect(sectorOf(withoutRun, issuerOf(withoutRun, "a"))).toEqual({
      kind: "unclassified",
      held: false,
      l3: null,
      l3From: null,
      stale: false,
    });
  });

  it.each(["matches two issuers", "two issuers share this name"])(
    "C3-Q5: an ambiguous match (%s) is NOT held; held is read from market.matched",
    (reason) => {
      const data = build(["a"], [], {
        sectors: { a: "Aerospace" },
        rv: {
          sectors: { a: { ...UNCLASSIFIED, reason } },
          matched: [],
          tabs: [tab("telecoms")],
        },
      });
      expect(sectorOf(data, issuerOf(data, "a"))).toEqual({
        kind: "unclassified",
        held: false,
        l3: "Aerospace",
        l3From: "run",
        stale: false,
      });
    },
  );

  it("held is read from market.matched and from nothing else (3.3: not from reason)", () => {
    // 3.3: Unclassified and in `matched` is held; Unclassified and not in `matched` is not.
    const inMatched = build(["a"], [], {
      sectors: { a: "Aerospace" },
      rv: {
        sectors: { a: { ...UNCLASSIFIED, reason: "no RV book row" } },
        matched: ["a"],
      },
    });
    expect(sectorOf(inMatched, issuerOf(inMatched, "a"))).toMatchObject({
      kind: "unclassified",
      held: true,
      l3: null,
      l3From: null,
    });
    const notInMatched = build(["a"], [], {
      sectors: { a: "Aerospace" },
      rv: { sectors: { a: { ...UNCLASSIFIED, l3: "Cable", tab: "telecoms" } }, matched: [] },
    });
    expect(sectorOf(notInMatched, issuerOf(notInMatched, "a"))).toMatchObject({
      kind: "unclassified",
      held: false,
      l3: "Aerospace",
      l3From: "run",
    });
  });

  it("no entry for the issuer while the desk is read is not known, for that issuer alone", () => {
    const data = build(["a", "b"], [], {
      rv: { sectors: { a: entry({}) }, matched: ["a"], tabs: [tab("telecoms")] },
    });
    expect(sectorOf(data, issuerOf(data, "b"))).toEqual({ kind: "not known" });
    expect(sectorOf(data, issuerOf(data, "a"))).toMatchObject({ kind: "known" });
  });

  it("the desk not known is not known for every issuer, whatever sectors the reply holds", () => {
    const base = build(["a", "b"], []);
    for (const data of [
      { ...base, market: null },
      { ...base, market: null, marketError: "market data unavailable" },
      build(["a", "b"], [], { rv: { readAt: null } }),
    ]) {
      expect(sectorOf(data, issuerOf(data, "a"))).toEqual({ kind: "not known" });
      expect(sectorOf(data, issuerOf(data, "b"))).toEqual({ kind: "not known" });
    }
  });
});

describe("K-RV 3. rvCellOf on Cortaar's row (tests/fixtures/market-data/telecoms.csv:8)", () => {
  const cortaar = instrument("cortaar", 8, { tab: "telecoms", rv: CORTAAR_RV });
  const data = build(["cortaar"], [], { instruments: [cortaar], rv: { tabs: [tab("telecoms")] } });

  it("a missing cell keeps its token, with the heading as the tab wrote it", () => {
    // telecoms.csv:8 Δ 1M is `#N/A N/A`; the header row writes "Δ 1M" (telecoms.csv:1)
    expect(rvCellOf(data, cortaar, "Δ1M")).toEqual({
      value: { missing: true, token: "#N/A N/A" },
      header: "Δ 1M",
      stale: false,
    });
  });

  it("a supplied number is a number", () => {
    // telecoms.csv:8 Mid 3Y DM is 418
    expect(rvCellOf(data, cortaar, "Mid 3Y DM")).toEqual({
      value: { text: "418", kind: "number" },
      header: "Mid 3Y DM",
      stale: false,
    });
  });

  it("a supplied zero is a number, not missing", () => {
    // telecoms.csv:8 Δ 1D is 0
    expect(rvCellOf(data, cortaar, "Δ1D")).toEqual({
      value: { text: "0", kind: "number" },
      header: "Δ 1D",
      stale: false,
    });
  });

  it("the written heading differs from the canonical name where the tab wrote it so", () => {
    // telecoms.csv:1 writes "Ratings" and "Size ($Mn)"; the canonical names are "Rating" and "Size"
    expect(rvCellOf(data, cortaar, "Rating")?.header).toBe("Ratings");
    expect(rvCellOf(data, cortaar, "Rating")?.value).toEqual({ text: "B2 / B", kind: "text" });
    expect(rvCellOf(data, cortaar, "Size")?.header).toBe("Size ($Mn)");
  });

  it("a column the row does not hold is null", () => {
    expect(rvCellOf(data, cortaar, "Nonesuch")).toBeNull();
    const bare = instrument("bare", 1, { tab: "telecoms", rv: {} });
    expect(rvCellOf(data, bare, "Mid 3Y DM")).toBeNull();
  });
});

describe("K-RV 4. stale, 3.3's three rules", () => {
  const inTelecoms = instrument("a", 1, { tab: "telecoms", rv: CORTAAR_RV });
  const inSoftware = instrument("a", 2, { tab: "software", rv: CORTAAR_RV });
  const sectors = {
    a: entry({ tab: "telecoms" }),
    b: entry({ tab: "software" }),
    c: entry({ tab: null }),
  };
  const make = (stale: boolean, telecomsStale: boolean) =>
    build(["a", "b", "c"], [], {
      instruments: [inTelecoms, inSoftware],
      rv: {
        stale,
        sectors,
        matched: ["a", "b", "c"],
        tabs: [tab("telecoms", { stale: telecomsStale }), tab("software")],
        indexStatistics: [INDEX_BLOCK],
        sectorAverages: [TELECOMS_AVERAGE_BLOCK],
      },
    });
  const staleOf = (data: ReturnType<typeof make>, key: string) => {
    const view = sectorOf(data, issuerOf(data, key));
    if (view.kind === "not known") throw new Error("the fixture's sector is known");
    return view.stale;
  };

  it("with market.stale true, every block, instrument and sector is stale", () => {
    const data = make(true, false);
    const blocks = [...indexStatisticsBlocks(data), ...sectorAverageBlocks(data)];
    expect(blocks).toHaveLength(2);
    expect(blocks.map((block) => block.stale)).toEqual([true, true]);
    expect(instrumentStale(data, inTelecoms)).toBe(true);
    expect(instrumentStale(data, inSoftware)).toBe(true);
    expect(rvCellOf(data, inSoftware, "Mid 3Y DM")?.stale).toBe(true);
    expect(["a", "b", "c"].map((key) => staleOf(data, key))).toEqual([true, true, true]);
  });

  it("with only the telecoms tab kept: its instruments and sectors are stale, no block is", () => {
    const data = make(false, true);
    expect(instrumentStale(data, inTelecoms)).toBe(true);
    expect(rvCellOf(data, inTelecoms, "Mid 3Y DM")?.stale).toBe(true);
    expect(instrumentStale(data, inSoftware)).toBe(false);
    expect(rvCellOf(data, inSoftware, "Mid 3Y DM")?.stale).toBe(false);
    expect(staleOf(data, "a")).toBe(true); // entry tab "telecoms"
    expect(staleOf(data, "b")).toBe(false); // entry tab "software", a fresh tab
    expect(staleOf(data, "c")).toBe(false); // entry tab null: only the file's mark applies
    const blocks = [...indexStatisticsBlocks(data), ...sectorAverageBlocks(data)];
    expect(blocks).toHaveLength(2);
    expect(blocks.map((block) => block.stale)).toEqual([false, false]);
  });

  it("nothing stale is nothing marked", () => {
    const data = make(false, false);
    expect(instrumentStale(data, inTelecoms)).toBe(false);
    expect(["a", "b", "c"].map((key) => staleOf(data, key))).toEqual([false, false, false]);
  });
});

describe("K-RV 5. blocks", () => {
  const second = { ...INDEX_BLOCK, tab: "index-two", line: 7 };
  const telecomsPair = { l1: "Communications", l2: "Telecommunications" };
  const onTelecoms: RvAverageBlock = {
    ...TELECOMS_AVERAGE_BLOCK,
    tab: "telecoms",
    line: 3,
    sector: telecomsPair,
  };
  const ownTab: RvAverageBlock = { ...TELECOMS_AVERAGE_BLOCK, tab: "x-ratings-average" };

  it("indexStatisticsBlocks returns one block per wire block, in order, with ids tab#line", () => {
    const data = build(["a"], [], { rv: { indexStatistics: [INDEX_BLOCK, second] } });
    const blocks = indexStatisticsBlocks(data);
    expect(blocks.map((block) => block.id)).toEqual(["index-statistics#1", "index-two#7"]);
    expect(blocks[0]).toEqual({
      id: "index-statistics#1",
      title: "index-statistics",
      columns: INDEX_BLOCK.columns,
      headers: INDEX_BLOCK.headers,
      rows: INDEX_BLOCK.rows,
      stale: false,
    });
    expect(blocks[0]?.rows).toHaveLength(4); // index-statistics.csv:2-5
    expect(blocks[1]?.columns).toEqual(INDEX_BLOCK.columns);
  });

  it("indexStatisticsBlocks and sectorAverageBlocks are empty when the desk is not read", () => {
    for (const data of [
      { ...build(["a"], []), market: null },
      build(["a"], [], { rv: { readAt: null } }),
    ]) {
      expect(indexStatisticsBlocks(data)).toEqual([]);
      expect(sectorAverageBlocks(data)).toEqual([]);
    }
  });

  it("sectorAverageBlocks titles a block by its sector pair, else by its tab, in order", () => {
    const data = build(["a"], [], { rv: { sectorAverages: [onTelecoms, ownTab] } });
    const blocks = sectorAverageBlocks(data);
    expect(blocks.map((block) => [block.id, block.title])).toEqual([
      ["telecoms#3", "Communications · Telecommunications"],
      ["x-ratings-average#1", "x-ratings-average"],
    ]);
    expect(blocks[1]?.rows).toHaveLength(9); // telecoms-ratings-average.csv:2-10
    expect(blocks[1]?.headers["Size"]).toBe("Size ($Mn)");
  });

  const blockOf = (
    blocks: readonly RvAverageBlock[],
    entryOver: Partial<RvSector>,
    run: string | null = "Aerospace",
  ) => {
    const data = build(["a"], [], {
      sectors: { a: run },
      rv: { sectors: { a: entryOver as RvSector }, matched: ["a"], sectorAverages: blocks },
    });
    return sectorAverageBlockOf(data, issuerOf(data, "a"));
  };

  it("a block on the entry's own tab is the issuer's, ahead of a block mapped to its sector", () => {
    const stacked = { ...ownTab, tab: "telecoms", line: 1, sector: null };
    expect(blockOf([onTelecoms, stacked, ownTab], entry({ tab: "telecoms" }))).toBe("telecoms#1");
  });

  it("else the one block whose sector equals a known issuer's pair", () => {
    expect(blockOf([ownTab, onTelecoms], entry({ tab: "software" }))).toBe("telecoms#3");
    expect(blockOf([ownTab, onTelecoms], entry({ tab: null }))).toBe("telecoms#3");
  });

  it("two blocks mapped to the pair is null: the reader does not choose", () => {
    const twin = { ...onTelecoms, tab: "telecoms-2", line: 1 };
    expect(blockOf([onTelecoms, twin], entry({ tab: "software" }))).toBeNull();
  });

  it("two blocks on the entry's tab is null", () => {
    const first = { ...ownTab, tab: "telecoms", line: 1 };
    const later = { ...ownTab, tab: "telecoms", line: 20 };
    expect(blockOf([first, later], entry({ tab: "telecoms" }))).toBeNull();
  });

  it("an unclassified issuer with tab null is null, whatever blocks there are", () => {
    expect(blockOf([onTelecoms, ownTab], { ...UNCLASSIFIED })).toBeNull();
  });

  it("an unclassified issuer on a tab with a block of its own gets that block (3.3's first step)", () => {
    const stacked = { ...ownTab, tab: "telecoms", line: 1 };
    expect(blockOf([ownTab, stacked], { ...UNCLASSIFIED, l3: "Cable", tab: "telecoms" })).toBe(
      "telecoms#1",
    );
  });

  it("an issuer with no sectors entry has no block", () => {
    const data = build(["a", "b"], [], {
      rv: { sectors: { a: entry({}) }, sectorAverages: [onTelecoms] },
    });
    expect(sectorAverageBlockOf(data, issuerOf(data, "b"))).toBeNull();
  });
});

describe("K-RV 6. figiFlagsOf", () => {
  it("is the stored result as sent, or null when not checked", () => {
    const flagged = instrument("a", 1, { figi: { flags: ["name differs"], failure: null } });
    expect(figiFlagsOf(flagged)).toEqual({ flags: ["name differs"], failure: null });
    expect(figiFlagsOf(instrument("a", 2, { figi: null }))).toBeNull();
    const failed = instrument("a", 3, { figi: { flags: [], failure: "the check could not run" } });
    expect(figiFlagsOf(failed)).toEqual({ flags: [], failure: "the check could not run" });
  });
});

describe("K-RV 7. readTimeText", () => {
  // `now` is fixed; the interpretation of "the year added" as "1 Dec 2025, 12:00 UTC" is the key
  // writer's (3.3 gives the first two forms only); flagged in the C5a report.
  const now = new Date("2026-12-02T08:00:00Z");

  it("on the read's own UTC day: the time alone", () => {
    expect(readTimeText("2026-12-02T01:30:00+00:00", now)).toBe("01:30 UTC");
    // 2026-12-02T01:30+02:00 is 2026-12-01T23:30Z, so on `now`'s day only after conversion
    expect(readTimeText("2026-12-02T01:30:00+02:00", new Date("2026-12-01T23:59:00Z"))).toBe(
      "23:30 UTC",
    );
  });

  it("on another day of the same year: the day and month first", () => {
    expect(readTimeText(READ_AT, now)).toBe("1 Dec, 12:00 UTC"); // 3.3's own example
    expect(readTimeText("2026-11-30T09:05:00+00:00", now)).toBe("30 Nov, 09:05 UTC");
  });

  it("on another year: the year too", () => {
    expect(readTimeText("2025-12-01T12:00:00+00:00", now)).toBe("1 Dec 2025, 12:00 UTC");
  });

  it("a readAt that is not a date is drawn as written", () => {
    expect(readTimeText("not a date", now)).toBe("not a date");
  });
});
