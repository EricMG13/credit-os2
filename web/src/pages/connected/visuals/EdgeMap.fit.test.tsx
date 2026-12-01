// A relationship map fits the width it is given: every node inside the drawing, nothing behind a
// sideways scroll, no name clamped (2026-12-01 browser check: CP-2 and CP-2A cut nodes off at
// 1024 to 1440). The node names are the ones that check saw cut off, laid out by hand in four
// columns as those two maps are.
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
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

function draw(width: number, compactKey: boolean) {
  boxOf(width);
  render(
    <>
      {edgeMap(
        {
          line: 1,
          headers: ["From", "Relationship", "Edge type", "To", "Evidence"],
          rows: EDGES.map((edge) => [...edge, "Source"]),
        },
        { compactKey },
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
});
