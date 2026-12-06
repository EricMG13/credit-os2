import { createElement as h } from "react";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CoverageWorkbench } from "./CoverageWorkbench";
import * as P from "./screenerPacks";
import { useVirtualRows } from "./useVirtualRows";
import type { QueryRow } from "./workbenchTypes";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
const e: never[] = [];
const f = (ks: string, v: unknown) => Object.fromEntries(ks.split(",").map((k) => [k, v]));
const h0 = { schemaVersion: 2, snapshotRevision: "r1", generatedAt: "2026-12-06", warnings: e };
const env = (data: unknown) => Response.json({ ...h0, data });
const col = (id: string) => {
  const c = P.availableColumnsForMode("issuers").find((x) => x.id === id);
  if (!c) throw new Error(id);
  return c;
};
const cell = (row: QueryRow, id: string) => P.screenerCell(row, col(id), null).text;
const clk = (n: string) => fireEvent.click(screen.getByRole("button", { name: n }));
const hdr = (re: RegExp) => screen.getByRole("columnheader", { name: re });
const t = (applies: boolean | null, unit: string, headroom: string | null) => ({
  applies,
  unit,
  headroom,
});
const sort = (vals: (string | number | null)[], id: string, d: P.SortDirection = "asc") => {
  const rows: QueryRow[] = vals.map((v, i) => ({
    key: String(i),
    ratingRank: typeof v === "number" ? v : null,
    ...f("composite,maturity,runSector,creditScore", typeof v === "string" ? v : null),
  }));
  return P.sortScreenerRows(rows, col(id), d, null)
    .map((r) => vals[Number(r.key)] ?? "")
    .join(",");
};

describe("screenerPacks", () => {
  it("packs, instrumentsOnly, >=1 col, rv.Size/covenants/ratings, and sorts", () => {
    const { SCREENER_PACKS: pks, packColumns: pack, availableColumnsForMode: avail } = P;
    const tog = P.toggleCustomColumn;
    const san = (ids: string[], m: P.ScreenerMode) =>
      P.resolveColumns(ids, "credit_overview", m).map((c) => c.id);
    const b = ["issuer.name", "rating.rank"];
    const o = ["issuer.name"];
    const both = tog(tog(b, "rv.Bloomberg", "instruments"), "rv.FIGI", "instruments");
    const sc = pack("credit_scorecard", "issuers").filter((c) => c.field.startsWith("cp2.factor."));
    const iIds = avail("instruments").flatMap((c) => (c.instrumentsOnly ? [c.id] : []));
    const sz = (["USD", "EUR", "CHF", null] as const).map((ccy, i) =>
      cell({ key: "x", currency: ccy, rv: { Size: i ? 500 : 1055 } }, "rv.Size"),
    );
    const cov: QueryRow = {
      key: "c",
      covenants: {
        tests: [
          t(null, "×", "9.9"),
          t(true, "×", null),
          t(true, "×", "0.45"),
          t(false, "pp", "10"),
          t(true, "pp", "12.3"),
        ],
      },
    };
    const r = ["NR", "D", "B2*+", "SD/RD", "C", "AAA", null];
    const dt = [null, "2029-06-15", "–", "2026-03-01", "2027-11-30"];
    const tx = ["Unclassified", "Not supplied", "Not stated", "Zeta", "alpha", ""];
    const bad = (s: string) => /\bCP-/.test(s);
    expect(
      pks.some(
        (p) => bad(p.label) || pack(p.id, "issuers").some((c) => bad(c.label) || c.instrumentsOnly),
      ),
    ).toBe(false);
    expect(pks.map((p) => p.label).join("|")).toBe(
      "Credit Overview|Full Financials|Market & RV|Credit Scorecard|Risk, Covenants & Posture",
    );
    expect(sc).toHaveLength(17);
    expect(avail("issuers").some((c) => c.instrumentsOnly)).toBe(false);
    expect(iIds).toEqual(["rv.Bloomberg", "rv.FIGI"]);
    expect(tog(b, "rv.FIGI", "issuers")).toEqual(b);
    expect(san(both, "issuers")).toEqual(b);
    expect(tog(o, "issuer.name", "issuers")).toEqual(o);
    expect(san(["rv.FIGI"], "issuers")).toEqual(o);
    expect(sz).toEqual(["$1,055m", "€500m", "CHF 500m", "500"]);
    const s1: QueryRow = { key: "a", size_currency: "USD", currency: "EUR", rv: { Size: "40" } };
    const s2: QueryRow = { key: "b", size_currency: "EUR", currency: null, rv: { Size: "500" } };
    expect([cell(s1, "rv.Size"), cell(s2, "rv.Size")]).toEqual(["$40m", "€500m"]);
    expect(cell(cov, "covenant.headroom_x")).toBe("0.45x");
    expect(cell(cov, "covenant.headroom_pct")).toBe("12.3%");
    expect(cell({ key: "1", composite: null, ratingRank: 23 }, "rating.rank")).toBe("–");
    expect(cell({ key: "2", composite: "NR", ratingRank: 23 }, "rating.rank")).toBe("–");
    expect(sort(r, "rating.rank", "asc")).toBe("AAA,B2*+,C,SD/RD,D,NR,");
    expect(sort(r, "rating.rank", "desc")).toBe("D,SD/RD,C,B2*+,AAA,NR,");
    expect(sort([15, 21, 22, 23, "NR"], "rating.rank")).toBe("15,21,22,23,NR");
    expect(sort(dt, "rv.Maturity")).toBe("2026-03-01,2027-11-30,2029-06-15,,–");
    expect(sort(tx, "run.sector")).toMatch(/^alpha,Zeta,/);
    expect(sort(["10.5", null, "2.1"], "rec.credit_score", "desc")).toBe("10.5,2.1,");
  });
});

function Probe({ count }: { count: number }) {
  const w = useVirtualRows({ count, rowHeight: 36, overscan: 8, defaultVisible: 20 });
  const s = [w.visibleStart, w.visibleEnd, w.paddingTop, w.paddingBottom, w.totalHeight].join(",");
  const jump = () => {
    w.scrollToIndex(95);
  };
  return h(
    "div",
    null,
    h("div", { ref: w.containerRef, "data-testid": "box" }),
    h("output", { "data-testid": "s" }, s),
    h("button", { type: "button", onClick: jump }, "Jump 95"),
  );
}

describe("useVirtualRows & Screener live lens", () => {
  it("falls back in jsdom, clamps visibleStart, and computes scroll window", () => {
    const out = () => screen.getByTestId("s").textContent;
    const { rerender } = render(h(Probe, { count: 100 }));
    expect(out()).toBe("0,20,0,2880,3600");
    clk("Jump 95");
    expect(out()).toBe("80,100,2880,0,3600");
    const box = screen.getByTestId("box");
    Object.defineProperty(box, "clientHeight", { configurable: true, value: 360 });
    Object.defineProperty(box, "scrollTop", { configurable: true, writable: true, value: 1800 });
    fireEvent.scroll(box);
    expect(out()).toBe("42,68,1512,1152,3600");
    rerender(h(Probe, { count: 5 }));
    expect(out()).toBe("0,5,0,0,180");
  });

  it("marks computed ratios, highlights Instruments selectedIssuer, resets lost sort, guards stale mode, and handles 0 tranches", async () => {
    const m = {
      totalCount: 2,
      rvLoaded: true,
      taxonomy: f("l1,l2,deskGroup", e),
      signalState: null,
      ...f(
        "runSectors,runStates,portfolios,recReferences,watchlists,periods,ratingBuckets,pathways,currencies",
        e,
      ),
    };
    const n = f("portfolioSummary,cohortStats,cohortTraceId,cohort_key,note,gap_reason", null);
    const z = f("unverified,preview,missing", 0);
    const qb = { ...n, excludedCounts: z, cohortQualifyingCount: 0, cohortExcluded: e };
    const q = (rows: unknown[]) => Promise.resolve(env({ rows, totalCount: rows.length, ...qb }));
    const rat = { ...f("metric,period_label,value", "4.10"), unit: "x", origin: "computed", ...n };
    const rv = { FIGI: "BBG0B" };
    const iRow = { key: "b", name: "Beta Corp", composite: "D", ratingRank: 23, rv };
    const cp1 = { ratio: { net_debt_to_ebitda: rat }, ratios: {} };
    const trRows = [{ key: "tr-99", issuerKey: "b", name: "Beta Tranche", rv, cp1 }];
    let release!: (r: Response) => void;
    let hold = false;
    vi.stubGlobal(
      "fetch",
      vi.fn((u: string, init?: RequestInit) => {
        if (u.endsWith("/meta")) return Promise.resolve(env(m));
        if (u.includes("/issuer/")) return Promise.resolve(env(iRow));
        if (typeof init?.body === "string" && init.body.includes('"mode":"instruments"')) {
          return q(hold ? [] : trRows);
        }
        if (!hold) return q([iRow]);
        return new Promise<Response>((res) => {
          release = res;
        });
      }),
    );
    render(h(CoverageWorkbench, { initialIssuerKey: "b" }));
    fireEvent.click(await screen.findByRole("button", { name: "Close" }));
    clk("Screener");
    const tbl = await screen.findByRole("table", { name: "Screener table" });
    expect(tbl).toHaveAttribute("aria-rowcount", "2");
    const ch = screen.getByText(/^Columns \(/).closest("details");
    if (!ch) throw new Error("missing chooser");
    expect(within(ch).queryByLabelText("FIGI")).toBeNull();
    clk("Instruments");
    const tr = await screen.findByRole("row", { name: /Beta Tranche/ });
    expect(tr).toHaveAttribute("aria-current", "true");
    expect(tr.className).toContain("bg-surface-selected");
    expect(within(tr).getByText("computed")).toBeVisible();
    fireEvent.click(await within(ch).findByLabelText("FIGI"));
    clk("FIGI");
    expect(hdr(/FIGI/)).toHaveAttribute("aria-sort", "ascending");
    hold = true;
    clk("Monitor");
    expect(screen.getByText("Updating view…")).toBeVisible();
    expect(screen.queryByText("Beta Tranche")).toBeNull();
    release(env({ rows: [iRow], totalCount: 1, ...qb }));
    expect(await screen.findByRole("table", { name: "Monitor Summary Table" })).toBeVisible();
    clk("Screener");
    expect(await screen.findByText("No instruments match current filters")).toBeVisible();
    hold = false;
    clk("Issuers");
    const liveTbl = await screen.findByRole("table", { name: "Screener table" });
    expect(within(liveTbl).queryByRole("columnheader", { name: "FIGI" })).toBeNull();
    expect(hdr(/Issuer/)).toHaveAttribute("aria-sort", "ascending");
  });
});
