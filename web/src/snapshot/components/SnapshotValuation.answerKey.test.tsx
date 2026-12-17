import { act, fireEvent, render, screen, within } from "@testing-library/react";
import { SnapshotApp } from "../SnapshotApp";
import type { SnapshotPayload } from "../types";
import { makePayload } from "./payload.fixture";

function draw(edit: (payload: SnapshotPayload) => void) {
  const payload = makePayload();
  edit(payload);
  render(<SnapshotApp payload={payload} initialAnalyst={null} pristineDocHtml="<html></html>" />);
}

function withRelativeValue(payload: SnapshotPayload) {
  const row = (name: string, maturity: string, dm: string | null) => ({
    name,
    figures: { Maturity: maturity, "Mid 3Y DM": dm, Rating: "B+" },
    bid: null,
    ask: null,
    mid: null,
    traceId: "t.profile",
  });
  payload.relativeValue = {
    ...payload.relativeValue,
    hasLoans: true,
    issuerRows: [row("Northbridge A", "31-Mar-31", "425")],
    peerRows: [row("Peer A", "01-Sep-32", "0"), row("Peer B", "30-Jun-33", null)],
    totalSelectedPeers: 2,
  };
}

const matrix = (table: HTMLElement) =>
  within(table)
    .getAllByRole("row")
    .map((row) => Array.from(row.children, (cell) => cell.textContent));

function markerSignature(symbol: Element) {
  const selector = "path, circle, rect, polygon, ellipse, use";
  const glyph = symbol.matches(selector) ? symbol : symbol.querySelector(selector);
  return glyph === null
    ? null
    : [
        glyph.localName,
        // Path commands retain the drawing geometry after removing the data coordinates.
        glyph.getAttribute("d")?.replaceAll(/[-+]?\d+(?:\.\d+)?(?:e[-+]?\d+)?/gi, ""),
        glyph.getAttribute("href"),
        glyph.getAttribute("stroke-dasharray"),
        glyph.getAttribute("stroke-width"),
      ];
}

it.each(["Reader", "print"] as const)(
  "shows the valuation figure's labeled axes and different issuer and peer symbols in %s",
  (view) => {
    draw(withRelativeValue);
    if (view === "Reader") {
      fireEvent.click(screen.getByRole("button", { name: "Reader" }));
    } else {
      const editChart = within(screen.getByRole("region", { name: "Relative value" }));
      fireEvent.click(editChart.getByRole("button", { name: "Table" }));
      expect(editChart.getByRole("table", { name: "3Y DM by maturity" })).toBeVisible();
      act(() => {
        window.dispatchEvent(new Event("beforeprint"));
      });
    }

    const panel = screen.getByRole("region", { name: "Relative value" });
    const chart = within(panel);
    const visibleFigureText = (name: RegExp) =>
      chart
        .queryAllByText(name)
        .find((element) => element.closest("table, .recharts-tooltip-wrapper") === null);
    expect(chart.queryByRole("table", { name: "3Y DM by maturity" })).not.toBeInTheDocument();
    expect.soft(visibleFigureText(/^Maturity(?: year| \(year\))?$/i)).toBeVisible();
    expect.soft(visibleFigureText(/^3Y DM \(bps\)$/i)).toBeVisible();
    expect.soft(visibleFigureText(/^Issuer$/i)).toBeVisible();
    expect.soft(visibleFigureText(/^Peers?$/i)).toBeVisible();

    const symbols = Array.from(panel.querySelectorAll(".recharts-scatter-symbol"), markerSignature);
    expect(symbols).toHaveLength(2);
    expect(symbols).not.toContain(null);
    expect(symbols[0]).not.toEqual(symbols[1]);
  },
);

it("preserves maturity years, basis points, zero and unpriced rows in relative value", () => {
  draw(withRelativeValue);
  const chart = within(screen.getByRole("region", { name: "Relative value" }));
  const peerWithoutPrice = within(
    chart.getByRole("table", { name: "Relative value table" }),
  ).getByRole("row", { name: /Peer B/ });
  expect(within(peerWithoutPrice).getByRole("textbox", { name: "Maturity Peer B" })).toHaveValue(
    "30-Jun-33",
  );
  expect(within(peerWithoutPrice).getByRole("textbox", { name: "3Y DM Peer B" })).toHaveValue("");

  fireEvent.click(chart.getByRole("button", { name: "Table" }));
  const plotRows = matrix(chart.getByRole("table", { name: "3Y DM by maturity" })).slice(1);
  expect(plotRows).toEqual([
    ["Issuer: Northbridge A", "2031", "425"],
    ["Peer A", "2032", "0"],
  ]);
});

it("labels the unconverted maturity wall scale near its figure and preserves all buckets", () => {
  draw((payload) => {
    payload.capitalStructure.maturityWallMixed = true;
    payload.capitalStructure.maturityWall = [
      { year: "2027", seniority: "Senior secured (USD)", amount: "200", currency: "USD" },
      { year: "2027", seniority: "Senior unsecured (USD)", amount: "100", currency: "USD" },
      { year: "2028", seniority: "Senior secured (EUR)", amount: "300", currency: "EUR" },
      { year: "2029", seniority: "Senior secured (USD)", amount: "0", currency: "USD" },
    ];
  });

  const wall = within(screen.getByRole("region", { name: /^Maturity wall(?! chart$)/i }));
  const figure = wall.getByRole("region", { name: "Maturity wall chart" });
  const basis = wall
    .queryAllByText(/(?:native|original) currenc(?:y|ies)|unconverted/i)
    .find(
      (label) =>
        figure.contains(label) ||
        (label.compareDocumentPosition(figure) & Node.DOCUMENT_POSITION_FOLLOWING) !== 0,
    );
  expect.soft(basis).toBeVisible();

  fireEvent.click(wall.getByRole("button", { name: "Table" }));
  expect(matrix(wall.getByRole("table", { name: /Maturity wall/i }))).toEqual([
    ["Year", "Senior secured (USD)", "Senior unsecured (USD)", "Senior secured (EUR)"],
    ["2027", "200", "100", "–"],
    ["2028", "–", "–", "300"],
    ["2029", "0", "–", "–"],
  ]);
});
