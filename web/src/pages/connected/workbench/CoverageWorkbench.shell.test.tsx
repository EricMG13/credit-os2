import { readFileSync } from "node:fs";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { askAhead } from "../ahead";
import { Coverage } from "../Coverage";
import { PreviewReport } from "../startAction";
import { COVERAGE_META_ADDRESS } from "./workbenchApi";
import type {
  CompareRequest,
  CoverageEnvelope,
  QueryPayload,
  QuerySpec,
  TracePage,
} from "./workbenchTypes";
const meta = {
  totalCount: 8,
  rvLoaded: true,
  taxonomy: { l1: [], l2: ["Industrials"], deskGroup: [] },
  runSectors: [],
  runStates: [],
  portfolios: [],
  recReferences: [{ kind: "standing", key: "clo", label: "CLO" }],
  watchlists: [{ id: "desk", name: "Desk", kind: "issuers", items: ["a/b"] }],
  periods: ["FY:2024-Q4", "9M:2024-Q3"],
};
const metric = "net_debt_to_ebitda";
const ratio = { metric, value: "3.25", unit: "x", origin: "computed" };
const issuer = "CP-10 Holdings";
const issuerRow = { name: /CP-10 Holdings/ };
const issuerData = {
  key: "a/b",
  name: issuer,
  cp1: {
    ratio: { [metric]: ratio },
    ratios: { "FY:2024-Q4": { [metric]: { ...ratio, value: "" } } },
  },
};
const envelope = (data: object, snapshotRevision = "rev-1", warnings: string[] = []) =>
  Response.json({ schemaVersion: 2, snapshotRevision, generatedAt: "2024-12-31", warnings, data });
const result = (revision = "rev-1", selected = [issuerData]) =>
  envelope(
    {
      rows: selected,
      totalCount: selected.length,
      excludedCounts: { unverified: 2, preview: 0, missing: 1 },
    },
    revision,
    ["CP-2 data is incomplete."],
  );
const expired = (currentRevision: string | null = "rev-2") =>
  Response.json({ error: "snapshot_expired", currentRevision }, { status: 410 });
const fetcher = vi.fn<typeof fetch>();
const query = (index = -1) => {
  const body = fetcher.mock.calls
    .filter(([url]) => url === "/connected/coverage/query")
    .at(index)?.[1]?.body;
  if (typeof body !== "string") throw new Error("Expected a query body");
  return JSON.parse(body) as QuerySpec;
};
beforeEach(() => {
  window.history.replaceState(null, "", "/coverage");
  fetcher.mockReset();
  fetcher.mockImplementation((url) =>
    Promise.resolve(url === COVERAGE_META_ADDRESS ? envelope(meta) : result()),
  );
  vi.stubGlobal("fetch", (url: Parameters<typeof fetch>[0], init?: RequestInit) =>
    url === "/connected/watchlists" && window.location.search === "?watchlist=desk"
      ? Promise.resolve(Response.json({ watchlists: meta.watchlists }))
      : url === "/connected/screens?schema=2" ||
          url === "/connected/watchlists" ||
          url === "/auth/me"
        ? Promise.resolve(new Response(null, { status: 404 }))
        : fetcher(url, init),
  );
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/");
});
async function closeLinkedInspector() {
  const dialog = await screen.findByRole("dialog", { name: "Issuer inspector" });
  fireEvent.click(within(dialog).getByRole("button", { name: "Close" }));
}
async function choose(label: RegExp, option: string) {
  fireEvent.click(screen.getByRole("button", { name: label }));
  fireEvent.click(await screen.findByRole("option", { name: option }));
  await screen.findByRole("rowheader", { name: new RegExp(`^${issuer}`) });
}
it.each([
  ["lens=screener", "Credit score"],
  ["pack=credit_scorecard", "Valuation score"],
  ["metric=cp1.ratio.fcf_conversion", "FCF conversion"],
])("opens the Screener for a palette link with %s", async (target, column) => {
  window.history.replaceState(null, "", `/coverage?${target}`);
  render(<Coverage />);
  const screener = await screen.findByRole("region", { name: "Screener workspace" });
  expect(within(screener).getByRole("columnheader", { name: column })).toBeVisible();
  expect(fetcher.mock.calls.map(([address]) => address)).toEqual([
    COVERAGE_META_ADDRESS,
    "/connected/coverage/query",
  ]);
});
it("opens an authorized palette watchlist in Monitor", async () => {
  window.history.replaceState(null, "", "/coverage?watchlist=desk");
  render(<Coverage />);
  await screen.findByRole("rowheader", { name: new RegExp(`^${issuer}`) });
  expect(query().scope).toEqual({ kind: "watchlist", watchlistId: "desk" });
});
it("takes the preloaded metadata, highlights the linked issuer and draws reader-facing figures", async () => {
  window.history.replaceState(null, "", "/coverage?issuer=%20a%2Fb%20");
  askAhead(COVERAGE_META_ADDRESS);
  const { container } = render(<Coverage />);
  await closeLinkedInspector();
  const row = await screen.findByRole("row", issuerRow);
  expect(within(row).getByText("3.25x")).toBeVisible();
  expect(within(row).queryByText(/computed/i)).toBeNull();
  expect(row).toHaveAttribute("aria-current", "true");
  expect(screen.getByText("1 issuer in scope")).toBeVisible();
  expect(screen.getByText(/2 unverified.*1 missing/)).toBeVisible();
  expect(screen.getByText("RV book loaded")).toBeVisible();
  expect(screen.getByText("Fundamental credit data is incomplete.")).toBeVisible();
  expect(container.textContent).not.toMatch(/\bCP-2\b|rev-1/);
  expect(fetcher.mock.calls[0]).toEqual([COVERAGE_META_ADDRESS, { cache: "no-store" }]);
  const request = fetcher.mock.calls[1]?.[1];
  expect(request).toMatchObject({ method: "POST", cache: "no-store" });
  expect(new Headers(request?.headers).get("Content-Type")).toBe("application/json");
  expect(query().filter).toEqual({ op: "eq", field: "issuer.key", value: "a/b" });
  fireEvent.click(screen.getByRole("button", { name: "Remove filter Linked issuer" }));
  expect(await screen.findByRole("row", issuerRow)).not.toHaveAttribute("aria-current");
  expect(query().filter).toBeNull();
});
it("applies scope, reference and period independently and clears all selections", async () => {
  window.history.replaceState(null, "", "/coverage?issuer=a%2Fb");
  render(<Coverage />);
  await closeLinkedInspector();
  await screen.findByRole("rowheader", { name: new RegExp(`^${issuer}`) });
  await choose(/Scope\*?$/, "Sector · Industrials");
  fireEvent.click(screen.getByRole("button", { name: /Recommendation reference\*?$/ }));
  expect((await screen.findAllByRole("option")).map((option) => option.textContent)).toEqual([
    "None",
    "Standing · CLO",
  ]);
  fireEvent.click(screen.getByRole("option", { name: "Standing · CLO" }));
  await choose(/Period\*?$/, "9M Q3-24");
  await choose(/Period\*?$/, "FY24");
  expect(within(screen.getByRole("row", issuerRow)).getAllByText("–")).toHaveLength(7);
  expect(query()).toMatchObject({
    scope: { kind: "sector", values: ["Industrials"] },
    recommendationReference: { kind: "standing", key: "clo" },
    periodKey: "FY:2024-Q4",
  });
  expect(screen.getAllByRole("button", { name: /^Remove filter/ })).toHaveLength(4);
  fireEvent.click(screen.getByRole("button", { name: "Clear all" }));
  await screen.findByRole("rowheader", { name: new RegExp(`^${issuer}`) });
  expect(query()).toMatchObject({
    scope: { kind: "all" },
    recommendationReference: { kind: "none" },
    periodKey: null,
    filter: null,
  });
  expect(screen.queryByRole("group", { name: "Active filters" })).not.toBeInTheDocument();
});

it.each(["scope", "reference"] as const)(
  "removes only the %s selector for overlapping CLO chips",
  async (remove) => {
    fetcher.mockResolvedValueOnce(
      envelope({
        ...meta,
        portfolios: [{ key: "clo", label: "CLO", portfolioScope: "standing" }],
        periods: [...meta.periods, "LTM:2024-Q3"],
      }),
    );
    render(<Coverage />);
    await screen.findByRole("table", { name: "Monitor Summary Table" });
    await choose(/Scope\*?$/, "Standing · CLO");
    await choose(/Recommendation reference\*?$/, "Standing · CLO");
    const group = within(screen.getByRole("group", { name: "Active filters" }));
    const scope = group.getByRole("button", { name: /Remove.*scope.*CLO/i });
    const ref = group.getByRole("button", { name: /Remove.*recommendation reference.*CLO/i });
    await choose(/Period\*?$/, "LTM Q3-24");
    expect(query()).toMatchObject({
      scope: { kind: "portfolio", portfolioScope: "standing", key: "clo" },
      recommendationReference: { kind: "standing", key: "clo" },
      periodKey: "LTM:2024-Q3",
    });
    const target = remove === "scope" ? scope : ref;
    target.focus();
    fireEvent.click(target);
    await waitFor(() => {
      expect(query()).toMatchObject({
        scope:
          remove === "scope"
            ? { kind: "all" }
            : { kind: "portfolio", portfolioScope: "standing", key: "clo" },
        recommendationReference:
          remove === "reference" ? { kind: "none" } : { kind: "standing", key: "clo" },
        periodKey: "LTM:2024-Q3",
      });
    });
    // Removing the first chip focuses the surviving reference. Removing the second focuses Period.
    const next =
      remove === "scope" ? ref : group.getByRole("button", { name: /Remove.*LTM Q3-24/ });
    await waitFor(() => expect(next).toHaveFocus());
  },
);
it.each([
  ["hint", "rev-2"],
  ["metadata fallback", null],
])("refreshes an expired revision via %s once", async (_, hint) => {
  fetcher.mockResolvedValueOnce(envelope(meta)).mockResolvedValueOnce(expired(hint));
  if (!hint) fetcher.mockResolvedValueOnce(envelope(meta, "rev-2"));
  fetcher.mockResolvedValueOnce(result("rev-2"));
  render(<Coverage />);
  await screen.findByText("Coverage snapshot refreshed");
  expect(query(-2).snapshotRevision).toBe("rev-1");
  expect(query().snapshotRevision).toBe("rev-2");
  expect(fetcher.mock.calls).toHaveLength(hint ? 3 : 4);
});
it("surfaces another expiry and stops the automatic retry", async () => {
  fetcher
    .mockResolvedValueOnce(envelope(meta))
    .mockResolvedValueOnce(expired())
    .mockResolvedValueOnce(expired("rev-3"));
  render(<Coverage />);
  await screen.findByText("Coverage snapshot expired");
  expect(fetcher.mock.calls).toHaveLength(3);
});
it("offers a retry after a busy response", async () => {
  window.history.replaceState(null, "", "/coverage?issuer=%20%20");
  fetcher
    .mockResolvedValueOnce(envelope(meta))
    .mockResolvedValueOnce(
      Response.json(
        { error: "service_busy", message: "internal details" },
        { status: 503, headers: { "Retry-After": "1" } },
      ),
    );
  render(<Coverage />);
  await screen.findByText("Coverage is busy");
  expect(screen.queryByText("internal details")).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "Retry" }));
  await screen.findByRole("rowheader", { name: new RegExp(`^${issuer}`) });
  expect(query().filter).toBeNull();
  expect(fetcher.mock.calls).toHaveLength(3);
});
it.each([
  [false, false],
  [true, false],
  [false, true],
])("shows the workspace action with readOnly=%s, preview=%s", async (readOnly, preview) => {
  const report = vi.fn();
  const runStates = preview ? ["Test preview"] : [];
  fetcher
    .mockResolvedValueOnce(envelope({ ...meta, totalCount: 0, runStates }))
    .mockResolvedValueOnce(result("rev-1", []));
  render(
    <PreviewReport value={report}>
      <Coverage readOnly={readOnly} />
    </PreviewReport>,
  );
  const empty = await screen.findByRole("region", { name: "No published runs yet" });
  expect(within(empty).getByText("Coverage fills in as runs are published.")).toBeVisible();
  expect(screen.queryByRole("region", { name: "Scope summary" })).not.toBeInTheDocument();
  expect(within(empty).getByRole("link")).toHaveTextContent(
    readOnly || preview ? "Open the Library" : "Start a run",
  );
  expect(report).toHaveBeenLastCalledWith(preview);
  if (preview) {
    expect(screen.getAllByText(/retained test data/i)).toHaveLength(1);
    expect(screen.getByText(/run actions are unavailable/i)).toBeVisible();
  }
});
it("clears a scope with zero matches", async () => {
  window.history.replaceState(null, "", "/coverage?issuer=unmatched");
  fetcher.mockResolvedValueOnce(envelope(meta)).mockResolvedValueOnce(result("rev-1", []));
  render(<Coverage />);
  await closeLinkedInspector();
  const empty = await screen.findByRole("region", { name: "No issuers match current filters" });
  expect(within(empty).getByText("Change or clear the filters.")).toBeVisible();
  expect(screen.queryByRole("region", { name: "Scope summary" })).not.toBeInTheDocument();
  expect(screen.queryByRole("link", { name: "Start a run" })).not.toBeInTheDocument();
  fireEvent.click(within(empty).getByRole("button", { name: "Clear all" }));
  await screen.findByRole("rowheader", { name: new RegExp(`^${issuer}`) });
  expect(query().filter).toBeNull();
});

// Set by the live-builder integration check when replaying its actual, unmodified wire reply.
const capturedMonitor = process.env.WORKBENCH_MONITOR_REPLY;
it.runIf(Boolean(capturedMonitor))(
  "opens a service-backed Monitor trace at the rendered revision",
  async () => {
    const reply = JSON.parse(readFileSync(capturedMonitor ?? "", "utf8")) as {
      query: CoverageEnvelope<QueryPayload>;
      trace: CoverageEnvelope<TracePage>;
      traceId: string;
      sectorTrace: CoverageEnvelope<TracePage>;
      sectorTraceId: string;
    };
    fetcher.mockImplementation((address) => {
      if (typeof address !== "string") throw new Error("Expected a string address");
      if (address === COVERAGE_META_ADDRESS)
        return Promise.resolve(envelope(meta, reply.query.snapshotRevision));
      if (address === "/connected/coverage/query")
        return Promise.resolve(Response.json(reply.query));
      const url = new URL(address, "https://coverage.test");
      expect(url.searchParams.get("snapshotRevision")).toBe(reply.query.snapshotRevision);
      expect(url.searchParams.get("offset")).toBe("0");
      if (url.pathname.endsWith(reply.traceId)) return Promise.resolve(Response.json(reply.trace));
      expect(url.pathname).toBe(`/connected/coverage/trace/${reply.sectorTraceId}`);
      return Promise.resolve(Response.json(reply.sectorTrace));
    });
    render(<Coverage />);
    const scorecard = await screen.findByRole("region", { name: "Fundamental credit" });
    expect(scorecard).toHaveTextContent(/2\.33/);
    expect(scorecard).not.toHaveTextContent(/computed/i);
    fireEvent.click(within(scorecard).getByRole("button", { name: "Trace for Telecoms Scale" }));
    const drawer = within(await screen.findByRole("dialog", { name: "Trace" }));
    expect(await drawer.findByText("Exact fraction 7 / 3")).toBeVisible();
    expect(drawer.getByText("ROUND_HALF_UP to 2 decimal places")).toBeVisible();
    for (const [name, score] of [
      ["Alpha", 2],
      ["Beta", 2],
      ["Gamma", 3],
    ] as const) {
      expect(drawer.getByText(new RegExp(`${name}.*${String(score)} score`))).toBeVisible();
    }
    fireEvent.click(drawer.getByRole("button", { name: "Close" }));
    const sector = screen.getByRole("region", { name: "Sector fundamentals" });
    expect(sector).toHaveTextContent(/5\.00x/);
    expect(sector).not.toHaveTextContent(/computed/i);
    fireEvent.click(
      within(sector).getByRole("button", { name: /Trace for Telecoms Median Net Leverage/ }),
    );
    const reopened = within(await screen.findByRole("dialog", { name: "Trace" }));
    expect(await reopened.findByText(/Alpha.*FY:2025-Q4.*4\.00x/)).toBeVisible();
  },
);
const compareSpec = (init?: RequestInit) =>
  JSON.parse(typeof init?.body === "string" ? init.body : "{}") as CompareRequest;
it("refreshes tranche names before pinning and traces exact deltas", async () => {
  const tranches = ["EUR", "GBP"].map((key, i) => {
    return { key, currency: "USD", rv: { Currency: key, zSpread: 100 + i * 10 } };
  });
  const reloads: (AbortSignal | null | undefined)[] = [];
  const calls = () => fetcher.mock.calls.filter(([url]) => url === "/connected/coverage/compare");
  fetcher.mockImplementation((url, init) => {
    if (url === COVERAGE_META_ADDRESS) return Promise.resolve(envelope(meta));
    const spec = compareSpec(init);
    const old = spec.snapshotRevision === "rev-1";
    const row = { ...issuerData, tranches, name: old ? issuer : "" };
    if (url === "/connected/coverage/query") {
      const response = result(spec.snapshotRevision, [row]);
      if (old) return Promise.resolve(response);
      reloads.push(init?.signal);
      return new Promise((resolve) => setTimeout(resolve, 120, response));
    }
    if (old) return Promise.resolve(expired());
    const columns = tranches.map((r, i) => {
      const rv = spec.benchmarkId ? { ...r.rv, Currency: "EUR" } : r.rv;
      const deltas = { "rec.credit_score": "1", "rv.z_spread": "10" };
      const isBenchmark = r.key === spec.benchmarkId;
      return { ...r, rv, isBenchmark, creditScore: i + 1, deltaVsBenchmark: i ? deltas : {} };
    });
    return Promise.resolve(envelope({ columns }, "rev-2"));
  });
  const click = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
  const set = (label: string, value: string) =>
    fireEvent.change(screen.getByLabelText(label), { target: { value } });
  render(<Coverage />);
  await screen.findByRole("rowheader", { name: new RegExp(`^${issuer}`) });
  click("Charts & compare");
  fireEvent.click(screen.getByRole("tab", { name: "Side-by-Side Compare" }));
  set("Entity type", "instruments");
  for (const { key } of tranches) set("Add entity", key);
  expect(await screen.findByRole("row", { name: "Currency EUR GBP" })).toBeVisible();
  expect(calls().map(([, init]) => compareSpec(init).snapshotRevision)).toEqual(["rev-1", "rev-2"]);
  expect(reloads.map((signal) => signal?.aborted)).toEqual([false]);
  fireEvent.click(screen.getByLabelText("Benchmark Unnamed issuer · Tranche 1"));
  expect(calls().at(-1)?.[1]?.body).toMatch(/"snapshotRevision":"rev-2".*"benchmarkId":"EUR"/);
  const traces = { "Credit score": "2 − 1 = 1", "Z-Spread": "110 bps − 100 bps = 10 bps" };
  for (const [field, equation] of Object.entries(traces)) {
    const row = await screen.findByRole("row", { name: new RegExp(field) });
    fireEvent.click(within(row).getByText("Delta Trace"));
    expect(within(row).getByText(equation)).toBeVisible();
  }
});
