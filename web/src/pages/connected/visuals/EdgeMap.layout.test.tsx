import { cleanup, render, screen } from "@testing-library/react";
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

it("keeps numbered badges separated on crossing edges without collision", () => {
  boxOf(1000);
  render(
    <>
      {edgeMap({
        line: 1,
        headers: ["From", "Relationship", "Edge type", "To", "Evidence"],
        rows: [
          ["Driver Top", "crosses down", "Documentary Fact", "Outcome Bottom", "S1"],
          ["Driver Bottom", "crosses up", "Documentary Fact", "Outcome Top", "S2"],
          ["Driver Top", "links top", "Documentary Fact", "Outcome Top", "S3"],
          ["Driver Bottom", "links bottom", "Documentary Fact", "Outcome Bottom", "S4"],
        ],
      })}
    </>,
  );

  const circles = [...document.querySelectorAll<SVGCircleElement>("[data-map-edge] circle")];
  expect(circles).toHaveLength(4);
  const points = circles.map((c) => ({
    x: Number(c.getAttribute("cx")),
    y: Number(c.getAttribute("cy")),
  }));

  for (let i = 0; i < points.length; i += 1) {
    for (let j = i + 1; j < points.length; j += 1) {
      const a = points[i];
      const b = points[j];
      if (!a || !b) continue;
      const dist = Math.hypot(a.x - b.x, a.y - b.y);
      expect(dist).toBeGreaterThanOrEqual(18);
    }
  }
});

it("untangles crossing edges with barycenter vertical placement while preserving node DOM order", () => {
  boxOf(1000);
  render(
    <>
      {edgeMap({
        line: 1,
        headers: ["From", "Relationship", "Edge type", "To", "Evidence"],
        rows: [
          ["Root", "drives", "Documentary Fact", "Source Top", "S1"],
          ["Root", "drives", "Documentary Fact", "Source Bottom", "S2"],
          ["Source Bottom", "crosses if unbundled", "Documentary Fact", "Sink Two", "S3"],
          ["Source Top", "crosses if unbundled", "Documentary Fact", "Sink One", "S4"],
        ],
      })}
    </>,
  );

  const nodes = [...document.querySelectorAll<SVGGElement>("[data-map-node]")];
  expect(nodes.map((n) => n.getAttribute("data-map-node"))).toEqual([
    "Root",
    "Source Top",
    "Source Bottom",
    "Sink Two",
    "Sink One",
  ]);
  const yOf = (name: string) =>
    Number(
      nodes
        .find((n) => n.getAttribute("data-map-node") === name)
        ?.querySelector("foreignObject")
        ?.getAttribute("y"),
    );
  expect(yOf("Source Top")).toBeLessThan(yOf("Source Bottom"));
  expect(yOf("Sink One")).toBeLessThan(yOf("Sink Two"));
});

it("routes skip-column edges clear of intermediate node bounding boxes", () => {
  boxOf(1200);
  render(
    <>
      {edgeMap({
        line: 1,
        headers: ["From", "Relationship", "Edge type", "To", "Evidence"],
        rows: [
          ["Stage One", "drives", "Documentary Fact", "Stage Two", "S1"],
          ["Stage Two", "drives", "Documentary Fact", "Stage Three", "S2"],
          ["Stage One", "skips straight to", "Analyst Interpretation", "Stage Three", "S3"],
        ],
      })}
    </>,
  );

  const midRect = document
    .querySelector('[data-map-node="Stage Two"] foreignObject')
    ?.getBoundingClientRect();
  const midFo = document.querySelector('[data-map-node="Stage Two"] foreignObject');
  const mx = Number(midFo?.getAttribute("x"));
  const my = Number(midFo?.getAttribute("y"));
  const mw = Number(midFo?.getAttribute("width"));
  const mh = Number(midFo?.getAttribute("height"));
  expect(midRect).toBeTruthy();

  const skipEdge = document.querySelector<SVGGElement>('[data-map-edge="3"]');
  const circle = skipEdge?.querySelector("circle");
  const cx = Number(circle?.getAttribute("cx"));
  const cy = Number(circle?.getAttribute("cy"));
  // Badge center must never land inside Stage Two's rectangle!
  const insideMid = cx >= mx - 9 && cx <= mx + mw + 9 && cy >= my - 9 && cy <= my + mh + 9;
  expect(insideMid).toBe(false);
  // Skip path must arc above or below Stage Two's vertical center band, not pass straight at my + mh/2
  const d = skipEdge?.querySelector("path")?.getAttribute("d") ?? "";
  expect(d).not.toMatch(new RegExp(`C[^C]*,${String(my + mh / 2)} `));
});

it("draws scrollable full-spacing DAG when scrollWhenWide is enabled on narrow viewports", () => {
  boxOf(420);
  render(
    <>
      {edgeMap(
        {
          line: 1,
          headers: ["From", "Relationship", "Edge type", "To", "Evidence"],
          rows: [
            ["Col 1", "a", "Documentary Fact", "Col 2", "S1"],
            ["Col 2", "b", "Documentary Fact", "Col 3", "S2"],
            ["Col 3", "c", "Documentary Fact", "Col 4", "S3"],
          ],
        },
        { scrollWhenWide: true },
      )}
    </>,
  );

  const graph = screen.getByRole("img", { name: /Directed relationship graph/ });
  expect(Number(graph.getAttribute("width"))).toBeGreaterThan(420);
  expect(graph.closest(".overflow-x-auto")).not.toBeNull();
});

it("clears tall intermediate nodes cleanly at the skip-column cubic Bezier midpoint without SVG clipping", () => {
  boxOf(1200);
  const longMid =
    "Very tall intermediate transmission node with many words so box height exceeds standard height";
  render(
    <>
      {edgeMap({
        line: 1,
        headers: ["From", "Relationship", "Edge type", "To", "Evidence"],
        rows: [
          ["Source A", "step 1", "Documentary Fact", longMid, "S1"],
          [longMid, "step 2", "Documentary Fact", "Sink B", "S2"],
          ["Source A", "direct skip", "Analyst Interpretation", "Sink B", "S3"],
        ],
      })}
    </>,
  );

  const midFo = document.querySelector(`[data-map-node="${longMid}"] foreignObject`);
  const my = Number(midFo?.getAttribute("y"));
  const mh = Number(midFo?.getAttribute("height"));
  const skipEdge = document.querySelector<SVGGElement>('[data-map-edge="3"]');
  const d = skipEdge?.querySelector("path")?.getAttribute("d") ?? "";
  const match =
    /^M([\d.-]+),([\d.-]+) C([\d.-]+),([\d.-]+) ([\d.-]+),([\d.-]+) ([\d.-]+),([\d.-]+)$/.exec(d);
  expect(match).not.toBeNull();
  const y0 = Number(match?.[2]);
  const c1y = Number(match?.[4]);
  const c2y = Number(match?.[6]);
  const y1 = Number(match?.[8]);
  // Cubic midpoint at t = 0.5
  const midY = 0.125 * y0 + 0.375 * c1y + 0.375 * c2y + 0.125 * y1;
  // Must clear tall intermediate node completely (strictly above my or strictly below my + mh)
  expect(midY < my - 8 || midY > my + mh + 8).toBe(true);
  const svgHeight = Number(screen.getByRole("img").getAttribute("height"));
  expect(midY).toBeLessThan(svgHeight - 10);
});
