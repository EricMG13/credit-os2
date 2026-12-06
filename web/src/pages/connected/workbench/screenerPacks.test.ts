import { createElement } from "react";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CoverageWorkbench } from "./CoverageWorkbench";
import * as packs from "./screenerPacks";
import { useVirtualRows } from "./useVirtualRows";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("screenerPacks", () => {
  it("exposes all 5 preset packs with exact query_engine fields and zero CP-* labels", () => {
    const names =
      "Credit Overview|Full Financials|Market & RV|Credit Scorecard|Risk, Covenants & Posture";
    expect(packs.SCREENER_PACKS.map((p) => p.label).join("|")).toBe(names);
    for (const pk of packs.SCREENER_PACKS) {
      const cols = packs.packColumns(pk.id, "issuers");
      expect(
        !/\bCP-/.test(pk.label) &&
          cols.length > 4 &&
          cols.every((c) => !/\bCP-/.test(c.label) && !c.instrumentsOnly),
      ).toBe(true);
    }
    const sc = packs.packColumns("credit_scorecard", "issuers");
    expect(sc.filter((c) => c.field.startsWith("cp2.factor."))).toHaveLength(17);
  });

  it("enforces instrumentsOnly on Bloomberg and FIGI across modes and column toggles", () => {
    const issuerIds = packs.availableColumnsForMode("issuers").map((c) => c.id);
    const inst = packs.availableColumnsForMode("instruments");
    expect(issuerIds.includes("rv.Bloomberg") || issuerIds.includes("rv.FIGI")).toBe(false);
    const instOnly = inst.filter((c) => c.instrumentsOnly).map((c) => c.id);
    expect(instOnly).toEqual(["rv.Bloomberg", "rv.FIGI"]);
    const base = ["issuer.name", "rating.rank"];
    expect(packs.toggleCustomColumn(base, "rv.Bloomberg", "issuers")).toEqual(base);
    expect(packs.toggleCustomColumn(base, "rv.FIGI", "issuers")).toEqual(base);
    const withBbg = packs.toggleCustomColumn(base, "rv.Bloomberg", "instruments");
    const withBoth = packs.toggleCustomColumn(withBbg, "rv.FIGI", "instruments");
    expect(withBoth.join(",")).toBe("issuer.name,rating.rank,rv.Bloomberg,rv.FIGI");
    expect(packs.toggleCustomColumn(withBoth, "rating.rank", "instruments").join(",")).toBe(
      "issuer.name,rv.Bloomberg,rv.FIGI",
    );
    expect(packs.sanitizeColumnsForMode(withBoth, "issuers")).toEqual(base);
  });

  it("sorts 1..23 ratings (B2 < C < SD/RD < D < NR), ISO maturities, and Unclassified/dash at bottom", () => {
    const ratings = ["NR", "D", "B2*+", "SD/RD", "C", "AAA", null];
    expect([...ratings].sort((a, b) => packs.compareRatingRank(a, b, "asc")).join(",")).toBe(
      "AAA,B2*+,C,SD/RD,D,NR,",
    );
    expect([...ratings].sort((a, b) => packs.compareRatingRank(a, b, "desc")).join(",")).toBe(
      "D,SD/RD,C,B2*+,AAA,NR,",
    );
    const chain = [15, 21, 22, 23, "NR"];
    expect(chain.slice(1).every((v, i) => packs.compareRatingRank(chain[i], v) < 0)).toBe(true);
    const sortBy = <T>(
      arr: readonly T[],
      fn: (a: T, b: T, d: "asc" | "desc") => number,
      d: "asc" | "desc",
    ) => [...arr].sort((a, b) => fn(a, b, d));
    const dates = [null, "2029-06-15", "–", "2026-03-01", "2027-11-30"];
    expect(sortBy(dates, packs.compareIsoMaturity, "asc").join(",")).toBe(
      "2026-03-01,2027-11-30,2029-06-15,,–",
    );
    expect(sortBy(dates, packs.compareIsoMaturity, "desc").join(",")).toBe(
      "2029-06-15,2027-11-30,2026-03-01,,–",
    );
    const texts = ["Unclassified", "Zeta", "–", null, "alpha", ""];
    expect(sortBy(texts, packs.compareTextBottomNull, "asc").slice(0, 2).join(",")).toBe(
      "alpha,Zeta",
    );
    expect(sortBy(texts, packs.compareTextBottomNull, "desc").slice(0, 2).join(",")).toBe(
      "Zeta,alpha",
    );
    const [col, , rat] = packs.packColumns("credit_overview", "issuers");
    if (!col || !rat) throw new Error("missing preset columns");
    expect(packs.readScreenerField({ key: "a", name: "Acme" }, col.field, null)).toBe("Acme");
    expect(packs.screenerCellText({ key: "a", composite: "BB" }, rat, null)).toBe("BB");
    expect(sortBy(["10.5", null, "2.1"], packs.compareNumericBottomNull, "desc").join(",")).toBe(
      "10.5,2.1,",
    );
  });
});

function VirtualProbe({ count }: { count: number }) {
  const win = useVirtualRows({ count, rowHeight: 36, overscan: 8, defaultVisible: 20 });
  const btnProps = {
    type: "button" as const,
    onClick: () => {
      win.scrollToIndex(50);
    },
  };
  return createElement(
    "div",
    null,
    createElement("div", { ref: win.containerRef, "data-testid": "box" }),
    createElement("output", { "data-testid": "stats" }, JSON.stringify(win)),
    createElement("button", btnProps, "Jump 50"),
  );
}

describe("useVirtualRows", () => {
  it("falls back cleanly in zero-height jsdom and computes window math on scroll", () => {
    const nums = () => {
      const w = JSON.parse(screen.getByTestId("stats").textContent) as Record<string, number>;
      return [w.visibleStart, w.visibleEnd, w.paddingTop, w.paddingBottom, w.totalHeight];
    };
    const { rerender } = render(createElement(VirtualProbe, { count: 100 }));
    expect(nums()).toEqual([0, 20, 0, 2880, 3600]);
    const box = screen.getByTestId("box");
    Object.defineProperty(box, "clientHeight", { configurable: true, value: 360 });
    Object.defineProperty(box, "scrollTop", { configurable: true, writable: true, value: 1800 });
    fireEvent.scroll(box);
    expect(nums()).toEqual([42, 68, 1512, 1152, 3600]);
    fireEvent.click(screen.getByRole("button", { name: "Jump 50" }));
    expect(box.scrollTop).toBe(1800);
    rerender(createElement(VirtualProbe, { count: 5 }));
    expect(nums()).toEqual([0, 5, 0, 0, 180]);
  });
});

describe("Monitor | Screener live tab switcher", () => {
  it("switches to Screener, sets aria-rowcount/aria-rowindex, and strips Bloomberg/FIGI on Issuers mode", async () => {
    const empty: never[] = [];
    const fill = (ks: string, v: unknown) => Object.fromEntries(ks.split(",").map((k) => [k, v]));
    const metaFields =
      "runSectors,runStates,portfolios,recReferences,watchlists,periods,ratingBuckets,pathways,currencies";
    const meta = {
      totalCount: 2,
      rvLoaded: true,
      taxonomy: { l1: empty, l2: empty, deskGroup: empty },
      signalState: null,
      ...fill(metaFields, empty),
    };
    const q = {
      rows: [
        { key: "b", name: "Beta Corp", composite: "D", ratingRank: 23, rv: { FIGI: "BBG000B" } },
        { key: "a", name: "Alpha Corp", composite: "B", ratingRank: 15, rv: { FIGI: "BBG000A" } },
      ],
      totalCount: 2,
      excludedCounts: { unverified: 0, preview: 0, missing: 0 },
      cohortQualifyingCount: 0,
      cohortExcluded: empty,
      ...fill("portfolioSummary,cohortStats,cohortTraceId", null),
    };
    const json = (d: unknown) =>
      Response.json({
        schemaVersion: 2,
        snapshotRevision: "rev-1",
        generatedAt: "2026-12-06",
        warnings: empty,
        data: d,
      });
    vi.stubGlobal(
      "fetch",
      vi.fn((u: string) => Promise.resolve(json(u.endsWith("/meta") ? meta : q))),
    );
    render(createElement(CoverageWorkbench));
    fireEvent.click(await screen.findByRole("tab", { name: "Screener" }));
    const table = await screen.findByRole("table", { name: "Screener table" });
    expect(table).toHaveAttribute("aria-rowcount", "3");
    const idx = within(table)
      .getAllByRole("row")
      .map((r) => r.getAttribute("aria-rowindex"));
    expect(idx.join(",")).toBe("1,2,3");
    const chooser = screen.getByText(/^Columns \(/).closest("details");
    if (!chooser) throw new Error("missing chooser");
    const ch = within(chooser);
    expect(ch.queryByLabelText("Bloomberg") ?? ch.queryByLabelText("FIGI")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Instruments" }));
    fireEvent.click(await within(chooser).findByLabelText("FIGI"));
    expect(within(table).getByRole("columnheader", { name: "FIGI" })).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "Issuers" }));
    expect(within(table).queryByRole("columnheader", { name: "FIGI" })).toBeNull();
  });
});
