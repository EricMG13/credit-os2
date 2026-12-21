import { createElement as h } from "react";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CoverageWorkbench } from "./CoverageWorkbench";
import { ScreenerLens } from "./ScreenerLens";
import * as P from "./screenerPacks";
import { useVirtualRows } from "./useVirtualRows";
import type { QueryRow, SortSpec } from "./workbenchTypes";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals().restoreAllMocks();
});
const e: never[] = [];
const f = (ks: string, v: unknown) => Object.fromEntries(ks.split(",").map((k) => [k, v]));
const h0 = { schemaVersion: 2, snapshotRevision: "r1", generatedAt: "2026-12-06", warnings: e };
const env = (data: unknown, rev = "r1") => Response.json({ ...h0, snapshotRevision: rev, data });
const col = (id: string) => {
  const c = P.availableColumnsForMode("issuers").find((x) => x.id === id);
  if (!c) throw new Error(id);
  return c;
};
const cell = (row: QueryRow, id: string) => P.screenerCell(row, col(id), null).text;
const clk = (n: string) => fireEvent.click(screen.getByRole("button", { name: n }));
const settle = (name: string) => act(() => Promise.resolve(clk(name)));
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
  return P.sortScreenerRows(rows, [{ field: id, dir: d }], null)
    .map((r) => vals[Number(r.key)] ?? "")
    .join(",");
};

describe("screenerPacks", () => {
  it("compares sort specs with sameSort", () => {
    const asc: SortSpec = { field: "issuer.name", dir: "asc" };
    const desc: SortSpec = { field: "issuer.name", dir: "desc" };
    const sector: SortSpec = { field: "run.sector", dir: "asc" };
    expect(P.sameSort(undefined, undefined)).toBe(true);
    expect(P.sameSort([], [])).toBe(true);
    expect(P.sameSort([asc, sector], [{ ...asc }, { ...sector }])).toBe(true);
    expect(P.sameSort([asc, sector], [sector, asc])).toBe(false);
    expect(P.sameSort([asc], [sector])).toBe(false);
    expect(P.sameSort([asc], [desc])).toBe(false);
    expect(P.sameSort([asc], [asc, sector])).toBe(false);
    expect(P.sameSort([asc], undefined)).toBe(false);
    expect(P.sameSort(undefined, [])).toBe(false);
  });

  it("sorts saved fields by type with missing values last", () => {
    const forecasts = [true, false, null, "Yes"];
    const rows = [10, 2, "Beta", NaN, true, null].map((tag, i) => ({
      key: "abcdef".charAt(i),
      runSector: "Tech",
      completeness: { report: true, forecast: forecasts[i] },
      taxonomy: { l1: i < 2 ? ["Zulu", "Alpha"][i] : null },
      rv: { ...f("tag", tag), ask: ["2", "10"][i] ?? null },
      maturity: ["2029-01-01", "2026-01-01"][i] ?? null,
    }));
    const forecast = "completeness.forecast";
    const keys = (input: QueryRow[], sort: SortSpec[]) =>
      Array.from(P.sortScreenerRows(input, sort, null), (r) => r.key).join("");
    const secondary = ["run.sector", "taxonomy.l1"].map(
      (field) => ({ field, dir: "asc" }) as const,
    );
    expect(keys(rows.slice(0, 3), secondary)).toBe("bac");
    const sorts = (dir: P.SortDirection) =>
      [forecast, "rv.tag", "rv.ask", "maturity"].map((field) => keys(rows, [{ field, dir }]));
    expect(sorts("asc")).toEqual(["dabcef", "bacdef", "abcdef", "bacdef"]);
    expect(sorts("desc")).toEqual(["dabcef", "cabdef", "bacdef", "abcdef"]);
  });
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
      cell(
        {
          key: "x",
          currency: ccy,
          sizeUnit: ccy && `${ccy} millions`,
          rv: { Size: i ? 500 : 1055 },
        },
        "rv.Size",
      ),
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
    expect(iIds).toEqual([
      "rv.RV Signal",
      "rv.DM vs Peer",
      "rv.Peer 3Y DM",
      "rv.Peer Basis",
      "rv.Bloomberg",
      "rv.FIGI",
    ]);
    expect(tog(b, "rv.FIGI", "issuers")).toEqual(b);
    expect(san(both, "issuers")).toEqual(b);
    expect(tog(o, "issuer.name", "issuers")).toEqual(o);
    expect(san(["rv.FIGI"], "issuers")).toEqual(o);
    expect(sz).toEqual(["$1,055m", "€500m", "CHF 500m", "500"]);
    const s1: QueryRow = {
      key: "a",
      sizeUnit: "USD millions",
      currency: "EUR",
      rv: { Size: "40" },
    };
    const s2: QueryRow = {
      key: "b",
      sizeUnit: "EUR millions",
      currency: null,
      rv: { Size: "500" },
    };
    expect([cell(s1, "rv.Size"), cell(s2, "rv.Size")]).toEqual(["$40m", "€500m"]);
    expect(cell(cov, "covenant.headroom_x")).toBe("0.45x");
    expect(cell(cov, "covenant.headroom_pct")).toBe("12.3 pp");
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

const HELP =
  "From the desk's RV sheet as saved. It depends on the sheet's filters and settings at that time. Not a Credit OS calculation.";
const DESK = ["rv.RV Signal", "rv.DM vs Peer", "rv.Peer 3Y DM", "rv.Peer Basis"];
const EIGHT = [
  ["rv.Loan Name", "Loan name", "Market & RV", undefined, undefined],
  ["rv.Issue Date", "Issue date", "Market & RV", undefined, undefined],
  ["rv.Sponsor", "Sponsor", "Issuer", undefined, undefined],
  ["rv.Domiciled", "Domicile", "Issuer", undefined, undefined],
  ["rv.RV Signal", "Desk RV signal", "Market & RV", undefined, true],
  ["rv.DM vs Peer", "Desk DM vs peer (bps)", "Market & RV", "bps", true],
  ["rv.Peer 3Y DM", "Desk peer 3Y DM (bps)", "Market & RV", "bps", true],
  ["rv.Peer Basis", "Desk peer basis", "Market & RV", undefined, true],
] as const;
const icol = (id: string) => {
  const c = P.availableColumnsForMode("instruments").find((x) => x.id === id);
  if (!c) throw new Error(`no instruments column ${id}`);
  return c;
};
const lens = (mode: P.ScreenerMode) => {
  const onViewStateChange = vi.fn();
  const props = { sort: [{ field: "issuer.name", dir: "asc" as const }], columns: null, mode };
  const rows: QueryRow[] = [];
  render(
    h(ScreenerLens, {
      ...props,
      rows,
      totalCount: 0,
      onModeChange: () => {},
      onViewStateChange,
      onIssuer: () => {},
    }),
  );
  return onViewStateChange;
};

describe("desk RV columns", () => {
  it("appends the two desk columns to the Market & RV pack in Instruments mode only", () => {
    const inst = P.packColumns("market_rv", "instruments");
    expect(inst.slice(-2).map((c) => c.label)).toEqual(["Desk RV signal", "Desk DM vs peer (bps)"]);
    expect(inst.at(-3)?.id).toBe("rv.ΔYTD");
    const ids = P.packColumns("market_rv", "issuers").map((c) => c.id);
    expect(ids).toContain("rv.ΔYTD");
    expect(ids.filter((id) => DESK.includes(id))).toEqual([]);
  });
  it("defines the eight columns as ruled, in order after rv.ΔYTD", () => {
    const shape = (c: P.ScreenerColumn) => [c.id, c.label, c.group, c.unit, c.instrumentsOnly];
    const at = (m: P.ScreenerMode) => {
      const all = P.availableColumnsForMode(m);
      return all.slice(all.findIndex((c) => c.id === "rv.ΔYTD") + 1);
    };
    expect(at("instruments").slice(0, 8).map(shape)).toEqual(EIGHT.map((r) => [...r]));
    expect(at("issuers").slice(0, 4).map(shape)).toEqual(EIGHT.slice(0, 4).map((r) => [...r]));
    expect(at("issuers").some((c) => DESK.includes(c.id))).toBe(false);
  });
  it("returns the help text alone for the desk four and for no other of the eight", () => {
    for (const id of DESK) expect(P.screenerColumnHelp(icol(id))).toBe(HELP);
    for (const id of ["rv.Loan Name", "rv.Issue Date", "rv.Sponsor", "rv.Domiciled"])
      expect(P.screenerColumnHelp(icol(id)) ?? "").not.toContain("Not a Credit OS calculation");
  });
  it("gives only the desk four a title in the Instruments chooser", () => {
    lens("instruments");
    const chooserButton = screen.getByRole("button", { name: /^Columns \d+$/ });
    fireEvent.click(chooserButton);
    const chooser = chooserButton.closest<HTMLElement>(".cs-cov-chooser");
    if (!chooser) throw new Error("missing chooser");
    const entries = within(chooser)
      .getAllByRole("checkbox")
      .map((box) => box.closest("li") as HTMLElement);
    const titles = (li: HTMLElement) =>
      [li, ...li.querySelectorAll("*")].flatMap((n) => n.getAttribute("title") ?? []);
    const drawn = Object.fromEntries(entries.map((li) => [li.textContent, titles(li)]));
    expect(entries.length).toBeGreaterThan(8);
    for (const label of [
      "Desk RV signal",
      "Desk DM vs peer (bps)",
      "Desk peer 3Y DM (bps)",
      "Desk peer basis",
    ])
      expect(drawn[label]).toEqual([HELP]);
    const others = Object.entries(drawn).filter(([label]) => !label.startsWith("Desk "));
    expect(others.length).toBe(entries.length - 4);
    expect(others.filter(([, ts]) => ts.length > 0)).toEqual([]);
  });
  it("draws desk values as written", () => {
    const rich = P.screenerCell(
      { key: "a", rv: { "RV Signal": "RICH" } },
      icol("rv.RV Signal"),
      null,
    );
    const cheap = P.screenerCell(
      { key: "b", rv: { "RV Signal": "CHEAP" } },
      icol("rv.RV Signal"),
      null,
    );
    expect([rich.text, cheap.text]).toEqual(["RICH", "CHEAP"]);
    const dm = P.screenerCell(
      { key: "c", rv: { "DM vs Peer": -120 } },
      icol("rv.DM vs Peer"),
      null,
    );
    expect(dm.text).toBe("(120bps)");
  });
  it("hands the pack's columns for the mode to onViewStateChange", () => {
    const issuers = lens("issuers");
    fireEvent.click(screen.getByRole("tab", { name: "Market & RV" }));
    const ids = issuers.mock.lastCall?.[0] as string[];
    expect(ids).toContain("rv.ΔYTD");
    expect(ids.filter((id) => DESK.includes(id))).toEqual([]);
    cleanup();
    const instruments = lens("instruments");
    fireEvent.click(screen.getByRole("tab", { name: "Market & RV" }));
    expect((instruments.mock.lastCall?.[0] as string[]).slice(-2)).toEqual([
      "rv.RV Signal",
      "rv.DM vs Peer",
    ]);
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
  it.each([false, true])(
    "exports only supplied recommendation columns (supplied=%s)",
    async (supplied) => {
      const meta = {
        totalCount: 1,
        rvLoaded: true,
        taxonomy: f("l1,l2,deskGroup", e),
        signalState: null,
        ...f(
          "runSectors,runStates,portfolios,recReferences,watchlists,periods,ratingBuckets,pathways,currencies",
          e,
        ),
      };
      const row = {
        key: "a",
        name: "Alpha Corp",
        creditScore: 2,
        ...(supplied ? { status: "proposed", finalRecommendation: "Modest OW" } : {}),
      };
      let proposalAvailable = supplied;
      const gatedProposal = [{ id: "rec.final", reason: "gated:W-02" }];
      const exported: { columns?: string[] }[] = [];
      vi.stubGlobal("fetch", (url: string, init?: RequestInit) => {
        if (url.endsWith("/meta")) return Promise.resolve(env(meta));
        const body = typeof init?.body === "string" ? init.body : "";
        if (url.endsWith("/export")) {
          exported.push(JSON.parse(body) as { columns?: string[] });
          return Promise.resolve(new Response("CSV"));
        }
        if (!proposalAvailable && body.includes('"sort":[{"field":"rec.final"')) {
          return Promise.resolve(
            Response.json(
              { error: "invalid_request", message: "field_not_available" },
              { status: 400 },
            ),
          );
        }
        return Promise.resolve(
          env({
            rows: [proposalAvailable ? row : { ...row, finalRecommendation: null }],
            totalCount: 1,
            excludedCounts: { unverified: 0, preview: 0, missing: 0 },
            unavailableFields: proposalAvailable ? [] : gatedProposal,
          }),
        );
      });
      vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
      render(h(CoverageWorkbench));
      fireEvent.click(await screen.findByRole("button", { name: "Screener" }));
      const heading = await screen.findByRole("button", { name: "Recommendation" });
      expect(heading).toHaveProperty("disabled", !supplied);
      await settle("Export CSV");
      expect(exported[0]?.columns).toContain("rec.credit_score");
      expect(exported[0]?.columns?.includes("rec.final")).toBe(supplied);
      if (supplied) {
        proposalAvailable = false;
        fireEvent.click(heading);
        await waitFor(() => expect(heading).toBeDisabled());
        expect(screen.getByRole("table", { name: "Screener table" })).toBeVisible();
      }
    },
  );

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

  it("keeps Screener in sync", { timeout: 30_000 }, async () => {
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
    const stats = { count: 3, median: "5.5", cohort_key: ["k"] };
    const rat = { ...n, unit: "x", origin: "computed", value: "6.53", cohort_key: ["k"] };
    const rv = { FIGI: "BBG0B" };
    const covenants = (headroom: string) => ({ tests: [t(true, "×", headroom)] });
    const cp1 = {
      ratio: { net_debt_to_ebitda: rat },
      ratios: {},
      series: { net_debt_to_ebitda: ["5.2", null, "6.53"].map((value) => ({ value })) },
    };
    const issuer = { key: "b", name: "Beta Corp", composite: "B2", ratingRank: 15, rv, cp1 };
    const rec = { status: "proposed", finalRecommendation: "Modest OW" };
    const ratings = [{ agency: "Moody's", symbol: "B2", date: "2024-09-30", watch: null }];
    const iRow = { ...issuer, ...rec, ratings, covenants: covenants("0E-8") };
    const tranche = (key: string, name: string) => ({
      ...iRow,
      key,
      issuerKey: "b",
      rv: { ...rv, "Loan Name": name },
    });
    const trRows = [tranche("b-1", "Beta Tranche"), tranche("b-2", "Beta Senior")];
    const moreIssuers = [
      iRow,
      { key: "a", name: "Alpha Corp", covenants: covenants("0.45") },
      { key: "z", name: "Zeta Corp", composite: "NR" },
    ];
    let release!: (r: Response) => void;
    let hold = false;
    let rev = "r1";
    let inspectedIssuer = "";
    const [queries, exports]: [string[], string[]] = [[], []];
    const exportReplies: (string | number)[] = ["r2", "", "", 413, 500, "r3", "r4", "r5"];
    const queryData = { ...n, excludedCounts: z, cohortExcluded: e };
    const result = (rows: unknown[]) => {
      const cohortStats = rev === "r1" ? null : stats;
      const cohort = { cohortStats, cohortQualifyingCount: cohortStats?.count ?? 0 };
      return env({ ...queryData, ...cohort, rows, totalCount: rows.length }, rev);
    };
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => {});
    vi.stubGlobal("fetch", (u: string, init?: RequestInit) => {
      if (u.startsWith("/connected/screens") || u === "/connected/watchlists")
        return new Response(null, { status: 404 });
      if (u.endsWith("/meta")) return Promise.resolve(env(m));
      if (u.includes("/issuer/")) {
        inspectedIssuer = u;
        return Promise.resolve(env(iRow));
      }
      const body = typeof init?.body === "string" ? init.body : "";
      if (u.endsWith("/export")) {
        exports.push(body);
        const next = exportReplies.shift();
        if (!next) return Promise.resolve(new Response("CSV"));
        if (typeof next === "number") {
          const error = next === 413 ? "export_too_large" : "internal";
          return Promise.resolve(Response.json({ error }, { status: next }));
        }
        rev = next;
        const error = { error: "snapshot_expired", currentRevision: rev };
        return Promise.resolve(Response.json(error, { status: 410 }));
      }
      queries.push(body);
      if (hold)
        return new Promise<Response>((resolve) => {
          release = resolve;
        });
      const issuers = rev === "r1" ? [iRow] : moreIssuers;
      return Promise.resolve(result(body.includes('"mode":"instruments"') ? trRows : issuers));
    });
    const box = (name: string) => screen.getByRole("checkbox", { name: `Select ${name}` });
    const select = (name: string) => fireEvent.click(box(name));
    const alert = (m: RegExp | string) => expect(screen.getByRole("alert")).toHaveTextContent(m);
    const { container } = render(h(CoverageWorkbench, { initialIssuerKey: "b" }));
    fireEvent.click(await screen.findByRole("button", { name: "Close" }));
    clk("Screener");
    const tbl = await screen.findByRole("table", { name: "Screener table" });
    expect(tbl).toHaveAttribute("aria-rowcount", "2");
    const chooserButton = () => screen.getByRole("button", { name: /^Columns \d+$/ });
    fireEvent.click(chooserButton());
    const ch = chooserButton().closest<HTMLElement>(".cs-cov-chooser");
    if (!ch) throw new Error("missing chooser");
    expect(within(ch).queryByLabelText("FIGI")).toBeNull();
    fireEvent.click(chooserButton());
    clk("Instruments");
    const tr = await screen.findByRole("row", { name: /Beta Tranche/ });
    expect(tr).toHaveAttribute("aria-current", "true");
    expect(tr.className).toContain("bg-surface-selected");
    expect(within(tr).queryByText(/computed/i)).toBeNull();
    expect(screen.queryByLabelText("Above cohort median")).toBeNull();
    fireEvent.click(chooserButton());
    const instrumentChooser = chooserButton().closest<HTMLElement>(".cs-cov-chooser");
    if (!instrumentChooser) throw new Error("missing instrument chooser");
    fireEvent.click(await within(instrumentChooser).findByLabelText("FIGI"));
    fireEvent.click(chooserButton());
    clk("FIGI");
    expect(hdr(/FIGI/)).toHaveAttribute("aria-sort", "ascending");
    hold = true;
    clk("Monitor");
    expect(screen.getByText("Updating view…")).toBeVisible();
    expect(screen.queryByText("Beta Tranche")).toBeNull();
    release(result([iRow]));
    expect(await screen.findByRole("table", { name: "Monitor Summary Table" })).toBeVisible();
    clk("Screener");
    expect(screen.getByRole("table", { name: "Screener table" })).toBeVisible();
    expect(queries.at(-1)).toContain('"field":"issuer.name"');
    release(result([]));
    expect(await screen.findByText("No instruments match current filters")).toBeVisible();
    hold = false;
    clk("Issuers");
    const liveTbl = await screen.findByRole("table", { name: "Screener table" });
    expect(within(liveTbl).queryByRole("columnheader", { name: "FIGI" })).toBeNull();
    expect(hdr(/Issuer/)).toHaveAttribute("aria-sort", "ascending");
    clk("Instruments");
    const trBox = await screen.findByRole("checkbox", { name: "Select Beta Corp · Beta Tranche" });
    fireEvent.click(trBox);
    hold = true;
    clk("Composite rating");
    for (const name of ["Export CSV", "Inspect first", "Clear selection", "Export selected CSV"])
      expect(screen.getByRole("button", { name })).toBeDisabled();
    await act(() => {
      release(result(trRows));
      return Promise.resolve();
    });
    hold = false;
    await settle("Export CSV");
    expect(trBox).not.toBeChecked();
    expect(queries.at(-1)).toContain('"snapshotRevision":"r2"');
    expect(click).toHaveBeenCalledTimes(1);
    await settle("Issuers");
    for (const text of ["30 Sep 2024", "Proposed"]) expect(screen.getByText(text)).toBeVisible();
    expect(screen.queryByText("Moody's")).toBeNull();
    const betaRow = screen.getByRole("row", { name: /Beta Corp/ });
    const ratingTrigger = within(betaRow).getByRole("button", { name: /B2.*30 Sep 2024/ });
    fireEvent.keyDown(document.body, { key: "Tab" });
    act(() => {
      ratingTrigger.focus();
    });
    expect(await screen.findByRole("tooltip")).toHaveTextContent(/Moody's.*B2.*30 Sep 2024/s);
    fireEvent.keyDown(ratingTrigger, { key: "Escape" });
    await waitFor(() => {
      expect(screen.queryByRole("tooltip")).toBeNull();
    });
    expect(screen.getByLabelText("Above cohort median")).toBeVisible();
    expect(container.querySelector("[data-temperature]")).toBeNull();
    expect(screen.queryByRole("button", { name: "Display" })).toBeNull();
    expect(screen.queryByRole("switch", { name: "Pastel Shading" })).toBeNull();
    expect(screen.queryByRole("switch", { name: "Sparklines" })).toBeNull();
    expect(screen.queryByRole("img", { name: "Net leverage trend" })).toBeNull();
    clk("Heatmap");
    expect(screen.getByRole("radio", { name: /^Off/ })).toHaveAttribute("aria-checked", "true");
    fireEvent.keyDown(screen.getByRole("radio", { name: /^Off/ }), { key: "Escape" });
    fireEvent.click(screen.getByRole("tab", { name: "Risk, Covenants & Posture" }));
    await settle("Minimum covenant headroom (x)");
    expect(hdr(/headroom \(x\)/)).toHaveAttribute("aria-sort", "ascending");
    expect(screen.getAllByRole("row")[1]).toHaveTextContent("Beta Corp");
    expect(screen.getByText("0.00x")).toBeVisible();
    await act(() =>
      Promise.resolve(fireEvent.click(screen.getByRole("tab", { name: "Credit Overview" }))),
    );
    await act(() => Promise.resolve(fireEvent.click(screen.getByLabelText("Issuer"))));
    select("Zeta Corp");
    await settle("Export selected CSV");
    expect(click).toHaveBeenCalledTimes(2);
    expect(JSON.parse(exports.at(-1) ?? "{}") as unknown).toMatchObject({
      sort: [{ field: "run.sector", dir: "asc" }],
    });
    expect(exports.at(-1)).toContain('"values":["z"]');
    await settle("Export CSV");
    alert("Export exceeds size or row limit — narrow filters and retry.");
    await settle("Export CSV");
    alert("CSV export failed — retry shortly.");
    await settle("Export CSV");
    alert(/snapshot expired/);
    expect(queries.at(-1)).toContain('"snapshotRevision":"r3"');
    expect(box("Zeta Corp")).not.toBeChecked();
    select("Beta Corp");
    await settle("Instruments");
    expect(screen.getByText("Selected 2 tranches for 1 issuer")).toBeVisible();
    expect(box("Beta Corp · Beta Tranche")).toBeChecked();
    inspectedIssuer = "";
    await settle("Inspect first");
    expect(inspectedIssuer).toContain("/issuer/b?");
    expect(screen.getByRole("button", { name: "Close" })).toBeVisible();
    clk("Close");
    await settle("Export selected CSV");
    expect(exports.at(-1)).toContain('"field":"tranche.key"');
    alert(/re-select instruments/);
    expect(queries.at(-1)).toContain('"snapshotRevision":"r5"');
    expect(exports).toHaveLength(8);
    expect(screen.queryByText(/^\d+ selected$/)).toBeNull();
    select("Beta Corp · Beta Tranche");
    select("Beta Corp · Beta Senior");
    await settle("Issuers");
    expect(screen.getByText("Mapped 2 selected instruments to 1 issuer")).toBeVisible();
    expect(box("Beta Corp")).toBeChecked();
  });
});

describe("U14-S03 minimum covenant headroom", () => {
  const tests = [
    { name: "Net leverage", applies: true, unit: "x", headroom: "0.80" },
    { name: "Gross leverage", applies: true, unit: "x", headroom: "-0.50" },
    { name: "Interest cover", applies: false, unit: "x", headroom: "-99" },
    { name: "Equity cure", applies: true, unit: "pp", headroom: "4.0" },
    { name: "Liquidity", applies: true, unit: "pp", headroom: "-5.0" },
  ];
  const row: QueryRow = { key: "min", name: "Minimum fixture", covenants: { tests } };

  it("U14-S03 draws the minimum applicable headroom in its own unit, never the inapplicable one", () => {
    const multiple = cell(row, "covenant.headroom_x");
    expect(multiple).toMatch(/0\.50\s?[x×]/u);
    expect(multiple).not.toMatch(/99|0\.80/u);
    const points = cell(row, "covenant.headroom_pct");
    expect(points).toMatch(/5\.0\s?pp/u);
    expect(points).not.toMatch(/99|4\.0|%/u);
  });

  it("U14-S03 headings say minimum and keep the multiple apart from percentage points", () => {
    expect(col("covenant.headroom_x").label).toMatch(/minimum/i);
    expect(col("covenant.headroom_x").label).toMatch(/\(\s*[x×]\s*\)/u);
    expect(col("covenant.headroom_pct").label).toMatch(/minimum/i);
    expect(col("covenant.headroom_pct").label).toMatch(/\(\s*pp\s*\)/u);
  });
});
