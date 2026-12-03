// S6-C6's own tests (beside the keys): the catalogue against model.ts, the sector parts and the
// RV-book cells where the keys do not reach (a null L3, the file stale, a cell the tab has no heading for).
import { COVERAGE_COLUMNS } from "../coverageBento/columnChooser";
import { statesCurrency } from "./coverageMath";
import {
  allColumns,
  dmMark,
  F_COVER,
  F_GROSS,
  F_NET,
  F_SECURED,
  groupOf,
  NO_CURRENCY,
  NOT_SUPPLIED,
  rowsOf,
  shownIn,
  sortRows,
  type Reply,
} from "./model";
import { build, CORTAAR_RV, instrument, sectorEntry, type RvSector } from "./replyFixture";

function shown(data: Reply, key: string, id: string) {
  const group = groupOf(data.periodGroups, null);
  const row = group ? rowsOf(data, group).find((item) => item.issuer.key === key) : undefined;
  const column = allColumns(data).find((item) => item.id === id);
  if (!row || !column) throw new Error(`no row ${key} or column ${id}`);
  return shownIn(data, row, column);
}

describe("the chooser's credit ids are the model's field ids", () => {
  it("fact: and delta: ids of the catalogue are F_NET, F_GROSS, F_SECURED, F_COVER", () => {
    const ids = COVERAGE_COLUMNS.map((c) => c.key).filter((id) => /^(fact|delta):/.test(id));
    expect(ids).toEqual(
      [F_NET, F_GROSS, F_SECURED, F_COVER].flatMap((field) => [`fact:${field}`, `delta:${field}`]),
    );
  });
});

describe("3.10 statesCurrency and NO_CURRENCY", () => {
  it("null, empty and blank state none; a code states one", () => {
    expect([null, "", "  ", "USD"].map(statesCurrency)).toEqual([false, false, false, true]);
    expect(NO_CURRENCY).toBe(
      "The RV book states no currency for this instrument, so it joins no market group.",
    );
  });
});

describe("the sector parts (3.5)", () => {
  const sectors = (): Record<string, RvSector> => ({
    known: sectorEntry({ l3: "Cable", subGroup: "Broadband" }),
    noL2: sectorEntry({ l2: null }),
    heldNone: sectorEntry({ l1: "Unclassified", l2: null, source: "none" }),
    notHeld: sectorEntry({ l1: "Unclassified", l2: null, source: "none", tab: null }),
  });
  const data = (runSector: string | null) =>
    build(["known", "noL2", "heldNone", "notHeld", "absent"], [], {
      rv: { sectors: sectors(), matched: ["known", "noL2", "heldNone"] },
      sectors: Object.fromEntries(
        ["known", "noL2", "heldNone", "notHeld", "absent"].map((key) => [key, runSector]),
      ),
    });

  it("L1 alone where the book gives no L2", () => {
    expect(shown(data("Aerospace"), "noL2", "rv:bics").text).toBe("Communications");
  });

  it("Sub-Group as written, else a dash with its reason", () => {
    expect(shown(data("Aerospace"), "known", "rv:sub-group").text).toBe("Broadband");
    expect(shown(data("Aerospace"), "noL2", "rv:sub-group")).toMatchObject({
      text: "–",
      why: { text: "The RV book gives no Sub-Group for this issuer.", trace: false },
    });
  });

  it("L3: a held issuer with none reads the book's reason; one not held with no run sector, the run's", () => {
    expect(shown(data(null), "heldNone", "rv:l3").why?.text).toBe(
      "The RV book gives no L3 for this issuer.",
    );
    expect(shown(data(null), "notHeld", "rv:l3")).toMatchObject({
      text: "–",
      why: { text: "The run states no sector." },
    });
  });

  it("an issuer the desk gives no entry for: L1/L2 'Sector not known', L3 and Sub-Group a dash with that reason", () => {
    expect(shown(data("Aerospace"), "absent", "rv:bics").text).toBe("Sector not known");
    for (const id of ["rv:l3", "rv:sub-group"]) {
      expect(shown(data("Aerospace"), "absent", id)).toMatchObject({
        text: "–",
        why: { text: "Sector not known." },
      });
    }
  });

  it("the file stale: no row mark (the strip carries it); only a kept tab marks its row", () => {
    const base = data("Aerospace");
    if (!base.market) throw new Error("no market");
    const tab = base.market.tabs[0];
    if (!tab) throw new Error("no tab");
    const keptTab: Reply = {
      ...base,
      market: { ...base.market, tabs: [{ ...tab, stale: true }] },
    };
    expect(shown(keptTab, "known", "rv:bics").stale).toBe(true);
    const staleFile: Reply = {
      ...keptTab,
      market: { ...keptTab.market, stale: true, lastError: "x" } as NonNullable<Reply["market"]>,
    };
    expect(shown(staleFile, "known", "rv:bics").stale).toBe(false);
  });
});

describe("the book's cells (3.5 token rules)", () => {
  const withRv = (rv: Record<string, unknown>) =>
    build(["a"], [], {
      instruments: [instrument("a", 1, { rv: rv as typeof CORTAAR_RV })],
      rv: { sectors: { a: sectorEntry() } },
    });

  it("a cell the row does not hold is a dash with the not-supplied reason and a source control", () => {
    expect(shown(withRv({}), "a", "rv:bid")).toMatchObject({
      text: "–",
      value: null,
      why: { text: NOT_SUPPLIED, trace: true },
    });
  });

  it("a number keeps its exact value for sorting and its parentheses when negative; text and dates are not numbers", () => {
    const data = build(["a"], [], {
      instruments: [instrument("a", 1, { rv: CORTAAR_RV })],
      rv: { sectors: { a: sectorEntry() } },
    });
    expect(shown(data, "a", "rv:delta-1w")).toMatchObject({ text: "(0.0625)", value: "-0.0625" });
    expect(shown(data, "a", "rv:ranking")).toMatchObject({ text: "1L Sr. Secd", value: null });
    expect(shown(data, "a", "rv:maturity").text).toBe("15 Nov 2030");
  });

  it("no 3Y instrument: a dash with R16's reason", () => {
    const data = build(["a"], [], { instruments: [], rv: { sectors: { a: sectorEntry() } } });
    expect(shown(data, "a", "rv:bid")).toMatchObject({
      text: "–",
      why: { text: "No 3–5 year instrument for this issuer.", trace: false },
    });
  });

  it("the desk not known: a dash with the desk's reason", () => {
    const data = build(["a"], [], { rv: { readAt: null } });
    expect(shown(data, "a", "mkt:yield").why?.text).toBe("The RV book has not been read.");
  });

  it("G-21 rule 3: the grid's three reason words say the RV book", () => {
    const base = build(["a"], [], { instruments: [instrument("a", 1)] });
    expect(dmMark(base, "a").why).toBe("The RV book gives no DM for this instrument.");
    expect(shown({ ...base, market: null }, "a", "mkt:dm").why?.text).toBe(
      "The RV book is not set up.",
    );
    expect(shown(build(["a"], [], { rv: { readAt: null } }), "a", "mkt:dm").why?.text).toBe(
      "The RV book has not been read.",
    );
  });
});

describe("3.10 rule 6: a row with no currency sorts in the empty-unit bucket", () => {
  it("null, empty and blank currency sort together by size; a stated currency is grouped after", () => {
    const sized = (issuer: string, currency: string | null, size: string) =>
      instrument(issuer, 1, { currency, size: { text: size } });
    const data = build(["a", "b", "c", "d"], [], {
      instruments: [
        sized("a", "USD", "100"),
        sized("b", "  ", "50"),
        sized("c", null, "300"),
        sized("d", "", "10"),
      ],
      rv: { sectors: { a: sectorEntry(), b: sectorEntry(), c: sectorEntry(), d: sectorEntry() } },
    });
    const group = groupOf(data.periodGroups, null);
    const column = allColumns(data).find((item) => item.id === "mkt:size");
    if (!group || !column) throw new Error("no group or size column");
    const order = sortRows(data, rowsOf(data, group), column, "asc").map((row) => row.issuer.key);
    expect(order).toEqual(["d", "b", "c", "a"]);
  });
});
