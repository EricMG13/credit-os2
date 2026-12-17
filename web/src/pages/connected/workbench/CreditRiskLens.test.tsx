import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { CoverageWorkbench } from "./CoverageWorkbench";
import { CreditRiskLens } from "./CreditRiskLens";
import type { QueryRow } from "./workbenchTypes";

type S = string;
const z: never[] = [];
const [SSTL, SUN] = ["Senior secured term loan", "Senior unsecured notes"];
const ks = "runSectors,runStates,portfolios,watchlists,periods,recReferences".split(",");
const [E, emp] = [{ l1: z, l2: z, deskGroup: z }, Object.fromEntries(ks.map((k) => [k, z]))];
const meta = { totalCount: 3, rvLoaded: true, taxonomy: E, ...emp };
const bar = (p: S, a: S | null, u: S, g?: S) => ({ period: p, amount: a, unit: u, gap_reason: g });
const cls = (c: S, p: S | null, f = false) => ({ class_name: c, recovery_pct: p, is_fulcrum: f });
type C = ReturnType<typeof cls> & { gap_reason?: S };
const sc = (s: S, f: S, cs: C[]) => ({ scenario: s, fulcrum_class: f, classes: cs });
const S02 = { base_scenario: "s00", downside_scenario: "s02" };
const db = (m: S, b: S, d: S | null) => ({ ...S02, metric: m, base_value: b, downside_value: d });
const C0 = { test_direction: "max" as const, threshold: "5.0", current: "4.2" };
const C1 = { ...C0, waiver_status: "None", applies: true, bullet_eligible: true };
const cov = (n: S, u: S, h: S, x = {}) => ({ ...C1, name: n, unit: u, headroom: h, ...x });
const M0 = { coverage_24m_ratio: null, coverage_24m_status: "withheld" };
type B = ReturnType<typeof bar>;
const mat = (b: B[], l: S, u: S) => ({
  ...M0,
  stacked_by_seniority: false,
  annual_bars: b,
  total_liquidity: l,
  liquidity_unit: u,
});
const U1 = { metric: "m", period_label: "FY24", cohort_key: null, note: null, gap_reason: null };
const tc = { ...U1, value: "5.25", unit: "x", origin: "computed" as const };
const n0 = { key: "north", name: "Northbridge Group", runState: "Delivered" as const };
const north: QueryRow = {
  ...n0,
  traceId: "issuer-north",
  cp1: { ratio: { total_debt_to_ebitda: tc }, ratios: {} },
  maturities: mat(
    [
      bar("FY2027", null, "US$m", "CP-1 schedule ends"),
      bar("FY2026", "500", "US$m"),
      bar("FY2026", "200", "EURm"),
      bar("FY2028", "100", "USD"),
    ],
    "675",
    "€m",
  ),
  covenants: {
    tests: [
      cov("Net leverage", "x", "0.8", { financial_marker: "4.50" }),
      cov("Gross leverage", "x", "-0.5", { bullet_eligible: false, gap_reason: "Step-down due" }),
      cov("Equity cure", "pp", "-5.0", { test_direction: "min" }),
      cov("CapEx", "Not supplied", "20", { applies: false, gap_reason: "does not apply" }),
    ],
  },
  recovery: {
    scenarios: {
      Base: sc("Base", SUN, [
        cls(SSTL, "100.00"),
        cls(SUN, "37.50", true),
        { ...cls("HoldCo PIK", null), gap_reason: "Claim not stated" },
      ]),
      Downside: sc("Downside", SSTL, [cls(SSTL, "75.00", true), cls(SUN, "0.00")]),
    },
  },
};
const rows: QueryRow[] = [
  north,
  {
    key: "beta",
    name: "Beta Corp",
    runState: "Delivered",
    maturities: {
      ...mat(
        [bar("FY2026", "300", "US$m"), bar("FY2026", null, "US$m", "Part missing")],
        "100",
        "US$m",
      ),
      stacked_by_seniority: true,
      coverage_24m_status: "No maturities due within 24M",
    },
  },
  {
    key: "unv",
    name: "Unverified Co",
    runState: "Unverified",
    downside: { dumbbells: [db("Net leverage (x)", "3.0", "4.5")] },
  },
];
const hasAll = (r: HTMLElement, s: S) => {
  for (const t of s.split("|")) expect(within(r).getAllByText(t)[0]).toBeVisible();
};
const reg = (name: S) => screen.getByRole("region", { name });
const btn = (root: HTMLElement, name: S | RegExp) => within(root).getByRole("button", { name });
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
const MAT_ALL =
  "USD millions · Unstacked annual bars|EUR millions · Unstacked annual bars|$800m|Partial · 1 missing|€200m|100 USD|€675m|24M liquidity withheld";

it("U14-R01 reports empty eligibility once without listing missing Risk inputs", () => {
  const excluded = [
    { ...north, runState: "Test preview" },
    ...rows.filter((row) => row.runState === "Unverified"),
  ];
  render(
    <CreditRiskLens snapshotRevision="rev" onIssuer={vi.fn()} onTrace={vi.fn()} rows={excluded} />,
  );

  const workspace = reg("Credit risk workspace");
  const risk = within(workspace);
  expect(risk.getByText(/\b(?:no eligible issuers|no issuers are eligible)\b/iu)).toBeVisible();
  expect(workspace).not.toHaveTextContent(/\b0\s*(?:of|\/)\s*0\b/u);
  expect(risk.queryByRole("button", { name: /what.s missing/iu })).toBeNull();
  expect(workspace).not.toHaveTextContent(
    /(?:maturity & liquidity|covenants & headroom|downside stress|recovery by scenario) not supplied/iu,
  );
  expect(workspace).not.toHaveTextContent(/Northbridge Group|Unverified Co/u);
});

it("renders X-axis maturities, partial badges, covenants, G-5 suppression, and recovery", async () => {
  const q = { rows, totalCount: 3, excludedCounts: { unverified: 1, preview: 0, missing: 0 } };
  const ok = (data: unknown) =>
    Response.json({ schemaVersion: 2, snapshotRevision: "rev", warnings: z, data });
  vi.stubGlobal("fetch", (u: S) =>
    Promise.resolve(ok(u.endsWith("/meta") ? meta : u.includes("/issuer/") ? north : q)),
  );
  const { container } = render(<CoverageWorkbench />);
  fireEvent.click(await screen.findByRole("button", { name: "Credit risk" }));
  const matCard = await screen.findByRole("region", { name: "Maturity & liquidity wall" });
  const chart = within(matCard).getByRole("region", { name: "Maturity wall chart" });
  expect([chart.className.includes("min-w-0"), chart.tabIndex]).toEqual([true, 0]);
  const li = chart.querySelectorAll("li");
  expect(`${li[0]?.textContent ?? ""}${li[1]?.textContent ?? ""}`).toMatch(/FY2026.*FY2027/);
  hasAll(matCard, MAT_ALL);
  expect(within(matCard).queryByText("computed")).toBeNull();
  expect(within(matCard).getByText(/Financial foundation schedule ends/)).toBeVisible();
  expect(within(matCard).queryByText("100 USD millions")).toBeNull();
  const covCard = reg("Covenants & headroom");
  hasAll(covCard, "not the tested ratio|0.80×|(0.50×)|(5.0pp)|5.25x|Step-down due");
  expect(within(covCard).queryByText("20 Not supplied")).toBeNull();
  expect(screen.queryByRole("region", { name: "Base → Downside" })).toBeNull();
  expect(screen.getByText("Downside stress not supplied (0 of 2 issuers)")).toBeVisible();
  const rec = reg("Recovery by scenario");
  hasAll(rec, `Fulcrum: ${SUN}|100.0%|37.5%|Claim not stated`);
  expect(within(rec).getByText(/Fulcrum: Senior u/)).toHaveClass("bg-utility-yellow-50");
  fireEvent.click(btn(rec, "Downside"));
  hasAll(rec, `Fulcrum: ${SSTL}|75.0%|0.0%`);
  fireEvent.click(btn(rec, "Severe"));
  expect(within(rec).getByText("Not supplied for Severe")).toBeVisible();
  fireEvent.click(btn(rec, "Expand Recovery by scenario"));
  expect(within(rec).getByRole("table", { name: "Recovery scenario breakdown" })).toBeVisible();
  expect(container.textContent).not.toMatch(/\bCP-\d+[A-Z]?\b/);
  fireEvent.click(btn(matCard, "Open details for Northbridge Group"));
  expect(await screen.findByRole("dialog", { name: "Issuer inspector" })).toBeVisible();
});

it("renders Base → Downside dumbbells, null domain math, chart negatives, Trace, and Expand/Esc", () => {
  const onTrace = vi.fn();
  const S0 = { ebitda_decline: "", interest_increase: "" };
  const [B0, ST0] = [
    { ...S0, scenario_id: "s00", name: "Base" },
    { ...S0, scenario_id: "s02", name: "Stress" },
  ];
  const dsRows: QueryRow[] = [
    {
      ...n0,
      traceId: "issuer-north",
      recovery: {
        scenarios: {
          base: { scenario: "Base", classes: [{ class_name: "1L", recovery_pct: 100 }] },
        },
      },
      downside: {
        scenarios: [B0, ST0],
        dumbbells: [
          { ...db("Net leverage (×)", "3.10", null), gap_reason: "Downside withheld" },
          db("FCF ($m)", "12", "-5"),
        ],
      },
    },
    {
      key: "peer",
      name: "Peer Co",
      runState: "Delivered",
      downside: { dumbbells: [db("Net leverage (×)", "4.10", "5.10")] },
    },
  ];
  render(
    <CreditRiskLens snapshotRevision="rev" onIssuer={vi.fn()} onTrace={onTrace} rows={dsRows} />,
  );
  const card = reg("Base → Downside");
  hasAll(card, "Base → Stress|3.10x → –|Downside withheld");
  expect(card.querySelector("ul .border-chart-2")).toHaveStyle({ left: "0%" });
  fireEvent.click(btn(card, "Expand Base → Downside"));
  expect(btn(card, "Collapse Base → Downside")).toBeVisible();
  fireEvent.keyDown(document, { key: "Escape" });
  expect(btn(card, "Expand Base → Downside")).toBeVisible();
  fireEvent.click(btn(card, "FCF ($m)"));
  expect(within(card).getByText("$12m → –$5m")).toBeVisible();
  fireEvent.click(btn(card, "Trace Northbridge Group"));
  expect(onTrace).toHaveBeenCalledWith("issuer-north", "rev", expect.any(Element));
});

it("U14-R03 identifies the single Downside metric before opening its breakdown", () => {
  const onTrace = vi.fn();
  const peer = {
    key: "peer",
    name: "Peer Co",
    runState: "Delivered",
    traceId: "issuer-peer",
    downside: {
      scenarios: [
        { scenario_id: "s00", name: "Base", ebitda_decline: "", interest_increase: "" },
        { scenario_id: "s02", name: "Stress", ebitda_decline: "", interest_increase: "" },
      ],
      dumbbells: [db("Net leverage (×)", "4.10", "5.10")],
    },
  };
  render(
    <CreditRiskLens snapshotRevision="rev" onIssuer={vi.fn()} onTrace={onTrace} rows={[peer]} />,
  );

  const card = screen.getByRole("region", { name: /Base → Downside/u });
  const scenario = within(card);
  const breakdown = { name: "Downside scenario breakdown" };
  expect(scenario.queryByRole("table", breakdown)).toBeNull();
  expect(scenario.queryByRole("group", { name: "Downside metric" })).toBeNull();
  expect(scenario.getByText(/\bNet leverage\b/iu)).toBeVisible();
  hasAll(card, "Peer Co|Base → Stress|4.10x → 5.10x");

  const trace = btn(card, "Trace Peer Co");
  fireEvent.click(trace);
  expect(onTrace).toHaveBeenCalledExactlyOnceWith("issuer-peer", "rev", trace);

  const expand = /^Expand Base → Downside/u;
  fireEvent.click(btn(card, expand));
  const table = within(scenario.getByRole("table", breakdown));
  for (const name of ["Net leverage (×)", "Base → Stress", "4.10x", "5.10x"]) {
    expect(table.getByRole("cell", { name })).toBeVisible();
  }
  fireEvent.keyDown(document, { key: "Escape" });
  expect(scenario.queryByRole("table", breakdown)).toBeNull();
  expect(btn(card, expand)).toHaveFocus();
});

it("formats raw covenant gap_reason snake_case tokens into human-readable prose inside a compact popover while binding stated numeric headroom", () => {
  const gapRows: QueryRow[] = [
    {
      key: "alsn",
      name: "Allison Transmission",
      runState: "Delivered",
      covenants: {
        tests: [
          cov("First-lien net leverage", "x", "4.66", {
            bullet_eligible: false,
            applies: null,
            test_date: null,
            waiver_status: null,
            gap_reason: "test_date; waiver_status; applies",
          }),
          cov("Total leverage", "x", "+2.60x", {
            bullet_eligible: false,
            applies: undefined,
            gap_reason: "test_date",
          }),
          cov("Interest cushion", "", "47.3%", {
            bullet_eligible: true,
            applies: true,
          }),
          cov("Breached leverage", "x", "(0.50x)", {
            bullet_eligible: true,
            applies: true,
          }),
          cov("Malformed ratio", "x", "20 trailing", {
            bullet_eligible: false,
            applies: true,
          }),
        ],
      },
    },
  ];
  render(
    <CreditRiskLens snapshotRevision="rev" onIssuer={vi.fn()} onTrace={vi.fn()} rows={gapRows} />,
  );
  const covCard = reg("Covenants & headroom");
  expect(
    within(covCard).getByRole("heading", { level: 2, name: "Covenants & headroom" }),
  ).toBeVisible();
  expect(within(covCard).getByText("4.66×")).toBeVisible();
  expect(within(covCard).getByText("+2.60×")).toBeVisible();
  expect(within(covCard).getByText("47.3%")).toBeVisible();
  expect(within(covCard).getByText("(0.50×)")).toBeVisible();
  expect(within(covCard).queryByText("20 trailing")).toBeNull();
  expect(covCard.textContent).not.toMatch(/test_date|waiver_status/);
  // Long multi-part caveat moves out of the stretched table cell into a compact popover.
  expect(
    within(covCard).queryByText(
      "test date not stated; waiver status not stated; applicability not stated",
    ),
  ).toBeNull();
  const caveatTrigger = within(covCard).getByRole("button", {
    name: /View caveat for Allison Transmission First-lien net leverage/i,
  });
  expect(caveatTrigger).toHaveClass("min-h-8");
  fireEvent.click(caveatTrigger);
  const dialog = screen.getByRole("dialog", { name: "First-lien net leverage caveat" });
  expect(
    within(dialog).getByText(
      "test date not stated; waiver status not stated; applicability not stated",
    ),
  ).toBeVisible();
  expect(dialog.textContent).not.toMatch(/test_date|waiver_status/);
});

it("surfaces concise 24M liquidity withheld reason and shows horizontal scroll affordance when table overflows", async () => {
  let clientWidth = 800;
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockImplementation(() => clientWidth);
  vi.spyOn(HTMLElement.prototype, "scrollWidth", "get").mockImplementation(() => 1932);
  const overflowRows: QueryRow[] = [
    {
      key: "alsn",
      name: "Allison Transmission",
      runState: "Delivered",
      maturities: {
        annual_bars: [bar("FY2027", "500", "US$m")],
        stacked_by_seniority: false,
        total_liquidity: "1500",
        liquidity_unit: "US$m",
        coverage_24m_status: "withheld",
        coverage_24m_ratio: null,
        coverage_24m_gap: "Annual maturities cannot prove 24M coverage from this as_of date",
      },
      covenants: {
        tests: [cov("Net leverage", "x", "2.60x")],
      },
    },
  ];
  render(
    <CreditRiskLens
      snapshotRevision="rev"
      onIssuer={vi.fn()}
      onTrace={vi.fn()}
      rows={overflowRows}
    />,
  );
  const workspace = reg("Credit risk workspace");
  expect(workspace).toHaveClass("min-w-0");
  const matCard = reg("Maturity & liquidity wall");
  expect(within(matCard).getByText("24M liquidity withheld")).toBeVisible();
  expect(
    within(matCard).getByText("Annual maturities cannot prove 24M coverage from this as-of date"),
  ).toBeVisible();
  const covWrap = reg("Covenants and headroom table");
  expect(covWrap).toHaveClass("overflow-x-auto");
  expect(covWrap.tabIndex).toBe(0);
  const covCard = reg("Covenants & headroom");
  expect(
    await within(covCard).findByText("Scroll horizontally to see every column."),
  ).toBeVisible();
  expect(within(covCard).getByText("2.60×")).toBeVisible();
  clientWidth = 2000;
  fireEvent(window, new Event("resize"));
  expect(within(covCard).queryByText("Scroll horizontally to see every column.")).toBeNull();
  vi.restoreAllMocks();
});

it("formats comma-formatted covenant headroom with a unit suffix", () => {
  const commaRows: QueryRow[] = [
    {
      key: "alsn",
      name: "Allison Transmission",
      runState: "Delivered",
      covenants: {
        tests: [
          cov("Spread cushion", "bps", "1,200 bps"),
          cov("Breached cushion", "", "(1,200 bps)"),
        ],
      },
    },
  ];
  render(
    <CreditRiskLens snapshotRevision="rev" onIssuer={vi.fn()} onTrace={vi.fn()} rows={commaRows} />,
  );
  const covCard = reg("Covenants & headroom");
  expect(within(covCard).getByText("1,200bps")).toBeVisible();
  expect(within(covCard).getByText("(1,200bps)")).toBeVisible();
});

it("U14-R02 names the annual-bar convention once, not on every unit group", () => {
  render(
    <CreditRiskLens
      snapshotRevision="rev"
      onIssuer={vi.fn()}
      onTrace={vi.fn()}
      rows={rows.slice(0, 2)}
    />,
  );
  const card = reg("Maturity & liquidity wall");
  for (const unit of ["USD millions", "EUR millions"])
    expect(within(card).getAllByText(new RegExp(unit))[0]).toBeVisible();
  const repeats = within(card).queryAllByText(/Unstacked annual bars/);
  expect(repeats.length).toBeLessThanOrEqual(1);
});

it("U14-R02 draws no positive fill for a current 0x against a 5.0x limit, and keeps the limit marker", () => {
  const zero: QueryRow = {
    key: "zero",
    name: "Zero Current Co",
    runState: "Delivered",
    covenants: {
      tests: [cov("Net leverage", "x", "5.0", { current: "0", threshold: "5.0" })],
    },
  };
  render(
    <CreditRiskLens snapshotRevision="rev" onIssuer={vi.fn()} onTrace={vi.fn()} rows={[zero]} />,
  );
  const covCard = reg("Covenants & headroom");
  const track = covCard.querySelector('[aria-hidden="true"].relative');
  expect(track).not.toBeNull();
  expect(track?.querySelector(".border-l-2")).not.toBeNull();
  const fill = track?.querySelector<HTMLElement>(".bg-chart-1");
  const drawn = fill ? parseFloat(fill.style.width) > 0 || fill.style.minWidth !== "" : false;
  expect(drawn).toBe(false);
});
