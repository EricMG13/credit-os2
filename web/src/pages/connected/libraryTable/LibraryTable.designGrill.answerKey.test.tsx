import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { Tooltip, TooltipTrigger } from "@/components/base/tooltip/tooltip";
import { ReportLibrary } from "../LibraryIndex";
import { NoteMark } from "./NoteMark";

const m = (value: string) => ({ value, unit: "x", period: "FY24" });
const prior = (value: string) => ({ value, period: "FY23" });
const d = (v: string, p: string, c: string) => ({ ...m(v), prior: prior(p), change: c });
const ok = { available: true, state: "available" };
const rows = [
  ["alpha", "Alpha Co", "Tech", "BB+", d("2.25", "3.00", "-0.75"), d("1.50", "2.00", "-0.50")],
  ["beta", "Beta Co", "Tech", "BB", m("2.80"), d("2.00", "1.50", "0.50"), "partial"],
  ["gamma", "Gamma Co", "Utilities", "BBB-", m("1.80"), d("-0.50", "1.00", "-1.50")],
  ["omega", "Omega Co", "Utilities", "B+", m("2.40"), { period: null, unit: null, gap: "Gap" }],
] as const;
const rBase = { title: "Full credit assessment", date: "2025-03-31", period: "FY24" };
const real = rows.map(([k, name, sector, , net]) => {
  const metrics = { leverage: m("3.50"), net_leverage: net, coverage: m("5.00") };
  return { ...rBase, id: `r-${k}`, name, issuer: name, sector, metrics };
});
const lead = { module: "CP-2", output: "CP-2.md", sha256: "a".repeat(64), line: 1, text: "Stable" };
const mkRun = ([k, , , , , lev, scope]: (typeof rows)[number]) => {
  const rec = { pathway: "credit_snapshot", folder: `r-${k}`, issuerKey: k };
  const securedLeverage = { key: "secured_leverage", ...lev };
  const extra = k === "alpha" ? { lead, assessmentScope: "standard" } : { assessmentScope: scope };
  return [k, { ...rec, ...extra, securedLeverage, publicationVerified: k !== "gamma" }] as const;
};
const rvOf = ([k, , s, r]: (typeof rows)[number]) => [k, { sectorL1: s, indexRating: r }] as const;
const REPLY = {
  catalogue: { real },
  workspace: { runs: Object.fromEntries(rows.map(mkRun)) },
  rv: { desk: "configured", issuers: Object.fromEntries(rows.map(rvOf)) },
  completeness: {
    alpha: { R: { ...ok, state: "Delivered" }, F: ok, C: ok, M: ok, S: { ...ok, count7d: 2 } },
    beta: { R: { ...ok, state: "Partial" }, F: ok, C: ok, M: ok, S: ok },
  },
  signalState: "ok",
};

beforeEach(() => {
  vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(600);
  vi.stubGlobal("fetch", () => Promise.resolve(Response.json(REPLY)));
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

const row = (p: RegExp) => within(screen.getByRole("row", { name: p }));
const colsOf = (g: HTMLElement) =>
  within(g)
    .getAllByRole("columnheader")
    .map((c) => c.textContent.trim());

describe("AK-DG14 & AK-DG15: Library Table two-view redesign", () => {
  it("AK-DG14: draws 6 metric cols, YoY note, zero trace icons, Secured lev tones", async () => {
    render(<ReportLibrary />);
    const grid = await screen.findByRole("grid", { name: "Library" });
    const metricCols = ["Issuer", "Total lev", "Secured lev", "Net lev", "Int cover", "Rating"];
    expect(colsOf(grid)).toEqual(metricCols);
    expect(screen.getByText("Metric changes are YoY")).toBeVisible();
    expect(within(grid).queryByText(/\bYoY\b/)).toBeNull();
    expect(within(grid).queryByRole("button", { name: /Show sources for/ })).toBeNull();
    const img = (p: RegExp, l: RegExp | string) => row(p).getByRole("img", { name: l });
    expect(img(/Alpha/, /Secured lev.*better$/)).toHaveAttribute("data-tone", "better");
    expect(img(/Beta/, /Secured lev.*worse$/)).toHaveAttribute("data-tone", "worse");
    const gamma = img(/Gamma/, "Secured lev change, FY23 to FY24: –1.50x YoY");
    expect(gamma).toHaveAttribute("data-tone", "none");
    expect(row(/Omega/).getByRole("button", { name: "Omega Co Secured lev: gap" })).toBeVisible();
  });

  it("AK-DG15: Status & schedule, omits Delivered, sector bars, Coverage & portals", async () => {
    render(<ReportLibrary />);
    const grid = await screen.findByRole("grid", { name: "Library" });
    expect(screen.queryByRole("button", { name: /Scroll columns/ })).toBeNull();
    const sw = screen.getByRole("group", { name: "Library table view" });
    fireEvent.click(within(sw).getByRole("button", { name: "Status & schedule" }));
    expect(colsOf(grid)).toEqual(["Issuer", "Latest run", "Completeness", "Rating", "Next event"]);
    expect(screen.queryByText("Metric changes are YoY")).toBeNull();
    expect(screen.getByRole("group", { name: "Stage badge legend" })).toBeVisible();
    expect(row(/Alpha/).queryByText(/^(Delivered|Partial|Unverified)$/)).toBeNull();
    expect(row(/Beta/).getByText("Partial")).toBeVisible();
    expect(row(/Gamma/).getByText("Unverified")).toBeVisible();
    const grp = document.querySelector<HTMLElement>('[data-full-row="group"]');
    expect(grp?.closest("tr")).toHaveClass("bg-surface-subtle");
    expect(grp?.querySelector("button")).toHaveClass("sticky", "left-0");
    fireEvent.click(screen.getByRole("button", { name: "Show runs of Alpha Co" }));
    const cov = screen.getByRole("link", { name: "View in Coverage" });
    expect(cov).toHaveAttribute("href", "/coverage?issuer=alpha");
    cleanup();
    render(
      <div data-testid="clip" style={{ overflow: "hidden" }}>
        <NoteMark label="Note" text="Line" state="note" />
        <Tooltip title="Hint" isOpen>
          <TooltipTrigger>H</TooltipTrigger>
        </Tooltip>
      </div>,
    );
    const clip = screen.getByTestId("clip");
    expect(clip.contains(screen.getByRole("tooltip"))).toBe(false);
    expect(screen.getByRole("tooltip").firstElementChild).toHaveClass("shadow-2");
    fireEvent.click(screen.getByRole("button", { name: "Note" }));
    expect(clip.contains(screen.getByRole("dialog", { name: "Note" }))).toBe(false);
    expect(screen.getByRole("dialog", { name: "Note" })).toHaveClass("shadow-2");
  });
});
