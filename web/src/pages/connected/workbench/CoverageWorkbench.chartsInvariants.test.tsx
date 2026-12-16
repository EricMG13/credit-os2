import { fireEvent, screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import { change, click, envelope, mountWorkbench } from "./invariantFixture";
import type { QueryRow, SeriesPayload } from "./workbenchTypes";

const metric = "net_debt_to_ebitda";
const issuer: QueryRow = {
  key: "acme",
  name: "Acme",
  composite: "B2",
  runSector: "Industrials",
  factors: { Scale: 2 },
  cp1: {
    ratio: {
      [metric]: {
        metric,
        period_label: "FY2024",
        value: "6",
        unit: "x",
        origin: "stated",
        cohort_key: ["FY", "2024-Q4", "consolidated", "x", "USD"],
        note: null,
        gap_reason: null,
      },
    },
  },
  maturities: {
    annual_bars: [{ period: "FY2027", amount: "500", unit: "USD millions" }],
    total_liquidity: "200",
    liquidity_unit: "USD millions",
    coverage_24m_status: "withheld",
    coverage_24m_ratio: null,
    stacked_by_seniority: false,
  },
};
const expand = { name: /^Expand / };
const region = (name: string) => screen.getByRole("region", { name });
const tab = (name: string) => fireEvent.click(screen.getByRole("tab", { name }));

async function scatter() {
  click("Charts & compare");
  tab("Scatter & Curves");
  return screen.findByRole("tabpanel", { name: "Scatter & Curves" });
}

it("offers Expand on paired half-width charts and on detail-revealing cards, and hides it on the Rating table tabs", async () => {
  mountWorkbench([issuer]);
  await screen.findByRole("table", { name: "Monitor Summary Table" });
  expect(within(region("Scope summary")).queryAllByRole("button", expand)).toHaveLength(0);
  const charts = ["Fundamental credit", "Sector fundamentals", "Ratings & index"];
  expect(screen.getAllByRole("button", expand).map((el) => el.getAttribute("aria-label"))).toEqual(
    charts.map((name) => `Expand ${name}`),
  );
  for (const name of charts) {
    expect(region(name)).toHaveClass("col-span-6");
    expect(within(region(name)).getByRole("button", { name: `Expand ${name}` })).toBeVisible();
  }
  for (const name of ["Rating Averages", "Index Statistics"]) {
    tab(name);
    expect(within(region("Ratings & index")).queryAllByRole("button", expand)).toHaveLength(0);
  }

  fireEvent.click(screen.getByRole("button", { name: /Recommendation reference/ }));
  fireEvent.click(await screen.findByRole("option", { name: "Standing · CLO" }));
  const lone = await screen.findByRole("region", { name: "Fundamental credit" });
  expect(lone.parentElement).toHaveClass("grid-cols-1");
  expect(within(lone).getByRole("button", { name: "Expand Fundamental credit" })).toBeVisible();

  click("Screener");
  expect(await screen.findByRole("table", { name: "Screener table" })).toBeVisible();
  expect(screen.queryAllByRole("button", expand)).toHaveLength(0);
  expect(await scatter()).toBeVisible();
  expect(screen.queryAllByRole("button", expand)).toHaveLength(0);

  click("Credit risk");
  expect(region("Maturity & liquidity wall")).toHaveClass("col-span-12");
  expect(screen.queryAllByRole("button", expand)).toHaveLength(0);
  click("Qualitative");
  expect(region("Structured research grid")).toBeVisible();
  expect(region("Catalyst and decision timeline")).toBeVisible();
  expect(screen.queryAllByRole("button", expand)).toHaveLength(0);
});

it.each([
  ["four issuers", [100, 0, 0, 0], null],
  ["five issuers", [100, 0, 0, 0, 0], "0.50"],
  ["constant Y", [100, 100, 100, 100, 100], "N/A (constant Y)"],
] as const)("starts with OLS off and applies the fit rule for %s", async (_, spreads, r2) => {
  const rows = spreads.map((spread, i) => ({
    key: `issuer-${String(i)}`,
    name: `Issuer ${String(i + 1)}`,
    runAsOf: "2024-12-31",
    creditScore: i + 1,
    rv: { Currency: "USD", mid_3y_dm: spread },
  }));
  mountWorkbench(rows);
  await screen.findByRole("table", { name: "Monitor Summary Table" });
  const plot = within(await scatter());
  change("X axis", "rec.credit_score");
  const toggle = plot.getByRole("checkbox", { name: "Show OLS fit (computed)" });
  expect(toggle).not.toBeChecked();
  expect(plot.queryByLabelText("OLS fitted line")).toBeNull();
  fireEvent.click(toggle);
  if (r2 === null) {
    expect(plot.getByText("Requires at least 5 issuers")).toBeVisible();
    expect(plot.queryByLabelText("OLS fitted line")).toBeNull();
  } else {
    expect(plot.getByRole("button", { name: /OLS fit Trace$/u })).toHaveTextContent(
      `R²: ${r2} · n = 5`,
    );
    const fit = plot.getByLabelText("OLS fitted line");
    const svg = fit.closest("svg");
    const clip = Array.from(svg?.querySelectorAll("clipPath") ?? []).find(
      (path) => fit.getAttribute("clip-path") === `url(#${path.id})`,
    );
    expect(clip).toBeDefined();
    const rect = clip?.querySelector("rect");
    expect(rect).toHaveAttribute("x", fit.getAttribute("x1"));
    expect(rect).toHaveAttribute("y", "20");
    expect(rect).toHaveAttribute("height", "220");
    expect(Number(rect?.getAttribute("x")) + Number(rect?.getAttribute("width"))).toBe(
      Number(fit.getAttribute("x2")),
    );
    if (r2 === "0.50") expect(Number(fit.getAttribute("y2"))).toBeGreaterThan(240);
    else expect(fit.getAttribute("y1")).toBe(fit.getAttribute("y2"));
  }
});

it("breaks the trend across a missing quarter and preserves or excludes zero by anchor", async () => {
  const periods = ["FQ:2024-Q1", "FQ:2024-Q2", "FQ:2024-Q3", "FQ:2024-Q4"];
  const zero = "FQ:2024-Q1";
  const defaultAnchor = "FQ:2024-Q3";
  mountWorkbench([issuer], {
    reply(path, init) {
      if (path !== "/connected/coverage/series")
        throw new Error(`Unexpected trend request: ${path}`);
      if (typeof init?.body !== "string") throw new Error("Expected a series request body");
      const body = JSON.parse(init.body) as {
        transform: string;
        anchorPeriod: string | null;
      };
      const indexed = body.transform === "indexed_100";
      const excluded = indexed && body.anchorPeriod === zero;
      const rawValues = ["0", null, "5", "10"];
      const values = excluded
        ? [null, null, null, null]
        : indexed
          ? ["0.0", null, "100.0", "200.0"]
          : rawValues;
      const payload: SeriesPayload = {
        periods,
        anchorPeriod: indexed ? (body.anchorPeriod ?? defaultAnchor) : null,
        series: [
          {
            entity: issuer.key,
            metric,
            rawValues,
            transformedValues: values,
            displayValues: values,
            units: ["x", null, "x", "x"],
            origins: ["stated", null, "stated", "stated"],
            note: excluded ? "Missing or non-positive anchor" : null,
            excludedFromTransform: excluded,
          },
        ],
      };
      return envelope(payload);
    },
  });
  fireEvent.click(await screen.findByRole("button", { name: "Charts & compare" }));
  change("Period kind", "FQ");
  const path = await screen.findByTestId("series-path");
  expect(path.getAttribute("d")).toMatch(/^M [^ML]+ M [^ML]+ L [^ML]+$/);
  expect(screen.getByText("2024-Q2")).toBeVisible();
  change("Transform", "indexed_100");
  expect(await screen.findByText("Anchor period 2024-Q3")).toBeVisible();
  click("Data Table");
  const series = within(screen.getByRole("row", { name: /^Acme / }));
  expect(series.getAllByRole("cell").map((cell) => cell.textContent)).toEqual([
    "Net leverage",
    "0.0 · Index · computed",
    "–",
    "100.0 · Index · computed",
    "200.0 · Index · computed",
    "",
  ]);
  click("Chart");
  change("Anchor period", zero);
  expect(
    await screen.findByText("Acme · Net leverage · Excluded at anchor: explicit zero"),
  ).toBeVisible();
  expect(screen.queryByTestId("series-path")).toBeNull();
});
