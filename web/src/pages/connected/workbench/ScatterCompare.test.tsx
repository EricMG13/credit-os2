import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ScatterAndCurveView } from "./ScatterAndCurveView";
import { SideBySideCompareView } from "./SideBySideCompareView";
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
  const trigger = button(/OLS fit Trace$/u);
  expect(trigger).toHaveTextContent(/^R²: 0\.50 · n = 5 · OLS fit Trace$/u);
  expect(within(trigger).queryByText("computed")).toBeNull();
  fireEvent.click(trigger);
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
const DESK = [
  "Desk RV signal",
  "Desk DM vs peer (bps)",
  "Desk peer 3Y DM (bps)",
  "Desk peer basis",
];
const desk = {
  "RV Signal": "RICH",
  "DM vs Peer": -120,
  "Peer 3Y DM": 460,
  "Peer Basis": "Sector+Rtg (11)",
};
it("AK-C1: the scatter axes hold none of the desk columns", () => {
  render(
    <ScatterAndCurveView {...props} rows={rows.map((r) => ({ ...r, rv: { ...r.rv, ...desk } }))} />,
  );
  for (const axis of ["X axis", "Y axis"]) {
    const labels = within(screen.getByLabelText(axis))
      .getAllByRole("option")
      .map((o) => o.textContent);
    expect(labels).toContain("Mid 3Y DM");
    expect(labels.filter((l) => DESK.includes(l))).toEqual([]);
  }
});
const tranche = (n: number, rv: Record<string, string | null>) => ({
  key: `t${String(n)}`,
  rv: { Maturity: "2031-11-15", ...rv },
});
const loans = [
  tranche(1, { "Loan Name": "SYN1 TL B 1L USD", "Loan Type": null }),
  tranche(2, { "Loan Name": "SYN2 TL B 1L USD", "Loan Type": "B1" }),
  tranche(3, { "Loan Name": null, "Loan Type": "B" }),
];
const renderCompare = (onTrace = vi.fn(), traceId?: string) => {
  const compared = loans.slice(0, 2).map((t, i) => ({
    ...t,
    isBenchmark: false,
    deltaVsBenchmark: {},
    rv: { ...t.rv, ...desk },
    creditScore: i,
    traceId,
  }));
  const envelope = {
    data: { columns: compared },
    schemaVersion: 2,
    snapshotRevision: "r1",
    warnings: [],
  };
  vi.stubGlobal("fetch", () => Promise.resolve(Response.json(envelope)));
  const row = { key: "syn1", name: "Syn 1", tranches: loans };
  const view = { ...props, rows: [row], cohortRevision: "r1", getRevision: () => "r1" };
  render(
    <SideBySideCompareView
      {...view}
      context={{ scope: { kind: "all" }, recommendationReference: { kind: "none" } }}
      selectedKeys={new Set(loans.map((t) => t.key))}
      onTrace={onTrace}
      revisionPending={false}
    />,
  );
  fireEvent.change(screen.getByLabelText("Entity type"), { target: { value: "instruments" } });
};
it("AK-C3: the compare option names a loan by Loan Name, then Loan Type", () => {
  renderCompare();
  const names = [
    "Syn 1 · SYN1 TL B 1L USD · 2031-11-15 · Tranche 1",
    "Syn 1 · SYN2 TL B 1L USD · 2031-11-15 · Tranche 2",
    "Syn 1 · B · 2031-11-15 · Tranche 3",
  ];
  for (const name of names) expect(button(`Remove ${name}`)).toBeVisible();
});
it("AK-C1: the compare view draws Loan name and none of the desk columns", async () => {
  renderCompare();
  expect(await screen.findByRole("rowheader", { name: "Loan type" })).toBeVisible();
  expect(screen.getByRole("rowheader", { name: "Loan name" })).toBeVisible();
  expect(screen.queryAllByRole("rowheader", { name: /^Desk / })).toEqual([]);
  expect(screen.queryByText(/RICH|Sector\+Rtg/)).toBeNull();
});

it("uses one header Trace when two named tranches carry the same issuer evidence", async () => {
  const onTrace = vi.fn();
  renderCompare(onTrace, "issuer-syn1");
  const table = within(await screen.findByRole("table", { name: "Side-by-side comparison" }));
  const trace = table.getByRole("button", { name: /^Trace for/u });
  expect(trace).toHaveAccessibleName(
    "Trace for Syn 1 · SYN1 TL B 1L USD · 2031-11-15 · Tranche 1, " +
      "Syn 1 · SYN2 TL B 1L USD · 2031-11-15 · Tranche 2",
  );
  expect(trace.closest("th")).toHaveAttribute("scope", "col");
  fireEvent.click(trace);
  expect(onTrace).toHaveBeenCalledExactlyOnceWith("issuer-syn1");
});

const ownText = (el: Element) =>
  Array.from(el.childNodes)
    .filter((node) => node.nodeType === Node.TEXT_NODE)
    .map((node) => node.textContent ?? "")
    .join("");

it("U14-C01 with no book loaded, the empty message names the unavailable market axis and its selector", () => {
  const noBook = [1, 2, 3, 4, 5].map((n) => ({
    key: `i${String(n)}`,
    name: `Issuer ${String(n)}`,
    runAsOf: "2026-01-01",
    creditScore: n,
  }));
  render(<ScatterAndCurveView {...props} rows={noBook} />);
  select("X axis", "rec.credit_score");
  const notes = screen
    .queryAllByText(/./, { ignore: "option, select, label, script, style" })
    .filter((el) => /Mid 3Y DM/.test(ownText(el)) && /Y axis/.test(ownText(el)));
  expect(notes.length).toBeGreaterThan(0);
});

it("U14-C01 adds intermediate ticks on a non-degenerate domain only", () => {
  const { container, rerender } = render(<ScatterAndCurveView {...props} rows={rows} />);
  select("X axis", "rec.credit_score");
  const ticks = (anchor: "end" | "middle") =>
    Array.from(
      container.querySelectorAll(`svg text[text-anchor="${anchor}"]`),
      (t) => t.textContent,
    );
  expect(container.querySelector("svg")).not.toBeNull();
  const xTicks = Array.from(
    container.querySelectorAll("svg text.cs-cov-axis"),
    (t) => t.textContent,
  );
  expect(xTicks).toContain("3");
  expect(ticks("end")).toContain("0.5");
  const flat = rows.map((r) => ({ ...r, rv: { ...r.rv, mid_3y_dm: 7 } }));
  rerender(<ScatterAndCurveView {...props} rows={flat} />);
  expect(ticks("end")).toEqual(["7"]);
});

describe("U14-C02 credit curve tranches", () => {
  const date = "2030-05-03";
  const leg = (key: string, rv: Record<string, string | number | null>, value = date) => ({
    key,
    maturity: { value, text: value },
    rv: { Currency: "USD", mid_3y_dm: 200, ...rv },
  });
  const tranches = [
    leg("t1", { "Loan Name": "SYN1 TL B 1L USD" }),
    leg("t2", { "Loan Name": "SYN2 TL B 1L USD" }),
    leg("t3", { "Loan Name": null, "Loan Type": "B" }, "2031-01-01"),
  ];
  const open = () => {
    vi.stubGlobal("fetch", () =>
      Promise.resolve(Response.json({ data: { rvHistory: [] }, snapshotRevision: "r1" })),
    );
    render(<ScatterAndCurveView {...props} rows={[{ key: "curve", name: "Curve", tranches }]} />);
    fireEvent.click(button("Credit Curve"));
  };

  it("U14-C02 every tranche is its own control, named by Loan Name with the parent, even at one coordinate", () => {
    open();
    expect(screen.getAllByRole("button", { name: /SYN1 TL B 1L USD/ })).toHaveLength(1);
    expect(screen.getAllByRole("button", { name: /SYN2 TL B 1L USD/ })).toHaveLength(1);
    expect(button(/SYN1 TL B 1L USD/)).toHaveAccessibleName(/Curve/);
    // A missing Loan Name falls back to the supplied Loan Type.
    const fallback = screen.getByRole("button", { name: /2031-01-01/ });
    expect(fallback).toHaveAccessibleName(/\bB\b/);
    expect(fallback).not.toHaveAccessibleName(/SYN/);
  });

  it("U14-C02 the table gives each tranche its own row with the parent and the exact axes", () => {
    open();
    fireEvent.click(button("Data Table"));
    const table = within(screen.getByRole("table"));
    for (const name of ["SYN1 TL B 1L USD", "SYN2 TL B 1L USD"]) {
      const row = table.getByText(new RegExp(name)).closest("tr");
      if (!row) throw new Error(`Missing row for ${name}`);
      expect(row).toHaveTextContent("Curve");
      expect(row).toHaveTextContent(date);
      expect(row).toHaveTextContent("200");
    }
  });
});
