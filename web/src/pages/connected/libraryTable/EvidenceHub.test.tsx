import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { ReportLibrary } from "../LibraryIndex";
import { resetIqCapabilityForTests } from "../iq/api";

const ridge = /Kestrel Ridge/;
const ok = { available: true, state: "available" };
const absent = { available: false, state: "absent" };
const unavailable = { ...absent, state: "unavailable" };
const asOf = "2026-11-20";
const snapshot = "credit_snapshot";
const earnings = "earnings_update";
const entry = { title: "Full", date: asOf, period: "FY26", metrics: {} };
const issuer = (key: string, name: string) => ({ ...entry, id: `run-${key}`, name, issuer: key });
const real = [
  issuer("ridge", "Kestrel Ridge"),
  issuer("wh", "Withheld Co"),
  issuer("unv", "Unverified Co"),
];
const runs = Object.fromEntries(
  real.map(({ id, issuer }) => {
    const pathway = issuer === "wh" ? earnings : snapshot;
    return [issuer, { folder: id, issuerKey: `${issuer}-key`, pathway }];
  }),
);
const chips = (R: object, F = absent, C = absent, M = absent, S = absent) => ({ R, F, C, M, S });
const signal = { ...ok, count7d: 3 };
const delivered = { ...ok, state: "Delivered", pathway: snapshot };
const partial = { ...ok, state: "Partial", pathway: earnings };
const unverified = { ...absent, state: "Unverified", pathway: snapshot };
const withheld = { ...absent, state: "withheld", withheld: true, reason: "CP-2G: " };
const portfolio = {
  key: "clo",
  name: "CLO",
  portfolioScope: "standing",
  issuerKeys: ["ridge-key"],
};

const library = (signalState = "ok") => ({
  catalogue: { real },
  workspace: { runs },
  completeness: {
    "ridge-key": chips(delivered, ok, ok, ok, signalState === "ok" ? signal : unavailable),
    "wh-key": chips(partial, withheld),
    "unv-key": chips(unverified, absent, absent, absent, unavailable),
  },
  portfolios: [portfolio],
  watchlists: [
    { id: "w1", name: "Desk Shared", kind: "issuers", items: ["wh-key"] },
    { id: "w2", name: "Tranches", kind: "instruments", items: [], issuerKeys: ["ridge-key"] },
  ],
  signalState,
});

const doc = (issuer: string, issuerName: string, documentName: string, source: string) => ({
  issuerName,
  documentName,
  source,
  issuerKey: `${issuer}-key`,
  runFolder: `run-${issuer}`,
  documentType: documentName.split(".")[1],
  runAsOf: asOf,
  evidenceUrl: `/report/run-${issuer}#evidence`,
});
const D_R = { ...doc("ridge", "Kestrel Ridge", "Ridge_10Q.pdf", "SEC EDGAR"), date: "2026-11-01" };
const D_W = { ...doc("wh", "Withheld Co", "WhDeck.pptx", "Uploaded"), date: null };
const EV = { totalCount: 2, documents: [D_R, D_W] };

const stub = (
  lib: object = library(),
  reply: (u: string) => Response = () => Response.json(EV),
) => {
  const fn = vi.fn((u: string) =>
    Promise.resolve(u.startsWith("/connected/library/evidence") ? reply(u) : Response.json(lib)),
  );
  vi.stubGlobal("fetch", fn);
  return fn;
};
const pick = async (l: RegExp, o: string) => {
  fireEvent.click(screen.getByRole("button", { name: l }));
  fireEvent.click(await screen.findByRole("option", { name: o }));
};
const tone = (r: RegExp, n: string | RegExp, t: string) =>
  expect(within(row(r)).getByRole("button", { name: n })).toHaveAttribute("data-chip-tone", t);
const btn = (n: string | RegExp) => screen.getByRole("button", { name: n });
const tab = (n: string) => screen.getByRole("tab", { name: n });
const chg = (v: string) =>
  fireEvent.change(screen.getByRole("searchbox"), { target: { value: v } });
const row = (name: RegExp) => screen.getByRole("row", { name });
beforeEach(() => {
  resetIqCapabilityForTests();
  vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(600);
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/");
});

it("defaults to Issuers with R/F/C/M/S chips, issues 368/428/outage, empty-reason fallback, arrow-key focus", async () => {
  const fetch = stub(library("unavailable"));
  const { container } = render(<ReportLibrary />);
  await screen.findByRole("row", { name: ridge });
  expect(tab("Issuers")).toHaveAttribute("aria-selected", "true");
  expect(tab("Evidence Hub")).not.toHaveAttribute("aria-controls");
  // The page also reads the analyst-inputs capability exactly once (`/connected/context`).
  expect(fetch.mock.calls.filter(([url]) => url === "/connected/context")).toHaveLength(1);
  expect(fetch.mock.calls.filter(([url]) => url !== "/connected/context")).toHaveLength(1);
  expect(container.textContent).not.toMatch(/\bCP-[0-9A-Z]+\b|Ridge_10Q\.pdf|WhDeck\.pptx/);
  fireEvent.click(btn("Status & schedule"));
  tone(ridge, "Report: Delivered (Full credit assessment)", "green");
  tone(ridge, "Forecast: Published model available", "green");
  tone(ridge, "Signal unavailable", "unavailable");
  tone(/Withheld Co/, "Forecast withheld", "amber");
  tone(/Unverified Co/, /Report: Unverified/, "amber");
  act(() => {
    tab("Issuers").focus();
    fireEvent.keyDown(tab("Issuers"), { key: "ArrowRight" });
  });
  expect(tab("Evidence Hub")).toHaveAttribute("aria-selected", "true");
  expect(document.activeElement).toBe(tab("Evidence Hub"));
});

it("filters by Portfolio/Watchlists, fails closed on unknown URL scopes, hides in readOnly/preview/empty", async () => {
  window.history.replaceState(null, "", "/?portfolio=fund:r1:secret&watchlist=missing-wl");
  stub();
  render(<ReportLibrary />);
  const empty = await screen.findByText("No issuers match these filters.");
  expect(empty.parentElement?.textContent).not.toMatch(/fund:r1:secret|missing-wl/);
  expect(btn(/Portfolio/)).toBeVisible();
  expect(btn(/Watchlist/)).toBeVisible();
  fireEvent.click(btn("Clear filters"));
  await screen.findByRole("row", { name: ridge });
  await pick(/Portfolio/, "Standing · CLO");
  expect(row(ridge)).toBeVisible();
  expect(screen.queryByRole("row", { name: /Withheld Co/ })).toBeNull();
  fireEvent.click(btn("Clear filters"));
  await pick(/Watchlist/, "Desk Shared");
  expect(row(/Withheld Co/)).toBeVisible();
  await pick(/Watchlist/, "Tranches");
  expect(row(ridge)).toBeVisible();
  for (const [p, b] of [
    [{ readOnly: true }, library()],
    [{}, { ...library(), preview: { reason: "P" } }],
    [{}, { ...library(), portfolios: [], watchlists: [] }],
  ] as const) {
    cleanup();
    const address = b.watchlists.length ? "/?watchlist=missing-wl" : "/";
    window.history.replaceState(null, "", address);
    stub(b);
    render(<ReportLibrary {...p} />);
    await screen.findByRole("row", { name: ridge });
    expect(screen.queryByRole("button", { name: /Portfolio|Watchlist/ })).toBeNull();
  }
}, 15000);

it("mounts Evidence Hub at /?tab=evidence, supports truncated refetch and error/retry without stale fallback", async () => {
  window.history.replaceState(null, "", "/?tab=evidence");
  let fail = false;
  let trunc = false;
  const fn = stub(library(), (u) => {
    if (fail) return new Response("err", { status: 500 });
    if (!trunc) return Response.json(EV);
    if (u.includes("q=pptx")) return Response.json({ totalCount: 1, documents: [D_W] });
    return Response.json({ totalCount: u.includes("q=ridge") ? 1 : 5, documents: [D_R] });
  });
  render(<ReportLibrary />);
  const region = await screen.findByRole("region", { name: "Evidence hub table" });
  const table = within(region);
  expect(region).toHaveAttribute("tabindex", "0");
  expect(region).toHaveClass("cs-cov-table-wrap");
  expect(tab("Evidence Hub")).toHaveAttribute("aria-selected", "true");
  const link = table.getByRole("link", { name: /Ridge_10Q\.pdf/ });
  expect(link).toHaveAttribute("href", "/report/run-ridge#evidence");
  expect(link).toHaveClass("text-secondary", "min-h-8");
  for (const name of ["Document name", "Document type", "Run as of"]) {
    expect(table.getByRole("columnheader", { name })).toBeVisible();
  }
  expect(screen.getByRole("searchbox")).toHaveAttribute("maxlength", "200");
  chg("pptx");
  expect(table.getByText("WhDeck.pptx")).toBeVisible();
  expect(table.queryByText("Ridge_10Q.pdf")).toBeNull();
  fireEvent.click(btn("Clear filters"));
  await pick(/Source/, "SEC EDGAR");
  expect(table.getByText("Ridge_10Q.pdf")).toBeVisible();

  for (const isTrunc of [true, false]) {
    cleanup();
    trunc = isTrunc;
    fn.mockClear();
    resetIqCapabilityForTests();
    fail = !isTrunc;
    render(<ReportLibrary />);
    if (isTrunc) {
      await screen.findByText("Showing 1 of 5 documents");
      chg("   ");
      const urls = fn.mock.calls.map(([url]) => url);
      // The Evidence Hub tab does not read the analyst-inputs capability (`/connected/context`);
      // only the Issuers tab does, so a read here would be an extra one.
      expect(urls.filter((url) => url === "/connected/context")).toHaveLength(0);
      expect(urls.filter((url) => url !== "/connected/context")).toEqual([
        "/connected/library/evidence",
      ]);
      chg("pptx");
      expect(await screen.findByText("WhDeck.pptx")).toBeVisible();
      fail = true;
      chg("ridge");
    }
    await screen.findByText("Evidence documents could not be loaded");
    expect(screen.queryByText(/^(WhDeck\.pptx|Ridge_10Q\.pdf)$/)).toBeNull();
    fail = false;
    fireEvent.click(btn("Try again"));
    expect(await screen.findByText("Ridge_10Q.pdf")).toBeVisible();
  }
});

it("left-aligns text columns and renders human-readable HTML extract labels while filtering by raw documentType", async () => {
  window.history.replaceState(null, "", "/?tab=evidence");
  const htmDoc = {
    ...doc("alsn", "Allison Transmission", "ALSN_10K.htm.jsonl", "SEC EDGAR"),
    documentType: "htm.jsonl",
    date: "2026-03-01",
  };
  const fn = stub(library(), (u) => {
    if (u.includes("documentType=htm.jsonl")) {
      return Response.json({ totalCount: 1, documents: [htmDoc] });
    }
    return Response.json({
      totalCount: 5,
      documents: [D_R, htmDoc],
      facets: {
        documentTypes: ["pdf", "htm.jsonl"],
        sources: ["SEC EDGAR"],
        issuers: [
          { issuerKey: "ridge-key", issuerName: "Kestrel Ridge" },
          { issuerKey: "alsn-key", issuerName: "Allison Transmission" },
        ],
      },
    });
  });
  render(<ReportLibrary />);
  const region = await screen.findByRole("region", { name: "Evidence hub table" });
  const table = within(region);
  expect(region).toHaveClass("[&_th]:text-left!", "[&_td]:text-left!");
  expect(table.getByText("ALSN_10K")).toBeVisible();
  expect(table.queryByText(/\.htm\.jsonl/i)).toBeNull();
  const docLabel = table.getByLabelText("ALSN_10K.htm.jsonl");
  expect(docLabel).toHaveAttribute("title", "ALSN_10K.htm.jsonl");
  expect(table.getByRole("link", { name: /ALSN_10K\.htm\.jsonl/ })).toHaveAttribute(
    "href",
    "/report/run-alsn#evidence",
  );
  expect(table.getByText("HTML (extracted)")).toBeVisible();
  expect(table.queryByText("htm.jsonl")).toBeNull();

  await pick(/Document type/, "HTML (extracted)");
  expect(fn).toHaveBeenCalledWith(
    expect.stringContaining("documentType=htm.jsonl"),
    expect.anything(),
  );
  expect(await screen.findByText("ALSN_10K")).toBeVisible();
  expect(screen.getByLabelText("ALSN_10K.htm.jsonl")).toHaveAttribute(
    "title",
    "ALSN_10K.htm.jsonl",
  );
  expect(screen.queryByText("Ridge_10Q.pdf")).toBeNull();

  // Null runAsOf falls back to "–" rather than rendering blank
  cleanup();
  stub(library(), () =>
    Response.json({ totalCount: 1, documents: [{ ...htmDoc, runAsOf: null }] }),
  );
  render(<ReportLibrary />);
  const cellRegion = await screen.findByRole("region", { name: "Evidence hub table" });
  const docRow = within(cellRegion).getByRole("row", { name: /ALSN_10K/ });
  expect(within(docRow).getByText("–")).toBeVisible();
});

it("U12-L03 links each displayed filename to its existing Evidence destination", async () => {
  window.history.replaceState(null, "", "/?tab=evidence");
  const longName =
    "Ridge_2025_Annual_Report_with_Audited_Consolidated_Financial_Statements_and_Schedules.pdf";
  const longPdf = { ...D_R, documentName: longName };
  const html = {
    ...doc("alsn", "Allison Transmission", "ALSN_10K.htm.jsonl", "SEC EDGAR"),
    documentType: "htm.jsonl",
    date: "2026-03-01",
  };
  stub(library(), () => Response.json({ totalCount: 3, documents: [D_R, longPdf, html] }));
  render(<ReportLibrary />);
  const region = await screen.findByRole("region", { name: "Evidence hub table" });

  for (const [visible, raw, href] of [
    ["Ridge_10Q.pdf", "Ridge_10Q.pdf", "/report/run-ridge#evidence"],
    [longName, longName, "/report/run-ridge#evidence"],
    ["ALSN_10K", "ALSN_10K.htm.jsonl", "/report/run-alsn#evidence"],
  ] as const) {
    const row = within(region).getByText(visible, { exact: true }).closest("tr");
    if (!row) throw new Error(`Document row missing for ${raw}`);
    const document = within(row);
    const link = document.getByRole("link", { name: raw });
    expect(link).toHaveAttribute("href", href);
    expect(link).toHaveTextContent(visible);
    expect(link).toContainElement(document.getByText(visible, { exact: true }));
    expect(document.getAllByRole("link")).toEqual([link]);
    link.focus();
    expect(link).toHaveFocus();
  }
  expect(within(region).queryByRole("columnheader", { name: "Evidence" })).toBeNull();
  expect(within(region).getByText("HTML (extracted)", { exact: true })).toBeVisible();
});
