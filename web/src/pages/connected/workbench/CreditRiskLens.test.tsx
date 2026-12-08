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
  "USD millions · Unstacked annual bars|EUR millions · Unstacked annual bars|computed|$800m|Partial · 1 missing|€200m|100 USD|€675m|24M liquidity withheld";

it("renders X-axis maturities, partial/computed badges, covenants, G-5 suppression, and recovery", async () => {
  const q = { rows, totalCount: 3, excludedCounts: { unverified: 1, preview: 0, missing: 0 } };
  const ok = (data: unknown) =>
    Response.json({ schemaVersion: 2, snapshotRevision: "rev", warnings: z, data });
  vi.stubGlobal("fetch", (u: S) =>
    Promise.resolve(ok(u.endsWith("/meta") ? meta : u.includes("/issuer/") ? north : q)),
  );
  const { container } = render(<CoverageWorkbench />);
  fireEvent.click(await screen.findByRole("button", { name: "Credit Risk" }));
  const matCard = await screen.findByRole("region", { name: "Maturity & liquidity wall" });
  const chart = within(matCard).getByRole("region", { name: "Maturity wall chart" });
  expect([chart.className.includes("min-w-0"), chart.tabIndex]).toEqual([true, 0]);
  const li = chart.querySelectorAll("li");
  expect(`${li[0]?.textContent ?? ""}${li[1]?.textContent ?? ""}`).toMatch(/FY2026.*FY2027/);
  hasAll(matCard, MAT_ALL);
  expect(within(matCard).getByText(/Financial foundation schedule ends/)).toBeVisible();
  expect(within(matCard).queryByText("100 USD millions")).toBeNull();
  const covCard = reg("Covenants & headroom");
  hasAll(covCard, "not the tested ratio|0.80×|(0.50×)|(5.0pp)|5.25x|Step-down due");
  expect(within(covCard).queryByText("20 Not supplied")).toBeNull();
  expect(screen.queryByRole("region", { name: "Base → Downside" })).toBeNull();
  expect(screen.getByText("Downside stress not supplied (0 of 2 issuers)")).toBeVisible();
  const rec = reg("Recovery by scenario");
  expect(within(rec).queryByRole("button", { name: "Expand Recovery by scenario" })).toBeNull();
  hasAll(rec, `Fulcrum: ${SUN}|100.0%|37.5%|Claim not stated`);
  expect(within(rec).getByText(/Fulcrum: Senior u/)).toHaveClass("bg-utility-yellow-50");
  fireEvent.click(btn(rec, "Downside"));
  hasAll(rec, `Fulcrum: ${SSTL}|75.0%|0.0%`);
  fireEvent.click(btn(rec, "Severe"));
  expect(within(rec).getByText("Not supplied for Severe")).toBeVisible();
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

it("formats raw covenant gap_reason snake_case tokens into human-readable prose", () => {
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
        ],
      },
    },
  ];
  render(
    <CreditRiskLens snapshotRevision="rev" onIssuer={vi.fn()} onTrace={vi.fn()} rows={gapRows} />,
  );
  const covCard = reg("Covenants & headroom");
  expect(
    within(covCard).getByText(
      "test date not stated; waiver status not stated; applicability not stated",
    ),
  ).toBeVisible();
  expect(covCard.textContent).not.toMatch(/test_date|waiver_status/);
});
