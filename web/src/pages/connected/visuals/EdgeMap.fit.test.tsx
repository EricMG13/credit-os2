// A relationship map fits the width it is given: every node inside the drawing, nothing behind a
// sideways scroll, no name clamped (2026-12-01 browser check: CP-2 and CP-2A cut nodes off at
// 1024 to 1440). The node names are the ones that check saw cut off, laid out by hand in four
// columns as those two maps are.
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { tableSection } from "../report/leads/lead.fixture";
import { modulePage } from "../report/leads/lead.page";
import { entry, table } from "../report/overview/rows.fixture";
import { regionNamed } from "../report/regionQueries";
import { edgeMap } from "./EdgeMap";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

function boxOf(width: number) {
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
  vi.spyOn(Element.prototype, "getBoundingClientRect").mockReturnValue({ width } as DOMRect);
}

const EDGES = [
  ["Replacement shipment weakness", "lowers", "assumption", "Margin and absorption pressure"],
  ["Margin and absorption pressure", "reduces", "assumption", "Static EBITDA reduction"],
  ["Static EBITDA reduction", "trips", "test outcome", "Leverage watch exceeded"],
  ["Static EBITDA reduction", "turns", "test outcome", "Negative operating FCF"],
  ["Static EBITDA reduction", "strains", "explanation", "Receivables renewal sensitivity"],
];
const NAMES = [...new Set(EDGES.flatMap(([from = "", , , to = ""]) => [from, to]))];

function draw(width: number, compactKey: boolean, scrollWhenWide = false) {
  boxOf(width);
  render(
    <>
      {edgeMap(
        {
          line: 1,
          headers: ["From", "Relationship", "Edge type", "To", "Evidence"],
          rows: EDGES.map((edge) => [...edge, "Source"]),
        },
        { compactKey, scrollWhenWide },
      )}
    </>,
  );
}

it.each([
  [620, true],
  [646, false],
  [1030, false],
])("draws every node inside a %ipx box (compact %s)", (width, compactKey) => {
  draw(width, compactKey);
  const graph = screen.getByRole("img", { name: /Directed relationship graph/ });
  const drawnWidth = Number(graph.getAttribute("width"));
  expect(drawnWidth).toBeLessThanOrEqual(width);
  const badges = [...graph.querySelectorAll("[data-map-edge] circle")];
  expect(badges).toHaveLength(EDGES.length);
  for (const badge of badges) {
    const x = Number(badge.getAttribute("cx"));
    const radius = Number(badge.getAttribute("r"));
    expect(x - radius).toBeGreaterThan(0);
    expect(x + radius).toBeLessThan(drawnWidth);
  }
  const nodes = [...graph.querySelectorAll("[data-map-node]")];
  expect(nodes.map((node) => node.getAttribute("data-map-node"))).toEqual(NAMES);
  for (const node of nodes) {
    const frame = node.querySelector("foreignObject");
    const x = Number(frame?.getAttribute("x"));
    expect(x).toBeGreaterThanOrEqual(0);
    expect(x + Number(frame?.getAttribute("width"))).toBeLessThanOrEqual(drawnWidth);
    expect(node).toHaveTextContent(node.getAttribute("data-map-node") ?? "");
  }
  expect(document.querySelector("[class*=overflow-x-auto], [class*=line-clamp]")).toBeNull();
});

it("lists each numbered connection with both ends when the columns cannot fit", () => {
  draw(300, true);
  expect(screen.queryByRole("img", { name: /Directed relationship graph/ })).toBeNull();
  const rows = within(screen.getByRole("list", { name: "Connection key" })).getAllByRole(
    "listitem",
  );
  expect(rows).toHaveLength(EDGES.length);
  EDGES.forEach(([from, relationship, type, to], at) => {
    for (const words of [from, relationship, type, to])
      expect(rows[at]).toHaveTextContent(words ?? "");
  });
  expect(rows[4]?.textContent.match(/explanation/g)).toHaveLength(1);
});

it("shows each compact connection's type once in the diagram key", () => {
  draw(620, true);
  const key = within(screen.getByRole("list", { name: "Connection key" }));
  expect(key.getAllByRole("listitem")[4]).toHaveTextContent(/^strains · explanation$/);
});

it("fits a diagram in the card before using the scroll fallback", () => {
  draw(646, false, true);
  const graph = screen.getByRole("img", { name: /Directed relationship graph/ });
  expect(Number(graph.getAttribute("width"))).toBeLessThanOrEqual(646);
  expect(screen.queryByRole("region", { name: "Scrollable relationship graph" })).toBeNull();
});

const TRANSMISSION = [
  ["Replacement shipments", "pressure", "Margin and absorption"],
  ["Margin and absorption", "reduce", "EBITDA"],
  ["EBITDA", "raises", "Net leverage"],
  ["Net leverage", "tightens", "Refinancing capacity"],
  ["Replacement shipments", "slow", "Cash conversion"],
  ["Cash conversion", "reduces", "Free cash flow"],
  ["Free cash flow", "weakens", "Liquidity"],
  ["Liquidity", "limits", "Refinancing capacity"],
  ["EBITDA", "affects", "Cash interest coverage"],
] as const;

function drawTransmission(width: number) {
  boxOf(width);
  const map = table(
    40,
    ["From", "Relationship", "Edge type", "To", "Evidence"],
    TRANSMISSION.map(([from, relationship, to]) => [
      from,
      relationship,
      "Transmission",
      to,
      "Filing",
    ]),
  );
  const made = entry("CP-2", [], [tableSection("Map: credit-risk transmission", map)]);
  made.output.maps = [{ name: "credit-risk transmission", table: 40, gap: null }];
  render(modulePage(made, "CP-2", "Fundamental credit"));
  return within(regionNamed("Credit-risk transmission"));
}

it("lists all nine transmission edges at 646px and keeps every row source in Table view", () => {
  const panel = drawTransmission(646);
  expect(panel.queryByRole("img", { name: /Directed relationship graph/ })).toBeNull();
  expect(panel.queryByRole("region", { name: "Scrollable relationship graph" })).toBeNull();
  const rows = within(panel.getByRole("list", { name: "Connection key" })).getAllByRole("listitem");
  expect(rows).toHaveLength(9);
  TRANSMISSION.forEach(([from, relationship, to], index) => {
    expect(rows[index]).toHaveTextContent(`${from} → ${to} · Transmission`);
    expect(rows[index]).toHaveTextContent(relationship);
  });
  expect(panel.getByRole("link", { name: "Source for Credit-risk transmission" })).toHaveAttribute(
    "href",
    expect.stringMatching(/-40$/),
  );
  fireEvent.click(panel.getByRole("button", { name: "Table" }));
  TRANSMISSION.forEach(([from, , to], index) => {
    expect(panel.getByRole("link", { name: `Source for ${from} to ${to}` })).toHaveAttribute(
      "href",
      expect.stringMatching(new RegExp(`-${String(index + 42)}$`)),
    );
  });
});

it("draws all nine transmission edges in the SVG once the columns fit", () => {
  const panel = drawTransmission(768);
  const graph = panel.getByRole("img", { name: /Directed relationship graph/ });
  expect(Number(graph.getAttribute("width"))).toBeLessThanOrEqual(768);
  expect(graph.querySelectorAll("[data-map-edge]")).toHaveLength(9);
});
