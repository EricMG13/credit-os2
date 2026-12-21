import type { ComponentProps } from "react";
import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ToggleChips } from "@/components/kit/ToggleChips";
import { CoverageWorkbench } from "./CoverageWorkbench";
import { envelope, workbenchMeta } from "./invariantFixture";
import { pill, pillButton } from "./ScreenerControls";
import { ScreenerLens } from "./ScreenerPreview";
import type { QueryRow } from "./workbenchTypes";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals().restoreAllMocks();
});

const CK = ["FY", "2025-Q4", "consolidated", "multiple", "USD"];
const levBase = { metric: "net_debt_to_ebitda", period_label: "FY2025", unit: "x", note: null };
const lev = (value: string) => ({
  ...levBase,
  value,
  origin: "computed" as const,
  cohort_key: CK,
  gap_reason: null,
});
const rows: QueryRow[] = [
  {
    key: "alpha",
    name: "Alpha Corp",
    runSector: "Technology",
    composite: "BB-",
    ratingRank: 13,
    status: "proposed",
    finalRecommendation: "Strong OW",
    creditScore: 2,
    cp1: {
      ratio: { net_debt_to_ebitda: lev("6.0") },
      series: { net_debt_to_ebitda: [{ value: "5.0" }, { value: "6.0" }] },
    },
  },
  {
    key: "beta",
    name: "Beta Labs",
    runSector: "Energy",
    composite: "B+",
    ratingRank: 14,
    cp1: { ratio: { net_debt_to_ebitda: lev("7.5") } },
  },
];
const band = { min: "3.2", q1: "3.2", median: "5.0", q3: "7.5", max: "7.5" };
const cohortStats = { count: 3, ...band, cohort_key: CK, excluded: [] };
const scene = (sceneRows: QueryRow[] = rows) => (
  <ScreenerLens
    rows={sceneRows}
    totalCount={sceneRows.length}
    cohortStats={cohortStats}
    mode="issuers"
    columns={null}
    sort={[{ field: "issuer.name", dir: "asc" }]}
    onModeChange={vi.fn()}
    onViewStateChange={vi.fn()}
    onIssuer={vi.fn()}
  />
);
const ACTIVE = ["border-success-edge", "bg-surface-selected", "text-pastel-blue-ink"] as const;
const heatRows: QueryRow[] = ["BB+", "BB", "B+", "B", "CCC"].map((composite, i) => ({
  key: `h${String(i)}`,
  name: `Issuer ${String(i + 1)}`,
  composite,
  ratingRank: [11, 12, 14, 15, 17][i],
  status: i ? "blank" : "proposed",
  finalRecommendation: i ? null : "Strong OW",
  ratings: [{ agency: "S&P", symbol: composite, watch: null, date: "2025-06-15" }],
  cp1: { ratio: { net_debt_to_ebitda: lev(`${String(i + 2)}.0`) } },
}));

describe("Screener design-grill answer key (AK-DG16 to AK-DG17)", () => {
  it("AK-DG16: renders Row 1 O-25 tabs above Row 2 Segmented and quiet right controls", () => {
    render(scene());
    const tabs = screen.getByRole("tablist", { name: "Column packs" });
    const mode = screen.getByRole("group", { name: "Screener mode" });
    expect(tabs.compareDocumentPosition(mode) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    expect(tabs).toHaveClass("before:bg-border-secondary");
    expect(tabs).not.toHaveClass("border-b");
    expect(tabs).not.toHaveClass("border-border-hairline");
    expect(within(tabs).getAllByRole("tab")).toHaveLength(5);
    const active = within(tabs).getByRole("tab", { name: "Credit Overview" });
    expect(active).toHaveAttribute("aria-selected", "true");
    expect(active).toHaveClass("text-sm", "font-semibold", "px-0.5", "pb-2.5", "pt-0");
    expect(active).toHaveClass("text-brand-secondary");
    expect(active).not.toHaveClass("pt-1");
    expect(active).not.toHaveClass("pb-2");
    expect(active.querySelector("[data-motion]")).toHaveClass("border-fg-brand-primary_alt");
    expect(screen.getByText("2 issuers")).toBeVisible();
    const issuers = within(mode).getByRole("button", { name: "Issuers" });
    expect(issuers).toHaveAttribute("aria-pressed", "true");
    expect(issuers.querySelector("[data-motion]")).toHaveClass("bg-surface-card");

    const cols = screen.getByRole("button", { name: "Columns 9" });
    expect(cols).toHaveClass("min-h-8", "shrink-0", "border-border-hairline");
    expect(cols.className).not.toMatch(/\bshadow-/);
    expect(cols.textContent).not.toMatch(/[()]/);
    expect(within(cols).getByText("9")).toHaveClass("bg-surface-subtle");
    expect(cols.querySelectorAll("svg")).toHaveLength(2);
    fireEvent.click(cols);
    fireEvent.click(screen.getByRole("checkbox", { name: "Currency" }));
    expect(screen.getByRole("button", { name: "Columns 10" })).toBeVisible();
    for (const t of within(tabs).getAllByRole("tab"))
      expect(t).toHaveAttribute("aria-selected", "false");
    const fullFin = within(tabs).getByRole("tab", { name: "Full Financials" });
    fireEvent.click(fullFin);
    expect(fullFin).toHaveAttribute("aria-selected", "true");

    const heat = screen.getByRole("button", { name: "Heatmap" });
    expect(screen.queryByRole("button", { name: "Display" })).toBeNull();
    expect(heat.className).not.toContain("shadow-");
    expect(heat).toHaveClass("min-h-8", "shrink-0", "border-border-hairline");
    expect(heat.querySelectorAll("svg")).toHaveLength(2);
    fireEvent.click(heat);
    const panel = document.getElementById(heat.getAttribute("aria-controls") ?? "");
    if (!panel) throw new Error("Missing Heatmap panel");
    expect(panel).toHaveClass("shadow-2", "bg-surface-raised");
    expect(within(panel).queryByRole("switch", { name: /Sparklines|Pastel Shading/ })).toBeNull();
    const grp = within(within(panel).getByRole("radiogroup", { name: "Heatmap shading" }));
    const [off, rel, col] = [/^Off/, /^Relative/, /^Collective/].map((n) =>
      grp.getByRole("radio", { name: n }),
    );
    if (!off || !rel || !col) throw new Error("Missing heatmap radios");
    expect([off, rel, col].map((r) => r.getAttribute("aria-checked"))).toEqual([
      "true",
      "false",
      "false",
    ]);
    fireEvent.keyDown(off, { key: "Escape" });
    expect([heat.getAttribute("aria-expanded"), document.activeElement]).toEqual(["false", heat]);

    const exp = screen.getByRole("button", { name: "Export CSV" });
    expect(exp).toHaveClass("shrink-0", "border-border-hairline");
    expect(exp.className).not.toContain("disabled:opacity-50");
    expect(exp.textContent).toBe("Export");
    expect(exp.querySelectorAll("svg")).toHaveLength(1);
  });

  it("AK-DG17: removes dots/computed text, gates Relative, and styles active pills", async () => {
    const { container } = render(scene(heatRows));
    const ws = screen.getByRole("region", { name: "Screener workspace" });
    const table = within(screen.getByRole("table", { name: "Screener table" }));
    const cellOf = (text: string) => table.getByText(text).closest('[role="cell"]');
    const qr = (r: string, n: string) => screen.queryByRole(r, { name: n });
    expect(within(ws).queryByText(/\bcomputed\b/i)).toBeNull();
    expect(table.getByRole("button", { name: "Composite rating" }).title).not.toMatch(/computed/i);
    expect(table.getByRole("button", { name: "Net leverage" }).title).not.toMatch(/computed|dot/i);
    expect(container.querySelectorAll('[class*="bg-pastel-"],[data-heatmap]')).toHaveLength(0);
    const leg = "Heatmap legend";
    const absent = [ws.querySelector("[data-temperature]"), qr("region", leg)];
    expect([...absent, qr("button", "Display")]).toEqual([null, null, null]);
    fireEvent.click(screen.getByRole("button", { name: "Heatmap" }));
    fireEvent.click(screen.getByRole("radio", { name: /^Relative/ }));
    expect(screen.getByRole("button", { name: "Heatmap · Relative" })).toHaveClass(...ACTIVE);
    expect(qr("region", leg)).toHaveTextContent("Relative · 5 issuers in current view");
    const [low, high, ow, rt] = ["2.00x", "6.00x", "Strong OW", "BB+"].map(cellOf);
    const attr = (c: Element | null | undefined) => c?.getAttribute("data-heatmap") ?? null;
    const g = (c: Element | null | undefined) => c?.classList.contains("bg-pastel-green-fill");
    expect([low, high, ow, rt].map(attr)).toEqual(["div-2", "div--2", null, "div-2"]);
    const r1 = /Rank 1 of 5 \(1 = best\)/.test(low?.getAttribute("title") ?? "");
    expect([g(low), g(rt), r1]).toEqual([true, true, true]);
    const rtW = within(rt as HTMLElement);
    expect(rtW.getByText("15 Jun 2025")).not.toHaveClass("text-text-small-strong");
    const trigger = rtW.getByRole("button", { name: /BB\+.*15 Jun 2025/ });
    fireEvent.keyDown(document.body, { key: "Tab" });
    act(() => {
      trigger.focus();
    });
    const tt = (await screen.findByRole("tooltip")).textContent;
    expect([/Rank 1 of 5 \(1 = best\)/.test(tt), /computed/i.test(tt)]).toEqual([true, false]);
    fireEvent.keyDown(trigger, { key: "Escape" });
    await waitFor(() => {
      expect(screen.queryByRole("tooltip")).toBeNull();
    });
    expect(within(ws).queryByText(/\bcomputed\b/i)).toBeNull();
    for (const el of ws.querySelectorAll("[title]"))
      expect(el.getAttribute("title") ?? "").not.toMatch(/computed/i);
    expect(table.queryByRole("img", { name: /trend/i })).toBeNull();

    cleanup();
    const opts = [
      { value: "FY", label: "FY" },
      { value: "LTM", label: "LTM" },
    ];
    render(
      <>
        {pillButton("Active pill", { "aria-pressed": true })}
        <ToggleChips label="Period" value="FY" onChange={vi.fn()} options={opts} />
      </>,
    );
    expect(pill(true)).toContain("border-success-edge");
    const activePill = screen.getByRole("button", { name: "Active pill" });
    const activeChip = screen.getByRole("radio", { name: "FY" });
    for (const el of [activePill, activeChip]) {
      expect(el).toHaveClass(
        "border-success-edge",
        "bg-surface-selected",
        "text-pastel-blue-ink",
        "focus-visible:outline-2",
      );
      expect(el.className).not.toMatch(/border-border-(?:strong|control)/);
    }
    const periodGroup = screen.getByRole("radiogroup", { name: "Period" });
    expect(periodGroup).toHaveClass("border-border-hairline");
  });

  it("AK-CS1: switches column packs without refetching when active sort survives", async () => {
    const e: never[] = [];
    const env = (data: unknown) =>
      Response.json({
        schemaVersion: 2,
        snapshotRevision: "r1",
        generatedAt: "2026-12-21",
        warnings: e,
        data,
      });
    const meta = {
      totalCount: 2,
      rvLoaded: true,
      taxonomy: { l1: e, l2: e, l3: e, subGroup: e, deskGroup: e },
      instrumentCurrencies: e,
      signalState: null,
      runSectors: e,
      runStates: e,
      portfolios: e,
      recReferences: e,
      watchlists: e,
      periods: e,
      ratingBuckets: e,
      pathways: e,
      currencies: e,
    };
    const queryData = {
      rows,
      totalCount: 2,
      portfolioSummary: null,
      signalState: null,
      excludedCounts: { unverified: 0, preview: 0, missing: 0 },
      cohortStats,
      cohortTraceId: null,
      cohortQualifyingCount: 3,
      cohortExcluded: e,
    };
    const queries: string[] = [];
    vi.stubGlobal("fetch", (url: string, init?: RequestInit) => {
      if (url.startsWith("/connected/screens") || url === "/connected/watchlists")
        return Promise.resolve(new Response(null, { status: 404 }));
      if (url.endsWith("/meta")) return Promise.resolve(env(meta));
      if (url.endsWith("/connected/coverage/query")) {
        queries.push(typeof init?.body === "string" ? init.body : "");
        return Promise.resolve(env(queryData));
      }
      return Promise.resolve(new Response(null, { status: 404 }));
    });
    render(<CoverageWorkbench initialSearch={new URLSearchParams("lens=screener")} />);
    await screen.findByRole("row", { name: /Alpha Corp/ });
    const initialQueries = queries.length;
    expect(initialQueries).toBeGreaterThan(0);
    expect(queries[0]).toContain('"sort":[{"field":"issuer.name","dir":"asc"}]');
    for (const label of ["Full Financials", "Market & RV"]) {
      fireEvent.click(screen.getByRole("tab", { name: label }));
      expect(screen.queryByText("Updating view…")).toBeNull();
      await act(() => Promise.resolve());
      expect(screen.getByRole("tab", { name: label })).toHaveAttribute("aria-selected", "true");
      expect(screen.queryByText("Updating view…")).toBeNull();
      expect(queries).toHaveLength(initialQueries);
    }
  });

  it("AK-CS5: reuses Collective, fetches/caches filtered, retries errors & races", async () => {
    const defer = () => {
      let resolve!: (value: Response) => void;
      const promise = new Promise<Response>((res) => {
        resolve = res;
      });
      return { promise, resolve };
    };
    type Slot = { d: ReturnType<typeof defer>; sig?: AbortSignal | null };
    type Q = { snapshotRevision?: string; mode?: string; filter?: unknown };
    const tick = () =>
      new Promise<void>((resolve) => {
        setTimeout(resolve, 0);
      });
    const queries: string[] = [];
    let fail = false;
    let gate: { rev: string; mode: string; nextRev?: string } | null = null;
    const held: Partial<Record<"load" | "col" | "next", Slot>> = {};
    const expired = (currentRevision: string) =>
      Response.json({ error: "snapshot_expired", currentRevision }, { status: 410 });
    const reply = (list: QueryRow[], snapshotRevision: string) => {
      const data = {
        rows: list,
        totalCount: list.length,
        excludedCounts: { unverified: 0, preview: 0, missing: 0 },
        cohortStats,
      };
      return snapshotRevision === "fixture"
        ? envelope(data)
        : Response.json({ schemaVersion: 2, snapshotRevision, warnings: [], data });
    };
    const pick = (mode: "Off" | "Collective") => {
      fireEvent.click(screen.getByRole("button", { name: /^Heatmap/ }));
      fireEvent.click(screen.getByRole("radio", { name: new RegExp(`^${mode}`) }));
    };
    const legend = () => screen.getByRole("region", { name: "Heatmap legend" });
    vi.stubGlobal("fetch", (url: string, init?: RequestInit) => {
      if (url.startsWith("/connected/screens") || url === "/connected/watchlists")
        return Promise.resolve(new Response(null, { status: 404 }));
      if (url.endsWith("/meta"))
        return Promise.resolve(envelope({ ...workbenchMeta, totalCount: 5 }));
      if (url.endsWith("/connected/coverage/query")) {
        const body = typeof init?.body === "string" ? init.body : "";
        queries.push(body);
        const q = JSON.parse(body) as Q;
        const rev = q.snapshotRevision ?? "fixture";
        const mode = q.mode ?? "issuers";
        const isFiltered = Boolean(q.filter);
        if (gate?.rev === rev && gate.mode === mode) {
          const slot: Slot = { d: defer(), sig: init?.signal };
          held[isFiltered ? "load" : "col"] = slot;
          return slot.d.promise;
        }
        if (gate?.nextRev === rev && isFiltered) {
          held.next = { d: defer(), sig: init?.signal };
          return held.next.d.promise;
        }
        if (isFiltered) return Promise.resolve(reply(heatRows.slice(0, 2), rev));
        const err = Response.json({ message: "" }, { status: 500 });
        return Promise.resolve(fail ? err : reply(heatRows, rev));
      }
      return Promise.resolve(new Response(null, { status: 404 }));
    });
    render(<CoverageWorkbench initialSearch={new URLSearchParams("lens=screener")} />);
    await screen.findByRole("row", { name: /Issuer 1/ });
    const unfiltered = queries.length;
    pick("Collective");
    await act(tick);
    expect(queries).toHaveLength(unfiltered);
    expect(legend()).toHaveTextContent("Collective · 5 issuers across coverage");
    pick("Off");
    const filtersBtn = screen.getByRole("button", { name: "Filters" });
    act(() => {
      filtersBtn.focus({ preventScroll: true });
    });
    fireEvent.click(filtersBtn);
    const drawer = within(await screen.findByRole("dialog", { name: "Filters" }));
    fireEvent.click(drawer.getByRole("checkbox", { name: "Has Forecast" }));
    fireEvent.click(drawer.getByRole("button", { name: "Apply" }));
    await waitFor(() => {
      expect(screen.queryByRole("row", { name: /Issuer 3/ })).toBeNull();
    });
    fail = true;
    const afterFilter = queries.length;
    pick("Collective");
    await screen.findByRole("button", { name: "Retry" });
    expect(legend()).toHaveTextContent("Collective · Coverage cohort could not be loaded");
    expect(queries).toHaveLength(afterFilter + 1);
    expect(JSON.parse(queries.at(-1) ?? "{}") as unknown).toMatchObject({
      scope: { kind: "all" },
      filter: null,
    });
    pick("Off");
    pick("Collective");
    const retry = await screen.findByRole("button", { name: "Retry" });
    expect(legend()).toHaveTextContent("Collective · Coverage cohort could not be loaded");
    expect(queries).toHaveLength(afterFilter + 2);
    fail = false;
    fireEvent.click(retry);
    await waitFor(() => {
      expect(legend()).toHaveTextContent("Collective · 5 issuers across coverage");
    });
    expect(screen.queryByText("Updating view…")).toBeNull();
    expect(screen.getByText("2.00x").closest('[role="cell"]')).toHaveAttribute(
      "data-heatmap",
      "div-2",
    );
    expect(queries).toHaveLength(afterFilter + 3);
    pick("Off");
    pick("Collective");
    await act(tick);
    expect(queries).toHaveLength(afterFilter + 3);
    const raceSwitch = async (
      btn: "Issuers" | "Instruments",
      rev: string,
      run: () => Promise<void>,
      nextRev?: string,
    ) => {
      const mode = btn.toLowerCase();
      gate = { rev, mode, nextRev };
      Object.assign(held, { load: undefined, col: undefined, next: undefined });
      fireEvent.click(screen.getByRole("button", { name: btn }));
      expect(screen.queryByText("Coverage snapshot refreshed")).toBeNull();
      await waitFor(() => {
        expect(held.load && held.col).toBeTruthy();
      });
      await act(run);
      if (nextRev) {
        expect(held.next?.sig?.aborted).toBe(false);
        await act(async () => {
          held.next?.d.resolve(reply(heatRows.slice(0, 2), nextRev));
          await tick();
        });
      }
      await screen.findByText("Coverage snapshot refreshed");
      await waitFor(() => {
        expect(legend()).toHaveTextContent(`Collective · 5 ${mode} across coverage`);
        expect(screen.queryByText("Updating view…")).toBeNull();
      });
    };
    await raceSwitch("Instruments", "fixture", async () => {
      held.col?.d.resolve(expired("r2"));
      await tick();
      expect(held.load?.sig?.aborted).toBe(true);
      held.load?.d.resolve(reply(heatRows.slice(0, 2), "fixture"));
      await tick();
    });
    const r2 = (b: string) => b.includes('"snapshotRevision":"r2"');
    expect(queries).toHaveLength(afterFilter + 7);
    expect(queries.some((b) => r2(b) && b.includes("completeness.forecast"))).toBe(true);
    expect(queries.filter((b) => r2(b) && !b.includes("completeness.forecast"))).toHaveLength(1);
    await raceSwitch("Issuers", "r2", async () => {
      held.col?.d.resolve(reply(heatRows, "r3"));
      await tick();
      expect(held.load?.sig?.aborted).toBe(true);
      held.load?.d.resolve(reply(heatRows.slice(0, 2), "r2"));
      await tick();
    });
    const r3 = queries.filter((b) => b.includes('"snapshotRevision":"r3"'));
    expect(queries).toHaveLength(afterFilter + 10);
    expect(r3).toHaveLength(1);
    expect(r3[0]).toContain("completeness.forecast");
    await raceSwitch(
      "Instruments",
      "r3",
      async () => {
        held.load?.d.resolve(expired("r4"));
        await tick();
        expect(held.next).toBeDefined();
        expect(held.col?.sig?.aborted).toBe(false);
        held.col?.d.resolve(reply(heatRows.slice(0, 4), "r3"));
        await tick();
      },
      "r4",
    );
    const firstR4 = queries.findIndex((b) => b.includes('"snapshotRevision":"r4"'));
    expect(firstR4).toBeGreaterThan(-1);
    expect(queries.slice(firstR4).some((b) => b.includes('"snapshotRevision":"r3"'))).toBe(false);
    const beforeToggle = queries.length;
    pick("Off");
    pick("Collective");
    await act(tick);
    expect(queries).toHaveLength(beforeToggle);
  });
});

const lens = (
  rows: QueryRow[],
  initialPack?: ComponentProps<typeof ScreenerLens>["initialPack"],
) => (
  <ScreenerLens
    rows={rows}
    totalCount={rows.length}
    mode="issuers"
    columns={null}
    initialPack={initialPack}
    sort={[{ field: "issuer.name", dir: "asc" }]}
    onModeChange={vi.fn()}
    onViewStateChange={vi.fn()}
    onIssuer={vi.fn()}
  />
);
const scored: QueryRow[] = [
  {
    key: "cap",
    name: "Capped Co",
    composite: "B+",
    ratingRank: 14,
    ratings: [{ agency: "Moody's", symbol: "B1", watch: null, date: "2025-02-28" }],
    creditScore: 3,
    status: "proposed",
    finalRecommendation: "MW",
    capped: true,
    capReason: "Liquidity cap",
  },
  { key: "none", name: "Blank Co", status: "blank", finalRecommendation: null, creditScore: null },
];

describe("U14 Screener vocabulary and chooser", () => {
  it("U14-S03 names the recommendation column and keeps Proposed and capped beside the cell", () => {
    render(lens(scored, "credit_scorecard"));
    expect(screen.getByRole("columnheader", { name: /^Recommendation/ })).toBeVisible();
    const table = within(screen.getByRole("table", { name: "Screener table" }));
    const capped = within(table.getByRole("row", { name: /Capped Co/ }));
    expect(capped.getByText("Proposed")).toBeVisible();
    expect(capped.getByText("capped")).toBeVisible();
    const blank = within(table.getByRole("row", { name: /Blank Co/ }));
    expect(blank.queryByText("Proposed")).toBeNull();
    expect(blank.queryByText("capped")).toBeNull();
  });

  it("U14-S03 shows credit score 3 against its 1 to 5 scale", () => {
    render(lens(scored, "credit_scorecard"));
    const table = within(screen.getByRole("table", { name: "Screener table" }));
    const header = table.getByRole("columnheader", { name: /credit score/i });
    const row = table.getByRole("row", { name: /Capped Co/ });
    const scaleInHeader = /1\s*[–-]\s*5/u.test(header.textContent);
    const scaleInCell = /\b3\s*(?:\/|of|out of)\s*5\b/u.test(row.textContent);
    expect(scaleInHeader || scaleInCell).toBe(true);
  });

  it("U14-S03 / AK-CS2: draws composite and latest date with agency tooltip", async () => {
    const ratingRows: QueryRow[] = [
      {
        key: "dual",
        name: "Dual Co",
        composite: "BB-",
        ratingRank: 13,
        ratings: [
          { agency: "Moody's", symbol: "B1", watch: null, date: "2025-02-28" },
          { agency: "S&P", symbol: "BB-", watch: "Neg", date: "2025-06-15" },
        ],
      },
      {
        key: "undated",
        name: "Undated Co",
        composite: "B+",
        ratingRank: 14,
        runAsOf: "2025-12-31",
        ratings: [
          { agency: "Moody's", symbol: "B1", watch: null, date: null },
          { agency: "Fitch", symbol: "B+", watch: null, date: "Not stated" },
        ],
      },
      { key: "nr-empty", name: "Unrated Empty", composite: "NR", ratingRank: null },
      {
        key: "nr-agency",
        name: "Unrated Agency",
        composite: "NR",
        ratingRank: null,
        ratings: [{ agency: "Moody's", symbol: "Caa1", watch: null, date: "2025-04-10" }],
      },
    ];
    const focusByKeyboard = (el: HTMLElement) => {
      fireEvent.keyDown(document.body, { key: "Tab" });
      act(() => {
        el.focus();
      });
    };
    render(lens(ratingRows, "credit_scorecard"));
    const tableEl = screen.getByRole("table", { name: "Screener table" });
    const table = within(tableEl);
    const ratingIndex = table
      .getAllByRole("columnheader")
      .findIndex((el) => /Composite rating/.test(el.textContent));
    if (ratingIndex < 0) throw new Error("Missing Composite rating column");
    const ratingCell = (name: RegExp) => {
      const cell = table.getByRole("row", { name }).children.item(ratingIndex);
      if (!(cell instanceof HTMLElement)) throw new Error("Missing rating cell");
      return cell;
    };

    const dualCell = ratingCell(/Dual Co/);
    expect(dualCell).toHaveTextContent("BB-");
    expect(dualCell).toHaveTextContent("15 Jun 2025");
    expect(dualCell).not.toHaveTextContent(/Moody's|S&P|B1|Neg/);
    const dualTrigger = within(dualCell).getByRole("button", { name: /BB-.*15 Jun 2025/ });
    focusByKeyboard(dualTrigger);
    const dualTip = await screen.findByRole("tooltip");
    expect(tableEl).not.toContainElement(dualTip);
    expect(dualTip.querySelector(".shadow-2")).not.toBeNull();
    expect(dualTip.querySelectorAll("span.block").length).toBeGreaterThanOrEqual(2);
    expect(dualTip).toHaveTextContent("Composite BB-");
    expect(dualTip).toHaveTextContent(/Moody's.*B1.*28 Feb 2025/s);
    expect(dualTip).toHaveTextContent(/S&P.*BB-.*watch\s*:?\s*Neg.*15 Jun 2025/is);
    fireEvent.keyDown(dualTrigger, { key: "Escape" });
    await waitFor(() => {
      expect(screen.queryByRole("tooltip")).toBeNull();
    });

    const undatedCell = ratingCell(/Undated Co/);
    expect(within(undatedCell).getByText("B+")).toBeVisible();
    expect(within(undatedCell).getByText(/date not stated/i)).toHaveClass("sr-only");
    expect(undatedCell).not.toHaveTextContent(/31 Dec 2025|2025-12-31|Moody's|Fitch|B1/);

    const nrEmptyCell = ratingCell(/Unrated Empty/);
    expect(nrEmptyCell).toHaveTextContent("–");
    expect(within(nrEmptyCell).queryByRole("button")).toBeNull();

    const nrAgencyCell = ratingCell(/Unrated Agency/);
    expect(nrAgencyCell).not.toHaveTextContent(/Moody's|Caa1|10 Apr 2025/);
    const nrTrigger = within(nrAgencyCell).getByRole("button", { name: "–" });
    focusByKeyboard(nrTrigger);
    const nrTip = await screen.findByRole("tooltip");
    expect(tableEl).not.toContainElement(nrTip);
    expect(nrTip.querySelector(".shadow-2")).not.toBeNull();
    expect(nrTip).toHaveTextContent("Agency ratings");
    expect(nrTip).toHaveTextContent(/Moody's.*Caa1.*10 Apr 2025/s);
    fireEvent.keyDown(nrTrigger, { key: "Escape" });
    await waitFor(() => {
      expect(screen.queryByRole("tooltip")).toBeNull();
    });
  });

  it("AK-CS2: compares partial, full, invalid, and timestamped agency dates", () => {
    const dateRows: QueryRow[] = [
      {
        key: "full-vs-year",
        name: "Alpha Date",
        composite: "BB",
        ratingRank: 12,
        ratings: [
          { agency: "Moody's", symbol: "Ba2", watch: null, date: "2025" },
          { agency: "S&P", symbol: "BB", watch: null, date: "2025-06-15" },
        ],
      },
      {
        key: "year-vs-prior",
        name: "Beta Date",
        composite: "B+",
        ratingRank: 14,
        ratings: [
          { agency: "Moody's", symbol: "B1", watch: null, date: "2025-12-31" },
          { agency: "S&P", symbol: "B+", watch: null, date: "2026" },
        ],
      },
      {
        key: "timestamp-vs-invalid",
        name: "Gamma Date",
        composite: "B",
        ratingRank: 15,
        ratings: [
          { agency: "Moody's", symbol: "B2", watch: null, date: "2025-13-45" },
          { agency: "S&P", symbol: "B", watch: null, date: "2025-06-05T12:00:00Z" },
        ],
      },
    ];
    render(lens(dateRows, "credit_scorecard"));
    const table = within(screen.getByRole("table", { name: "Screener table" }));
    const alpha = table.getByRole("row", { name: /Alpha Date/ });
    expect(alpha).toHaveTextContent("15 Jun 2025");
    const beta = table.getByRole("row", { name: /Beta Date/ });
    expect(beta).toHaveTextContent("2026");
    expect(beta).not.toHaveTextContent("31 Dec 2025");
    const gamma = table.getByRole("row", { name: /Gamma Date/ });
    expect(gamma).toHaveTextContent("5 Jun 2025");
    expect(gamma).not.toHaveTextContent("2025-13-45");
  });

  it("U14-S04 shows a visible Custom state after a column change and groups the chooser", () => {
    render(lens(scored));
    const columns = screen.getByRole("button", { name: "Columns 9" });
    fireEvent.click(columns);
    const panel = document.getElementById(columns.getAttribute("aria-controls") ?? "");
    if (!panel) throw new Error("Missing Columns panel");
    const groups = within(panel).getAllByRole("group");
    const names = groups.map((group) => group.getAttribute("aria-label") ?? group.textContent);
    for (const expected of ["Issuer", "Financials", "Market & RV", "Scorecard", "Risk & Posture"])
      expect(names.some((name) => name.startsWith(expected))).toBe(true);
    const currency = within(panel).getByRole("checkbox", { name: "Currency" });
    const owner = groups.find((group) => group.contains(currency));
    expect(
      (owner?.getAttribute("aria-label") ?? owner?.textContent ?? "").startsWith("Issuer"),
    ).toBe(true);
    fireEvent.click(currency);
    // "Customize columns" is the chooser's own heading; the state word is Custom on its own.
    const state = screen
      .queryAllByText(/\bcustom\b/i)
      .filter((el) => !panel.contains(el) && !/customize/i.test(el.textContent));
    expect(state.length).toBeGreaterThan(0);
  });

  it("U14-S04 guard: Sparklines and Pastel Shading are removed; Heatmap defaults to Off", () => {
    render(lens(scored));
    expect(screen.queryByRole("button", { name: "Display" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Heatmap" }));
    expect(screen.queryByRole("switch", { name: /Sparklines|Pastel Shading/ })).toBeNull();
    expect(screen.getByRole("radio", { name: /^Off/ })).toHaveAttribute("aria-checked", "true");
  });
});
