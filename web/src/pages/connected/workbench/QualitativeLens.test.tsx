import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CoverageWorkbench } from "./CoverageWorkbench";
import { QualitativeLens } from "./QualitativeLens";
import { matchSpans } from "./qualitativeModel";
import { COVERAGE_META_ADDRESS } from "./workbenchApi";
import type { QueryPayload } from "./workbenchTypes";

const empty: never[] = [];
const tax = { l1: empty, l2: empty, deskGroup: empty };
const meta = {
  totalCount: 2,
  rvLoaded: true,
  taxonomy: tax,
  runSectors: empty,
  runStates: empty,
  portfolios: empty,
  watchlists: empty,
  periods: empty,
  recReferences: empty,
};
const cp10 = {
  key: "cp10",
  name: "CP-10 Holdings",
  runAsOf: "2025-03-31",
  runSector: "Industrials",
  runState: "Delivered",
  postureStatus: "Modest Sizing",
  clearanceStatus: "Restricted",
  traceId: "trace-cp10",
  qualitativeText: "CP-1 cash supports literal (test)+[a-z]*$ coverage.\nCP-4 buffer holds.",
  runChanges: { bottomLine: "CP-8 notes stable margin." },
  ratings: [{ agency: "S&P", symbol: "B+", date: "2025-02-14", watch: "*-" }],
  covenants: { tests: [{ name: "Net leverage", test_date: "2025-03-15", waiver_status: "Ok" }] },
  events: [
    { "Event date": "2025-06-30", Event: "Refinancing", Status: "Scheduled" },
    { "Event date": "Not supplied", Event: "Undated", Status: "Scheduled" },
  ],
  withheldEventCount: 1,
  excludedSourceBearingCount: 2,
};
const beta = { key: "beta", name: "Beta Ltd", runAsOf: "2025-01-15", qualitativeText: "Ok." };
const stories = {
  cp10: {
    name: "CP-10 Holdings",
    count7d: 1,
    stories: [{ id: 1, headline: "CP-2 watch", date: "2025-04-01" }],
  },
};
const traceDoc = {
  traceId: "trace-cp10",
  formula: "Published handoffs",
  totalOperands: 0,
  offset: 0,
  limit: 50,
  operands: empty,
};
const qDoc = {
  rows: [cp10, beta],
  totalCount: 2,
  excludedCounts: { unverified: 1, preview: 0, missing: 1 },
  signalState: "ok",
  signalStories: stories,
};
const reply = (d: unknown) =>
  Promise.resolve(
    Response.json({ schemaVersion: 2, snapshotRevision: "rev-1", warnings: empty, data: d }),
  );
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

async function openQual() {
  vi.stubGlobal("fetch", (input: Parameters<typeof fetch>[0]) => {
    const u =
      typeof input === "string" ? input : input instanceof Request ? input.url : String(input);
    const body =
      u === COVERAGE_META_ADDRESS
        ? meta
        : u.includes("/issuer/")
          ? cp10
          : u.includes("/trace/")
            ? traceDoc
            : qDoc;
    return reply(body);
  });
  const { container } = render(<CoverageWorkbench />);
  const nav = await screen.findByRole("navigation", { name: "Coverage lenses" });
  fireEvent.click(within(nav).getByRole("button", { name: "Qualitative" }));
  await screen.findByRole("region", { name: "Structured research grid" });
  return container;
}

it("scrubs CP-* methodology labels while keeping CP-10 and zero AI chrome", async () => {
  const container = await openQual();
  const grid = screen.getByRole("region", { name: "Structured research grid" });
  for (const s of [
    "CP-10 Holdings",
    "Financial foundation cash",
    "Legal & covenants buffer",
    "Changes since the last run",
  ])
    expect(within(grid).getByText(new RegExp(s))).toBeVisible();
  expect(container.textContent).not.toMatch(/\bCP-[0-8][A-Z]?\b/);
  const chrome = screen
    .queryAllByRole("button", { name: /ai|ask/i })
    .filter((b) => !(b.getAttribute("aria-label") ?? "").startsWith("Open details for"));
  expect(chrome).toHaveLength(0);
  expect(container.querySelectorAll("button[disabled]")).toHaveLength(0);
});

it("filters literally with maxLength=200, highlights <mark>, and handles regex metacharacters", async () => {
  await openQual();
  const input = screen.getByLabelText("Search passages");
  expect(input).toHaveAttribute("maxLength", "200");
  fireEvent.change(input, { target: { value: "(test)+[a-z]*$" } });
  const grid = screen.getByRole("region", { name: "Structured research grid" });
  expect(within(grid).getByText("1 of 2 issuers · 1 literal match")).toBeVisible();
  expect(within(grid).queryByText("Beta Ltd")).toBeNull();
  expect(grid.querySelector("mark")).toHaveTextContent("(test)+[a-z]*$");
  fireEvent.click(within(grid).getByRole("button", { name: "Clear search" }));
  expect(within(grid).getByText("2 issuers · 4 passages")).toBeVisible();
});

it("renders chronological timeline and explicit issue 368 withheld disclosures", async () => {
  await openQual();
  const tl = screen.getByRole("region", { name: "Catalyst and decision timeline" });
  const alert = within(tl).getByRole("alert");
  for (const m of [
    "1 unverified, 0 preview, 1 missing",
    "2 withheld, excluded",
    "2 source-bearing",
    "CP-10 Holdings (Restricted)",
  ])
    expect(alert).toHaveTextContent(m);
  expect(Array.from(tl.querySelectorAll("time"), (t) => t.textContent).join(",")).toBe(
    "2025-01-15,2025-02-14,2025-03-15,2025-03-31,2025-04-01,2025-06-30",
  );
  expect(tl.querySelector('time[datetime="2025-06-30"]')).not.toBeNull();
  expect(within(tl).queryByText(/Undated/)).toBeNull();
});

it("opens WorkbenchTraceDrawer from Trace button and IssuerInspector from issuer name", async () => {
  await openQual();
  fireEvent.click(screen.getByRole("button", { name: "Trace CP-10 Holdings" }));
  const trace = await screen.findByRole("dialog", { name: "Trace" });
  expect(await within(trace).findByText("Published handoffs")).toBeVisible();
  fireEvent.click(within(trace).getByRole("button", { name: "Close" }));
  const grid = screen.getByRole("region", { name: "Structured research grid" });
  fireEvent.click(within(grid).getByRole("button", { name: "Open details for CP-10 Holdings" }));
  const dlg = await screen.findByRole("dialog", { name: "Issuer inspector" });
  expect(await within(dlg).findByRole("heading", { name: "CP-10 Holdings" })).toBeVisible();
});

function renderLens(rows: QueryPayload["rows"], unverified = 0) {
  const data: QueryPayload = {
    portfolioSummary: null,
    signalState: "ok",
    totalCount: rows.length,
    excludedCounts: { unverified, preview: 0, missing: 0 },
    cohortStats: null,
    cohortTraceId: null,
    cohortQualifyingCount: 0,
    cohortExcluded: empty,
    rows,
  };
  render(<QualitativeLens data={data} showRec={false} onIssuer={vi.fn()} onTrace={vi.fn()} />);
}

it("folds Unicode case accurately and guards empty terms in matchSpans and search", () => {
  expect(matchSpans("İSTANBUL liquidity", ["liquidity"])).toEqual([[9, 18]]);
  expect(matchSpans("İA", ["İ"])).toEqual([[0, 1]]);
  expect(matchSpans("Groß", ["gross"])).toEqual([[0, 4]]);
  expect(matchSpans("abc", [""])).toEqual([]);
  renderLens([
    { key: "tr", name: "Tr Corp", qualitativeText: "İSTANBUL liquidity\nİA" },
    { key: "de", name: "De Corp", qualitativeText: "Groß margin" },
  ]);
  const input = screen.getByLabelText("Search passages");
  const grid = screen.getByRole("region", { name: "Structured research grid" });
  for (const [q, expected] of [
    ["liquidity", /^liquidity$/],
    ["İ", /^İ$/],
    ["gross", /^Groß$/],
  ] as const) {
    fireEvent.change(input, { target: { value: q } });
    expect(grid.querySelector("mark")).toHaveTextContent(expected);
  }
});

it("handles unverified badges, issue 368 combined reasons, nullish event cells, and deduplicated withheld counts", () => {
  renderLens(
    [
      {
        key: "eta",
        name: "Eta",
        runState: "Unverified",
        clearanceStatus: "Cleared",
        runAsOf: "2025-05-01",
        events: [
          { "Event date": "2025-06-30", Event: "Refinancing", Status: null },
          { "Event date": "2025-07-15", Event: "Secret swap", Status: "Withheld" },
        ],
        withheldEventCount: 1,
      },
      {
        key: "zeta",
        name: "Zeta",
        runState: "Unverified",
        clearanceStatus: "Restricted",
        runAsOf: "2025-05-02",
      },
    ],
    2,
  );
  const grid = screen.getByRole("region", { name: "Structured research grid" });
  expect(within(grid).getAllByText("Unverified")).toHaveLength(2);
  const tl = screen.getByRole("region", { name: "Catalyst and decision timeline" });
  const alert = within(tl).getByRole("alert");
  for (const s of ["Eta (Unverified)", "Zeta (Unverified · Restricted)", "1 withheld, excluded"])
    expect(alert).toHaveTextContent(s);
  expect(alert).not.toHaveTextContent("Eta (Cleared)");
  expect(within(tl).getByText("Refinancing")).toBeVisible();
  expect(within(tl).queryByText(/Secret swap/)).toBeNull();
});

it("keeps live events with mid-sentence 'excluded' on the timeline", () => {
  renderLens([
    {
      key: "x",
      name: "X Corp",
      runAsOf: "2026-12-01",
      withheldEventCount: 0,
      events: [
        {
          Event: "Restricted subsidiaries excluded from guarantor group",
          Status: "Complete",
          Published: "2026-12-01",
        },
      ],
    },
  ]);
  const tl = screen.getByRole("region", { name: "Catalyst and decision timeline" });
  expect(
    within(tl).getByText("Restricted subsidiaries excluded from guarantor group · Complete"),
  ).toBeVisible();
  expect(within(tl).queryByRole("alert")).toBeNull();
});

it("caps unsearched passages at 5 with accessible toggle, strips **bold**, and avoids wrap-anywhere on issuer header", () => {
  const passages = [
    "**We view Allison Transmission** as cash-generative.",
    "Passage two with **strong** margins.",
    "Passage three liquidity.",
    "Passage four leverage.",
    "Passage five maturity.",
    "Passage six hidden initially.",
    "Passage seven also hidden with targetkeyword.",
  ];
  renderLens([
    {
      key: "alsn",
      name: "Allison Transmission Holdings, Inc.",
      runAsOf: "2026-09-30",
      qualitativeText: passages.join("\n"),
    },
  ]);
  const grid = screen.getByRole("region", { name: "Structured research grid" });
  expect(within(grid).getByText("1 issuer · 7 passages")).toBeVisible();
  const issuerTh = within(grid).getByText("Allison Transmission Holdings, Inc.").closest("th");
  expect(issuerTh).not.toBeNull();
  expect(issuerTh).toHaveClass("break-words", "min-w-36");
  expect(issuerTh).not.toHaveClass("wrap-anywhere");
  expect(grid.textContent).not.toContain("**");
  expect(within(grid).getByText("We view Allison Transmission as cash-generative.")).toBeVisible();
  expect(within(grid).getByText("Passage five maturity.")).toBeVisible();
  expect(within(grid).queryByText("Passage six hidden initially.")).toBeNull();
  expect(within(grid).queryByText("Passage seven also hidden with targetkeyword.")).toBeNull();

  const toggle = within(grid).getByRole("button", { name: "Show all 7 passages" });
  expect(toggle).toHaveAttribute("aria-expanded", "false");
  fireEvent.click(toggle);
  expect(within(grid).getByText("Passage six hidden initially.")).toBeVisible();
  expect(within(grid).getByText("Passage seven also hidden with targetkeyword.")).toBeVisible();
  const collapse = within(grid).getByRole("button", { name: "Show fewer passages" });
  expect(collapse).toHaveAttribute("aria-expanded", "true");
  fireEvent.click(collapse);
  expect(within(grid).queryByText("Passage six hidden initially.")).toBeNull();

  fireEvent.change(screen.getByLabelText("Search passages"), {
    target: { value: "targetkeyword" },
  });
  expect(
    within(grid).getByText(
      (_, el) =>
        el?.tagName === "P" && el.textContent === "Passage seven also hidden with targetkeyword.",
    ),
  ).toBeVisible();
  expect(grid.querySelector("mark")).toHaveTextContent("targetkeyword");
});

it("strips inline markdown in search haystack so terms spanning bold boundaries match", () => {
  renderLens([
    {
      key: "alsn",
      name: "ALSN",
      runAsOf: "2026-09-30",
      qualitativeText: "**We view** **Alli**son as cash-generative.",
    },
  ]);
  const grid = screen.getByRole("region", { name: "Structured research grid" });
  const input = screen.getByLabelText("Search passages");
  fireEvent.change(input, { target: { value: "view Allison" } });
  expect(within(grid).getByText("1 of 1 issuers · 2 literal matches")).toBeVisible();
  expect(Array.from(grid.querySelectorAll("mark"), (m) => m.textContent)).toEqual([
    "view",
    "Allison",
  ]);
});

it("uses h2 section headings (no h1->h3 skip) and paginates issuers and timeline milestones with page-1 reset on filter change", () => {
  const rows = Array.from({ length: 12 }, (_, idx) => ({
    key: `iss-${String(idx + 1).padStart(2, "0")}`,
    name: `Issuer ${String(idx + 1).padStart(2, "0")}`,
    runAsOf: `2026-01-${String((idx % 20) + 1).padStart(2, "0")}`,
    qualitativeText:
      idx === 11 ? "Specialtarget passage for twelve." : `Routine note ${String(idx + 1)}.`,
    events: [
      {
        "Event date": `2026-02-${String(idx + 1).padStart(2, "0")}`,
        Event: `Catalyst A${String(idx + 1)}`,
        Status: "Scheduled",
      },
      {
        "Event date": `2026-03-${String(idx + 1).padStart(2, "0")}`,
        Event: `Catalyst B${String(idx + 1)}`,
        Status: "Scheduled",
      },
    ],
  }));
  renderLens(rows);
  const grid = screen.getByRole("region", { name: "Structured research grid" });
  const tl = screen.getByRole("region", { name: "Catalyst and decision timeline" });
  expect(
    within(grid).getByRole("heading", { level: 2, name: "Structured research grid" }),
  ).toBeVisible();
  expect(
    within(tl).getByRole("heading", { level: 2, name: "Catalyst & decision timeline" }),
  ).toBeVisible();

  // Grid paginates 10 issuers per page with crisp accessible Previous / Next controls.
  const gridNav = within(grid).getByRole("navigation", {
    name: "Structured research grid pagination",
  });
  expect(within(gridNav).getByText("Page 1 of 2 · 1–10 of 12")).toBeVisible();
  const gridPrev = within(gridNav).getByRole("button", { name: /Previous/i });
  const gridNext = within(gridNav).getByRole("button", { name: /Next/i });
  expect(gridPrev).toBeDisabled();
  expect(gridPrev).toHaveClass("min-h-8");
  expect(gridNext).toBeEnabled();
  expect(gridNext).toHaveClass("min-h-8");
  expect(within(grid).getByText("Issuer 01")).toBeVisible();
  expect(within(grid).queryByText("Issuer 11")).toBeNull();

  fireEvent.click(gridNext);
  expect(within(gridNav).getByText("Page 2 of 2 · 11–12 of 12")).toBeVisible();
  expect(within(grid).getByText("Issuer 11")).toBeVisible();
  expect(within(grid).getByText("Issuer 12")).toBeVisible();
  expect(within(grid).queryByText("Issuer 01")).toBeNull();
  expect(gridNext).toBeDisabled();
  expect(gridPrev).toBeEnabled();

  // Timeline paginates 20 milestones per page (12 * 3 = 36 total).
  const tlNav = within(tl).getByRole("navigation", {
    name: "Catalyst and decision timeline pagination",
  });
  expect(within(tlNav).getByText("Page 1 of 2 · 1–20 of 36")).toBeVisible();
  fireEvent.click(within(tlNav).getByRole("button", { name: /Next/i }));
  expect(within(tlNav).getByText("Page 2 of 2 · 21–36 of 36")).toBeVisible();

  // Changing the search resets both grid and timeline cleanly to page 1.
  const input = screen.getByLabelText("Search passages");
  fireEvent.change(input, { target: { value: "Specialtarget" } });
  expect(within(grid).getByText("Issuer 12")).toBeVisible();
  expect(within(grid).queryByRole("navigation", { name: /pagination/i })).toBeNull();
  fireEvent.change(input, { target: { value: "" } });
  expect(
    within(
      within(grid).getByRole("navigation", { name: "Structured research grid pagination" }),
    ).getByText("Page 1 of 2 · 1–10 of 12"),
  ).toBeVisible();
  expect(
    within(
      within(tl).getByRole("navigation", { name: "Catalyst and decision timeline pagination" }),
    ).getByText("Page 1 of 2 · 1–20 of 36"),
  ).toBeVisible();
});

describe("U14-Q01 reader-facing scope and evidence", () => {
  const literal = "(test)+[a-z]*$";
  const data: QueryPayload = {
    portfolioSummary: null,
    signalState: "ok",
    totalCount: 2,
    excludedCounts: { unverified: 1, preview: 0, missing: 1 },
    cohortStats: null,
    cohortTraceId: null,
    cohortQualifyingCount: 0,
    cohortExcluded: empty,
    signalStories: stories,
    rows: [cp10, beta],
  };
  const open = () =>
    render(<QualitativeLens data={data} showRec={false} onIssuer={vi.fn()} onTrace={vi.fn()} />);
  const dates = () =>
    Array.from(
      screen.getByRole("region", { name: "Catalyst and decision timeline" }).querySelectorAll("time"),
      (t) => t.textContent,
    );

  it("U14-Q01 drops the jargon labels for the grid, the filter and the passages column", () => {
    open();
    expect(screen.queryByRole("region", { name: "Structured research grid" })).toBeNull();
    expect(screen.queryByRole("heading", { name: "Structured research grid" })).toBeNull();
    expect(screen.queryByRole("columnheader", { name: "Authorized passages" })).toBeNull();
    expect(screen.getByLabelText("Search passages")).not.toHaveAttribute(
      "placeholder",
      expect.stringMatching(/literal filter/i),
    );
  });

  it("U14-Q01 a literal search reports 1 of 2 issuers and 1 matching passage, and the timeline says it follows matching issuers", () => {
    open();
    fireEvent.change(screen.getByLabelText("Search passages"), { target: { value: literal } });
    expect(screen.getByText(/1 of 2 issuers/)).toBeVisible();
    expect(screen.getByText(/\b1 matching passage\b/)).toBeVisible();
    expect(screen.queryByText("Beta Ltd")).toBeNull();
    expect(document.querySelector("mark")).toHaveTextContent(literal);
    const timeline = screen.getByRole("region", { name: "Catalyst and decision timeline" });
    expect(timeline).toHaveTextContent(/milestones of matching issuers/i);
    expect(dates()).toEqual(["2025-02-14", "2025-03-15", "2025-03-31", "2025-04-01", "2025-06-30"]);
    fireEvent.click(screen.getByRole("button", { name: "Clear search" }));
    expect(dates()).toEqual([
      "2025-01-15",
      "2025-02-14",
      "2025-03-15",
      "2025-03-31",
      "2025-04-01",
      "2025-06-30",
    ]);
  });
});
