import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { CoverageWorkbench } from "./CoverageWorkbench";
import { TraceDrawer } from "./IssuerInspector";
import { resolveColumns, screenerCell } from "./screenerPacks";
import type { QueryRow } from "./workbenchTypes";

const acme = { key: "acme:co", name: "Acme" };
const peer = { key: "peer", name: "Peer" };
const url = "/connected/coverage/issuer/acme%3Aco";
const hash = "a".repeat(64);
const m = "net_debt_to_ebitda";
const operands = [
  { module: "CP-1", output: "CP-1.md", sha256: hash },
  { exactNumerator: "13", exactDenominator: "4", issuerKey: "name:Acme (ACME US)" },
  { metric: m, period: "FY2024", value: "4.88", unit_kind: "multiple", unit_raw: "US$m" },
  { metric: m, period: "FY2024", value: "3.2549", unit: "x", source: "FY2024 credit metrics" },
  { written_heading: "Net sales", raw_text: "7940", unit_kind: "money", unit_raw: "USD millions" },
  { raw_text: "0.59", written_heading: "Gross margin fraction", unit: "" },
  { raw_text: "Not supplied: no margin", unit: "%", gap_reason: "Not supplied: no margin" },
  { raw_text: "2.50", status: "Estimated", qualification: "CP-L10-derived", note: "net interest" },
  { issuerKey: "id:tdg", issuerName: "id:tdg", value: "3.10" },
  { issuerKey: "id:tdg / BL4793859", value: "2.10" },
  { issuerKey: "a", issuerName: "CP-10-linked borrowing", value: "1.50" },
  ...Array.from({ length: 43 }, (_, value) => ({ issuerKey: String(value), value })),
];
const z: string[] = [];
const l = { runSectors: z, runStates: z, portfolios: z, watchlists: z, periods: z, totalCount: 2 };
const meta = {
  ...l,
  taxonomy: { l1: z, l2: ["Industrials"], deskGroup: z },
  recReferences: [{ kind: "standing", key: "clo", label: "CLO" }],
};
const cp1 = { ratio: { [m]: { value: "3.2549", unit: "x", origin: "computed" } } };
const ratings = [{ agency: "S&P", symbol: "B+", date: "2024-09-30", watch: "*-" }];
const rec = { status: "proposed", finalRecommendation: "Modest OW", cp1, ratings };
const iss = {
  ...acme,
  composite: "B+",
  traceId: "issuer-acme",
  ...rec,
  tranches: [
    {
      key: "loan",
      assetClass: "bond",
      rv: { "Loan Type": "   " },
      maturity: { text: "2027-11-07" },
    },
  ],
};
const ex = { preview: 0, unverified: 0, missing: 0 };
const ok = (d: object, snapshotRevision = "rev") =>
  Response.json({ data: d, schemaVersion: 2, snapshotRevision, warnings: [] });
const gone = (c: string) =>
  Response.json({ error: "snapshot_expired", currentRevision: c }, { status: 410 });
function reply(address: string, rev?: string) {
  const { pathname: p, searchParams: q } = new URL(address, location.origin);
  if (p.startsWith("/connected/screens") || p === "/connected/watchlists")
    return new Response("{}", { status: 404 });
  if (p.endsWith("/meta")) return ok(meta);
  if (p === url) return ok(iss);
  if (p.endsWith("/issuer/peer")) return ok(peer);
  if (p.endsWith("/query")) {
    const rows = rev ? [{ ...peer, name: `Peer ${rev}` }] : [acme, peer];
    const cohortTraceId = rev ? `T${rev.slice(1)}` : "T1";
    return ok({ rows, totalCount: rows.length, excludedCounts: ex, cohortTraceId }, rev);
  }
  if (p.endsWith("/issuer")) {
    const r = q.get("snapshotRevision");
    return r === "R3" ? ok({ ...acme, name: "Alpha R3" }, r) : gone(r === "rev" ? "R2" : "R3");
  }
  const off = Number(q.get("offset"));
  const res = { formula: "CP-DR-derived measure", totalOperands: 54, offset: off };
  return ok({ ...res, operands: operands.slice(off, off + 50) });
}
function mount(key?: string) {
  const rev = (b: unknown) => (typeof b === "string" ? b.match(/"(R[23])"/)?.[1] : undefined);
  const uStr = (u: RequestInfo | URL) => (typeof u === "string" ? u : "url" in u ? u.url : u.href);
  const f = vi.fn<typeof fetch>((u, i) => Promise.resolve(reply(uStr(u), rev(i?.body))));
  vi.stubGlobal("fetch", f);
  render(<CoverageWorkbench initialIssuerKey={key} />);
  return f;
}
afterEach(cleanup);
afterEach(vi.unstubAllGlobals);
const t = "/connected/coverage/trace";
const press = (b: HTMLElement) => (act(b.focus.bind(b)), fireEvent.click(b));
const btn = (n: string | RegExp, r = within(document.body)) => r.getByRole("button", { name: n });
const choose = async (l: string, o: string) => {
  fireEvent.click(await screen.findByRole("button", { name: new RegExp(`${l}\\*?$`) }));
  fireEvent.click(await screen.findByRole("option", { name: o }));
};
const shown = (r: Pick<typeof screen, "getByText">, xs: (string | RegExp)[]) => {
  for (const x of xs) expect(r.getByText(x)).toBeVisible();
};
it("renders inspector, switches peers, paginates trace, and restores focus", async () => {
  const f = mount();
  await choose("Scope", "Sector · Industrials");
  await choose("Recommendation reference", "Standing · CLO");
  const row = await screen.findByRole("button", { name: "Open details for Acme" });
  press(row);
  const inspector = await screen.findByRole("dialog", { name: "Issuer inspector" });
  const d = within(inspector);
  await d.findByRole("heading", { name: "Acme" });
  const qs = "scopeKind=sector&scopeKey=Industrials&recRefKind=standing&recRefKey=clo";
  expect(f.mock.lastCall?.[0]).toBe(`${url}?snapshotRevision=rev&${qs}`);
  expect(d.getAllByText("B+")).toHaveLength(2);
  expect(d.getByTitle("on watch *-")).toBeVisible();
  shown(d, ["30 Sep 2024", "Proposed", "3.25x", "Composite rating"]);
  expect(d.queryByText("3.2549x")).toBeNull();
  expect(d.queryByRole("link", { name: "Open full report →" })).toBeNull();
  expect(d.getAllByText("–")).toHaveLength(9);
  const tranches = within(d.getByRole("grid", { name: "Tranche and RV summary" }));
  expect(tranches.getByText("2027-11-07")).toHaveClass("whitespace-nowrap");
  const trigger = btn("Trace for Key credit ratios", d);
  expect(trigger).toHaveClass("min-h-8", "min-w-8");
  const [tf, rf] = [vi.spyOn(trigger, "focus"), vi.spyOn(row, "focus")];
  press(trigger);
  const trace = await screen.findByRole("dialog", { name: "Trace" });
  const td = within(trace);
  expect(await td.findByText("1–50 of 54")).toBeVisible();
  shown(td, ["Research questions-derived measure", "CP-10-linked borrowing", "Acme", /^0\.59$/]);
  shown(td, [hash, "CP-1 · CP-1.md", "Exact fraction 13 / 4", /4\.88x/, /7940 USD millions/]);
  shown(td, ["FY2024 · 3.2549x", "FY2024 credit metrics"]);
  expect(td.getAllByText("tdg")).toHaveLength(2);
  expect(trace).not.toHaveTextContent(/US\$m|ACME US|id:tdg|BL4793859|CP-DR|CP-L10|0\.59%|margin%/);
  expect(trace).toHaveTextContent(/2\.50.*Estimated.*net interest.*Short credit snapshot-derived/);
  press(btn("Next", td));
  expect(await td.findByText("51–54 of 54")).toBeVisible();
  expect(f.mock.lastCall?.[0]).toBe(`${t}/issuer-acme?snapshotRevision=rev&offset=50&limit=50`);
  fireEvent.keyDown(document.activeElement ?? document.body, { key: "Escape" });
  await expect.poll(() => tf.mock.calls).toContainEqual([{ preventScroll: true }]);
  expect(trigger).toHaveFocus();
  press(btn("Peer", d));
  expect(await d.findByRole("heading", { name: "Peer" })).toBeVisible();
  fireEvent.keyDown(btn("Close", d), { key: "Escape" });
  await expect.poll(() => rf.mock.calls).toContainEqual([{ preventScroll: true }]);
  expect(row).toHaveFocus();
  await waitFor(() => expect(inspector).not.toBeInTheDocument());
});

it("falls back from a blank Loan Type to the projected asset class", async () => {
  mount(acme.key);
  const grid = await screen.findByRole("grid", { name: "Tranche and RV summary" });
  expect(await within(grid).findByText("bond")).toBeVisible();
});

it("AK-C3: names a tranche by Loan Name, then Loan Type", async () => {
  const leg = (key: string, rv: object) => ({
    key,
    assetClass: "bond",
    rv,
    maturity: { text: "-" },
  });
  const tranches = [
    leg("l1", { "Loan Name": "SYN1 TL B 1L USD", "Loan Type": null }),
    leg("l6", { "Loan Name": null, "Loan Type": "B" }),
  ];
  const f = vi.fn<typeof fetch>((u) => {
    const address = typeof u === "string" ? u : "url" in u ? u.url : u.href;
    const issuer = new URL(address, location.origin).pathname === url;
    return Promise.resolve(issuer ? ok({ ...iss, tranches }) : reply(address));
  });
  vi.stubGlobal("fetch", f);
  render(<CoverageWorkbench initialIssuerKey={acme.key} />);
  const grid = await screen.findByRole("grid", { name: "Tranche and RV summary" });
  expect(await within(grid).findByText("SYN1 TL B 1L USD")).toBeVisible();
  expect(within(grid).queryByText("bond")).toBeNull();
  expect(within(grid).getByText("B")).toBeVisible();
});

it("draws 3Y DM and YTM as the Screener rounds them, without the unit", async () => {
  const [dmCol, ytmCol] = resolveColumns(
    ["rv.mid_3y_dm", "rv.mid_ytm"],
    "market_rv",
    "instruments",
  );
  if (!dmCol || !ytmCol) throw new Error("Screener columns are unavailable");
  const screener = (rv: object, c: typeof dmCol) =>
    screenerCell({ key: "l", rv } as QueryRow, c, null).text;
  const draw = async (rv: object) => {
    cleanup();
    const tranches = [{ key: "l", assetClass: "bond", rv, maturity: { text: "-" } }];
    const f = vi.fn<typeof fetch>((u) => {
      const address = typeof u === "string" ? u : "url" in u ? u.url : u.href;
      const issuer = new URL(address, location.origin).pathname === url;
      return Promise.resolve(issuer ? ok({ ...iss, tranches }) : reply(address));
    });
    vi.stubGlobal("fetch", f);
    render(<CoverageWorkbench initialIssuerKey={acme.key} />);
    const grid = await screen.findByRole("grid", { name: "Tranche and RV summary" });
    const g = within(grid);
    await g.findAllByRole("gridcell");
    const heads = g.getAllByRole("columnheader").map((x) => x.textContent);
    const cells = Array.from(g.getAllByRole("row")[1]?.children ?? []) as HTMLElement[];
    const at = (header: string) => cells[heads.indexOf(header)] as HTMLElement;
    return { dm: at("3Y DM (bps)"), ytm: at("YTM (%)") };
  };
  const titled = (c: HTMLElement) =>
    [c, ...c.querySelectorAll("[title]")].flatMap((x) => x.getAttribute("title") ?? []);
  const a = { mid_ytm: "8.109999999999999", mid_3y_dm: "340" };
  expect(screener(a, ytmCol)).toBe("8.1%");
  expect(screener(a, dmCol)).toBe("340bps");
  const legA = await draw(a);
  expect(legA.ytm).toHaveTextContent(/^8\.1$/);
  expect(titled(legA.ytm)).toEqual(["8.109999999999999"]);
  expect(legA.dm).toHaveTextContent(/^340$/);
  const legB = await draw({ mid_ytm: null, mid_3y_dm: null });
  for (const c of [legB.ytm, legB.dm]) {
    expect(c).toHaveTextContent(/^–$/);
    expect(titled(c)).toEqual([]);
  }
  const neg = { mid_ytm: null, mid_3y_dm: "-120.4" };
  expect(screener(neg, dmCol)).toBe("(120bps)");
  const legC = await draw(neg);
  expect(legC.dm).toHaveTextContent(/^\(120\)$/);
  expect(titled(legC.dm)).toEqual(["-120.4"]);
  const pctInBps = await draw({ mid_ytm: "340bps", mid_3y_dm: "3.40%" });
  expect(pctInBps.dm).toHaveTextContent(/^3\.40%$/);
  expect(titled(pctInBps.dm)).toEqual(["3.40%"]);
  expect(pctInBps.ytm).toHaveTextContent(/^340bps$/);
  expect(titled(pctInBps.ytm)).toEqual(["340bps"]);
});

it.each([
  [{ issuerKey: "acme", issuerName: "   " }, "Acme Inc"],
  [{ issuerKey: "bolt", issuerName: "name:   " }, "bolt"],
])("draws the next usable trace label for %o", async (operand, expected) => {
  vi.stubGlobal("fetch", () =>
    Promise.resolve(ok({ formula: "Published handoffs", totalOperands: 1, operands: [operand] })),
  );
  render(
    <TraceDrawer
      traceId="issuer-acme"
      snapshotRevision="rev"
      peers={[{ key: "acme", name: "Acme Inc" }]}
      onClose={vi.fn()}
    />,
  );
  expect(await screen.findByText(expected)).toBeVisible();
});

it.each([0, 1, 3, 50])("does not paginate a trace with %i operands", async (totalOperands) => {
  const operands = Array.from({ length: totalOperands }, (_, i) => ({
    metric: "Published leverage",
    value: i === 0 ? "3.2549" : String(i),
  }));
  render(
    <TraceDrawer
      traceId="short-trace"
      snapshotRevision="rev"
      peers={[]}
      localTrace={{ formula: "Original sources", operands }}
      onClose={vi.fn()}
    />,
  );
  const trace = within(await screen.findByRole("dialog", { name: "Trace" }));
  expect(
    await trace.findByText(totalOperands === 0 ? "No operands on this page." : "3.2549"),
  ).toBeVisible();
  expect(trace.queryByRole("button", { name: "Previous" })).toBeNull();
  expect(trace.queryByRole("button", { name: "Next" })).toBeNull();
  expect(trace.queryByText(/^\d+–\d+ of \d+$/)).toBeNull();
});

it("recovers R1->R2->R3 on Retry and clears refreshed alert", async () => {
  const f = mount("name:Example A/S");
  press(await screen.findByRole("button", { name: "Try again" }, { timeout: 5000 }));
  expect(screen.getByText("Coverage snapshot refreshed")).toBeVisible();
  expect(await screen.findByRole("heading", { name: "Alpha R3" })).toBeVisible();
  const r2 = "/connected/coverage/issuer?snapshotRevision=R2&issuerKey=name%3AExample+A%2FS";
  expect(f.mock.calls.filter(([u]) => u === r2)).toHaveLength(1);
  expect(btn("Peer R3")).toBeVisible();
  fireEvent.click(btn("Close"));
  fireEvent.click(btn("Cohort trace"));
  expect(f.mock.lastCall?.[0]).toBe(`${t}/T3?snapshotRevision=R3&offset=0&limit=50`);
  fireEvent.click(btn("Close"));
  await choose("Scope", "Sector · Industrials");
  await expect.poll(() => screen.queryByText("Coverage snapshot refreshed")).toBeNull();
});

it("updates workbench TraceDrawer in place on mid-exit switch, resets offset, and does not steal focus", async () => {
  const monitor = {
    rated: 2,
    cappedCount: 0,
    outlooks: {},
    runStates: {},
    recommendations: {},
    rvLoaded: true,
    hasCovenants: false,
    hasDownside: false,
    medianRank: null,
    medianDm: "350",
    medianDmTraceId: "T-dm",
    medianChange: null,
  };
  const f = vi.fn<typeof fetch>((u) => {
    const addr = typeof u === "string" ? u : "url" in u ? u.url : u.href;
    const { pathname: p } = new URL(addr, location.origin);
    if (p.endsWith("/query")) {
      return Promise.resolve(
        ok({ rows: [acme, peer], totalCount: 2, excludedCounts: ex, cohortTraceId: "T1", monitor }),
      );
    }
    return Promise.resolve(reply(addr));
  });
  vi.stubGlobal("fetch", f);
  render(<CoverageWorkbench />);

  const cohortBtn = await screen.findByRole("button", { name: "Cohort trace" });
  const dmBtn = await screen.findByRole("button", { name: "Trace for median Mid 3Y DM" });
  const cohortFocus = vi.spyOn(cohortBtn, "focus");

  press(cohortBtn);
  const dialog = await screen.findByRole("dialog", { name: "Trace" });
  const td = within(dialog);
  expect(await td.findByText("1–50 of 54")).toBeVisible();
  press(btn("Next", td));
  expect(await td.findByText("51–54 of 54")).toBeVisible();

  const modal = dialog.parentElement;
  const overlay = modal?.parentElement;
  if (!modal || !overlay) throw new Error("Expected modal and overlay");
  let finish!: () => void;
  const promise = new Promise<void>((resolve) => {
    finish = resolve;
  });
  for (const el of [modal, overlay]) {
    Object.defineProperty(el, "getAnimations", {
      value: () => [{ playState: "running", finished: promise }],
    });
  }
  cohortFocus.mockClear();
  fireEvent.keyDown(dialog, { key: "Escape" });
  expect(dialog).toBeInTheDocument();

  press(dmBtn);
  expect(screen.getByRole("dialog", { name: "Trace" })).toBe(dialog);
  expect(await td.findByText("1–50 of 54")).toBeVisible();
  expect(f.mock.calls.some(([u]) => u === `${t}/T-dm?snapshotRevision=rev&offset=0&limit=50`)).toBe(
    true,
  );
  // Wait a frame: old trace rAF must not steal focus back to Cohort trace.
  await act(async () => {
    await new Promise<void>((resolve) => {
      requestAnimationFrame(() => {
        resolve();
      });
    });
  });
  expect(cohortFocus).not.toHaveBeenCalled();
  await waitFor(() => {
    expect(dialog.contains(document.activeElement)).toBe(true);
  });

  fireEvent.keyDown(document.activeElement ?? document.body, { key: "Escape" });
  await act(async () => {
    finish();
    await promise;
  });
  await waitFor(() => expect(dialog).not.toBeInTheDocument());
  await waitFor(() => expect(dmBtn).toHaveFocus());
});

it("U13-A2-RV01 live range survives deferred offset 50", async () => {
  let releaseLast!: (response: Response) => void;
  const lastPage = new Promise<Response>((resolve) => {
    releaseLast = resolve;
  });
  const fetch = vi.fn<typeof globalThis.fetch>((input) => {
    const address = typeof input === "string" ? input : "url" in input ? input.url : input.href;
    const { pathname, searchParams } = new URL(address, location.origin);
    expect(pathname).toBe(`${t}/issuer-acme`);
    expect(searchParams.get("snapshotRevision")).toBe("rev");
    expect(searchParams.get("limit")).toBe("50");
    return searchParams.get("offset") === "50" ? lastPage : Promise.resolve(reply(address));
  });
  vi.stubGlobal("fetch", fetch);
  render(<TraceDrawer traceId="issuer-acme" snapshotRevision="rev" peers={[]} onClose={vi.fn()} />);
  const dialog = within(await screen.findByRole("dialog", { name: "Trace" }));
  const liveSelector = '[aria-live="polite"], [role="status"]';
  const start = (await dialog.findByText("1–50 of 54")).closest(liveSelector);
  expect(start).not.toBeNull();
  const next = btn("Next", dialog);
  press(next);
  const nextUrl = `${t}/issuer-acme?snapshotRevision=rev&offset=50&limit=50`;
  await waitFor(() => {
    expect(fetch.mock.lastCall?.[0]).toBe(nextUrl);
  });
  const stayedMounted = start?.isConnected;
  const stayedFocused = document.activeElement === next;
  const disabledWhilePending = next.getAttribute("aria-disabled");
  releaseLast(reply(nextUrl));
  const end = (await dialog.findByText("51–54 of 54")).closest(liveSelector);
  expect(stayedMounted).toBe(true);
  expect(end).toBe(start);
  expect(stayedFocused).toBe(true);
  expect(disabledWhilePending).toBe("true");
  expect(next).toHaveFocus();
});
