import { fireEvent, render, screen, within } from "@testing-library/react";
import { ParallelCoordinates } from "./ParallelCoordinates";
import { parallelCoordinatesModel } from "./parallelCoordinatesModel";
import type { ParallelAxis, ParallelLine } from "./parallelCoordinatesModel";

const AXES: ParallelAxis[] = [
  { key: "netLev", label: "Net lev", unit: "x" },
  { key: "cover", label: "Cover", unit: "x" },
  { key: "totalLev", label: "Total lev", unit: "x" },
  { key: "dm3y", label: "3Y DM", unit: "bps" },
];

const A: ParallelLine = {
  id: "a",
  label: "Alpha",
  values: { netLev: "2.25", cover: null, totalLev: "2.80", dm3y: "400" },
};
const B: ParallelLine = {
  id: "b",
  label: "Bravo",
  values: { netLev: "4.00", cover: null, totalLev: "5.10", dm3y: "300" },
};
const C: ParallelLine = {
  id: "c",
  label: "Charlie",
  values: { netLev: "3.00", cover: null, totalLev: "#N/A N/A", dm3y: "500" },
};

const NAME =
  "3 issuers across 3 measures: Net lev, Total lev, 3Y DM. The table view lists every figure.";
const NEVER_DRAWN = [
  "score",
  "weight",
  "cheap",
  "rich",
  "attractive",
  "improving",
  "deteriorating",
  "recommendation",
  "warm",
  "hot",
];

function lineById(model: ReturnType<typeof parallelCoordinatesModel>, id: string) {
  const line = model.lines.find((l) => l.id === id);
  expect(line).toBeDefined();
  return line;
}

describe("ParallelCoordinates answer key", () => {
  it("1. drops an axis with no plotted value and carries no end figure", () => {
    const model = parallelCoordinatesModel(AXES, [A, B, C]);
    expect(model.axes.map((a) => a.key)).toEqual(["netLev", "totalLev", "dm3y"]);
    for (const axis of model.axes) {
      expect(Object.keys(axis).sort()).toEqual(["key", "label"]);
    }
  });

  it("2. scales each axis between its lowest and highest plotted value, splitting at a gap", () => {
    const model = parallelCoordinatesModel(AXES, [A, B, C]);
    expect(lineById(model, "a")?.segments).toEqual([
      [
        { axis: 0, t: 0 },
        { axis: 1, t: 0 },
        { axis: 2, t: 0.5 },
      ],
    ]);
    expect(lineById(model, "b")?.segments).toEqual([
      [
        { axis: 0, t: 1 },
        { axis: 1, t: 1 },
        { axis: 2, t: 0 },
      ],
    ]);
    const c = lineById(model, "c")?.segments;
    expect(c).toHaveLength(2);
    expect(c?.[0]).toHaveLength(1);
    expect(c?.[0]?.[0]?.axis).toBe(0);
    expect(c?.[0]?.[0]?.t).toBeCloseTo(0.428571, 6);
    expect(c?.[1]).toEqual([{ axis: 2, t: 1 }]);
  });

  it("3. the dropped axis does not split a line: one run over axes 0, 1, 2", () => {
    const model = parallelCoordinatesModel(AXES, [A, B, C]);
    for (const id of ["a", "b"]) {
      const segments = lineById(model, id)?.segments ?? [];
      expect(segments).toHaveLength(1);
      expect(segments[0]?.map((p) => p.axis)).toEqual([0, 1, 2]);
    }
  });

  it("3a. fewer than two kept axes, or nothing supplied, draws nothing", () => {
    const one = render(
      <ParallelCoordinates
        title="Leverage"
        axes={[AXES[0], AXES[1]] as ParallelAxis[]}
        lines={[A, B, C]}
      />,
    );
    expect(one.container).toBeEmptyDOMElement();
    one.unmount();

    const blank = (line: ParallelLine): ParallelLine => ({
      ...line,
      values: { netLev: null, cover: "-", totalLev: "#N/A N/A", dm3y: "" },
    });
    const none = render(
      <ParallelCoordinates title="Leverage" axes={AXES} lines={[A, B, C].map(blank)} />,
    );
    expect(none.container).toBeEmptyDOMElement();
  });

  it("4. equal values on an axis plot at the middle", () => {
    const same = (line: ParallelLine): ParallelLine => ({
      ...line,
      values: { ...line.values, netLev: "3.00" },
    });
    const model = parallelCoordinatesModel(
      [AXES[0], AXES[3]] as ParallelAxis[],
      [A, B, C].map(same),
    );
    for (const line of model.lines) {
      const first = line.segments[0]?.[0];
      expect(first?.axis).toBe(0);
      expect(first?.t).toBe(0.5);
    }
  });

  it("5. fewer than three lines draw only the table", () => {
    const { container } = render(
      <ParallelCoordinates title="Leverage" axes={AXES} lines={[A, B]} />,
    );
    expect(container.querySelector("svg[role='img']")).toBeNull();
    expect(screen.queryByRole("button", { name: "Figure" })).not.toBeInTheDocument();
    const table = screen.getByRole("table");
    expect(within(table).getAllByRole("row")).toHaveLength(3);
  });

  it("6. three lines draw a named figure with one path each; the table lists every figure", () => {
    const { container } = render(
      <ParallelCoordinates title="Leverage" axes={AXES} lines={[A, B, C]} />,
    );
    const figures = container.querySelectorAll("svg[role='img']");
    expect(figures).toHaveLength(1);
    expect(screen.getByRole("img", { name: NAME })).toBeInTheDocument();
    expect(container.querySelectorAll("path[data-issuer]")).toHaveLength(3);

    fireEvent.click(screen.getByRole("button", { name: "Table" }));
    const table = screen.getByRole("table");
    expect(
      within(table)
        .getAllByRole("columnheader")
        .map((h) => h.textContent),
    ).toEqual(["Issuer", "Net lev", "Total lev", "3Y DM"]);
    const rows = within(table).getAllByRole("row");
    const charlie = rows.find(
      (r) => within(r).queryByRole("rowheader", { name: "Charlie" }) !== null,
    );
    expect(charlie).toBeDefined();
    if (!charlie) return;
    expect(within(charlie).getAllByRole("cell")[1]).toHaveTextContent(/^–$/);
  });

  it("7. draws none of the never-drawn words, on either side", () => {
    const { container } = render(
      <ParallelCoordinates title="Leverage" axes={AXES} lines={[A, B, C]} />,
    );
    const figure = screen.getByRole("img");
    const named = [
      figure.getAttribute("aria-label") ?? "",
      (figure.getAttribute("aria-labelledby") ?? "")
        .split(" ")
        .map((id) => document.getElementById(id)?.textContent ?? "")
        .join(" "),
    ].join(" ");
    expect(named.trim()).not.toBe("");
    const figureText = `${container.textContent} ${named}`;
    fireEvent.click(screen.getByRole("button", { name: "Table" }));
    const tableText = container.textContent;
    for (const word of NEVER_DRAWN) {
      const whole = new RegExp(`\\b${word}\\b`, "i");
      expect(figureText).not.toMatch(whole);
      expect(tableText).not.toMatch(whole);
    }
  });
});
