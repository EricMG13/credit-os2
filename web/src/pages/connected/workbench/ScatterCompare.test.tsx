import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { ScatterAndCurveView } from "./ScatterAndCurveView";
import type { QueryRow } from "./workbenchTypes";
afterEach(vi.unstubAllGlobals);
const context = { periodKey: null, snapshotRevision: "r1", selectedKeys: new Set<string>() };
const props = { ...context, reloadRevision: vi.fn(() => true), onIssuer: vi.fn() };
const button = (name: string | RegExp) => screen.getByRole("button", { name });
const select = (name: string, value: string) =>
  fireEvent.change(screen.getByLabelText(name), { target: { value } });
const fit = () => screen.queryByLabelText("OLS fitted line");
const rows = [1, 2, 3, 4, 5].map((n) => {
  const rv = { Currency: "USD", mid_3y_dm: Number(n === 1), mid_ytm: 5, Size: 1 };
  const key = n === 5 ? "internal-key-47" : String(n);
  const name = n === 5 ? key : `Issuer ${key}`;
  return { key, name, runAsOf: "2026-01-01", creditScore: n, currency: "USD", rv };
});
it("requires five comparable issuers for an opt-in clipped fit and exposes exact residuals", () => {
  const peer = { key: "peer", rv: { mid_3y_dm: 2 }, creditScore: 10 };
  const view = (rows: QueryRow[]) => <ScatterAndCurveView {...props} rows={rows} marketOnly={2} />;
  const { rerender } = render(view([{ key: "missing" }]));
  expect(screen.getByText(/Source gap.*1/)).toBeVisible();
  expect(screen.queryByLabelText("X axis")).toBeNull();
  rerender(view([...rows.slice(0, 4), peer]));
  expect(screen.getByText("Excluded 3 market-only peers")).toBeVisible();
  select("X axis", "rec.credit_score");
  expect(fit()).toBeNull();
  fireEvent.click(screen.getByRole("checkbox"));
  expect(screen.getByText("Requires at least 5 issuers")).toBeVisible();
  rerender(view(rows));
  const summary = screen.getByText("OLS fit Trace").closest("summary");
  expect(summary).toHaveTextContent(/computed.*R²: 0.50 · n = 5/);
  fireEvent.click(screen.getByText("OLS fit Trace"));
  expect(screen.getByText("Slope -1/5 · Intercept 4/5")).toBeVisible();
  expect(screen.getByText(/Issuer 1.*2\/5 bps above line/)).toBeVisible();
  expect(fit()).toHaveAttribute("clip-path");
  expect(button(/^Unnamed issuer/)).toBeVisible();
  fireEvent.click(button("Data Table"));
  expect(screen.getByRole("table")).toHaveTextContent("Unnamed issuer");
  fireEvent.click(button("Chart"));
  rerender(view(rows.map((r, i) => ({ ...r, rv: { ...r.rv, Currency: i ? "USD" : "EUR" } }))));
  expect(fit()).toBeNull();
  select("Y axis", "rv.Size");
  expect(fit()).toBeNull();
  const bare = rows.map((r, i) => ({
    ...r,
    size_currency: "USD",
    rv: { ...r.rv, Size: i ? 500 : 1055, ...(i ? { size_unit: "$Mn" } : {}) },
  }));
  rerender(view(bare));
  expect(fit()).toBeNull();
  expect(screen.getByText("Mixed units for this axis selection.")).toBeVisible();
  rerender(view(bare.map((r) => ({ ...r, rv: { ...r.rv, size_unit: undefined } }))));
  expect(fit()).toBeNull();
  expect(screen.getByRole("group", { name: /^Size by / })).toBeVisible();
  rerender(view(bare.map((r) => ({ ...r, rv: { ...r.rv, size_unit: "$Mn" } }))));
  expect(fit()).not.toBeNull();
  const kind = { origin: "stated" as const, cohort_key: null, note: null, gap_reason: null };
  const leverage = { ...kind, metric: "net_lev", period_label: "FY", unit: "TBD" };
  const sized = rows.map((r, i) => ({
    ...r,
    size_currency: "USD",
    units: { "rv.Size": i ? "USD millions" : "USD billions" },
    cp1: { ratios: {}, ratio: { net_lev: { ...leverage, value: String(i + 1) } } },
  }));
  rerender(view(sized));
  expect(fit()).toBeNull();
  expect(screen.getByText("Mixed units for this axis selection.")).toBeVisible();
  select("Y axis", "rv.mid_3y_dm");
  select("X axis", "cp1.ratio.net_lev");
  expect(fit()).toBeNull();
  expect(screen.getByText(/Requires matching currencies and resolved units/)).toBeVisible();
});
it("plots validated UTC maturities by currency and offers the same curve as a table", async () => {
  const [date, id] = ["2030-05-03", "3Y DM:hy"];
  const points = [{ date, value: "100", currency: "USD" }];
  const data = { rvHistory: [{ id, label: "HY", unit: "bps", points }] };
  vi.stubGlobal("fetch", () => Promise.resolve(Response.json({ data, snapshotRevision: "r1" })));
  const leg = (key: string, value: string | null, Currency = "USD") => {
    return { key, maturity: { value, text: "05/03/2030" }, rv: { Currency, mid_3y_dm: 200 } };
  };
  const tranches = [leg("valid", date), leg("invalid", null), leg("unknown", date, "TBD")];
  render(<ScatterAndCurveView {...props} rows={[{ key: "curve", name: "Curve", tranches }]} />);
  fireEvent.click(button("Credit Curve"));
  expect(screen.queryByRole("option", { name: "TBD" })).toBeNull();
  const region = screen.getByRole("region", { name: "Scatter and curve chart" });
  expect(region).toHaveAttribute("tabindex", "0");
  expect(button(/^Curve · 2030-05-03/)).toBeVisible();
  expect(screen.getAllByRole("button", { name: /^Curve ·/ })).toHaveLength(1);
  await screen.findByLabelText("Index Statistics");
  select("Index Statistics", id);
  const line = screen.getByLabelText("Index Statistics reference");
  expect(line.getAttribute("y1")).toBe(line.getAttribute("y2"));
  fireEvent.click(button("Data Table"));
  expect(button("Data Table")).toHaveClass("bg-surface-selected");
  expect(screen.getByRole("table")).toHaveTextContent(date);
});
