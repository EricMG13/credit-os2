import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { askAhead } from "../ahead";
import { Coverage } from "../Coverage";
import { PreviewReport } from "../startAction";
import { COVERAGE_META_ADDRESS } from "./workbenchApi";
import type { QuerySpec } from "./workbenchTypes";
const meta = {
  totalCount: 8,
  rvLoaded: true,
  taxonomy: { l1: [], l2: ["Industrials"], deskGroup: [] },
  runSectors: [],
  runStates: [],
  portfolios: [],
  recReferences: [{ kind: "standing", key: "clo", label: "CLO" }],
  watchlists: [],
  periods: ["FY:2024-Q4"],
};
const rows = [{ key: "a/b", name: "Aero plc", runState: "Delivered" }];
const envelope = (data: object, snapshotRevision = "rev-1", warnings: string[] = []) =>
  Response.json({ schemaVersion: 2, snapshotRevision, generatedAt: "2024-12-31", warnings, data });
const result = (revision = "rev-1", selected = rows) =>
  envelope(
    {
      rows: selected,
      totalCount: selected.length,
      excludedCounts: { unverified: 2, preview: 0, missing: 1 },
    },
    revision,
    ["CP-1 data is incomplete."],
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
  window.history.replaceState(null, "", "/coverage?workbench=1");
  fetcher.mockReset();
  fetcher.mockImplementation((url) =>
    Promise.resolve(url === COVERAGE_META_ADDRESS ? envelope(meta) : result()),
  );
  vi.stubGlobal("fetch", fetcher);
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/");
});
async function choose(label: RegExp, option: string) {
  fireEvent.click(screen.getByRole("button", { name: label }));
  fireEvent.click(await screen.findByRole("option", { name: option }));
  await screen.findByRole("rowheader", { name: "Aero plc" });
}
it("keeps the legacy route on its existing endpoint", async () => {
  window.history.replaceState(null, "", "/coverage?issuer=a");
  fetcher.mockResolvedValue(Response.json({ issuers: [] }));
  render(<Coverage />);
  await screen.findByText("No published runs yet");
  expect(fetcher.mock.calls.map(([address]) => address)).toEqual(["/connected/coverage"]);
});
it("takes the preloaded metadata, highlights the linked issuer and draws reader-facing figures", async () => {
  window.history.replaceState(null, "", "/coverage?workbench=1&issuer=a%2Fb");
  askAhead(COVERAGE_META_ADDRESS);
  const { container } = render(<Coverage />);
  const row = await screen.findByRole("row", { name: /Aero plc/ });
  expect(row).toHaveAttribute("aria-current", "true");
  expect(within(row).getAllByText("–")).toHaveLength(2);
  expect(screen.getByText("1 issuer in scope")).toBeVisible();
  expect(screen.getByText(/2 unverified.*1 missing/)).toBeVisible();
  expect(screen.getByText("RV Book loaded")).toBeVisible();
  expect(screen.getByText("Financial foundation data is incomplete.")).toBeVisible();
  expect(container.textContent).not.toMatch(/CP-[A-Z0-9]+|rev-1/);
  expect(fetcher.mock.calls[0]).toEqual([COVERAGE_META_ADDRESS, { cache: "no-store" }]);
  const request = fetcher.mock.calls[1]?.[1];
  expect(request).toMatchObject({ method: "POST", cache: "no-store" });
  expect(new Headers(request?.headers).get("Content-Type")).toBe("application/json");
  expect(query().filter).toEqual({ op: "eq", field: "issuer.key", value: "a/b" });
});
it("applies scope, reference and period independently and clears all selections", async () => {
  window.history.replaceState(null, "", "/coverage?workbench=1&issuer=a%2Fb");
  render(<Coverage />);
  await screen.findByRole("rowheader", { name: "Aero plc" });
  await choose(/Scope\*?$/, "Sector · Industrials");
  await choose(/Recommendation reference\*?$/, "Standing · CLO");
  await choose(/Period\*?$/, "Q4 2024 · FY");
  expect(query()).toMatchObject({
    scope: { kind: "sector", values: ["Industrials"] },
    recommendationReference: { kind: "standing", key: "clo" },
    periodKey: "FY:2024-Q4",
  });
  expect(screen.getAllByRole("button", { name: /^Remove filter/ })).toHaveLength(4);
  fireEvent.click(screen.getByRole("button", { name: "Clear all" }));
  await waitFor(() => {
    expect(query()).toMatchObject({
      scope: { kind: "all" },
      recommendationReference: { kind: "none" },
      periodKey: null,
      filter: null,
    });
  });
  expect(screen.queryByRole("group", { name: "Active filters" })).not.toBeInTheDocument();
});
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
  await screen.findByRole("rowheader", { name: "Aero plc" });
  expect(fetcher.mock.calls).toHaveLength(3);
});
it.each([
  [false, false],
  [true, false],
  [false, true],
])(
  "offers the right empty-state action with readOnly=%s and preview=%s",
  async (readOnly, preview) => {
    const report = vi.fn();
    fetcher
      .mockResolvedValueOnce(envelope({ ...meta, runStates: preview ? ["Test preview"] : [] }))
      .mockResolvedValueOnce(result("rev-1", []));
    render(
      <PreviewReport value={report}>
        <Coverage readOnly={readOnly} />
      </PreviewReport>,
    );
    const empty = await screen.findByRole("region", { name: "No issuers in this scope" });
    expect(within(empty).getByRole("link")).toHaveTextContent(
      readOnly || preview ? "Open the Library" : "Start a run",
    );
    expect(report).toHaveBeenLastCalledWith(preview);
  },
);
