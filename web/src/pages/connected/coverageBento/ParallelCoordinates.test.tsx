import { fireEvent, render, screen } from "@testing-library/react";
import { ParallelCoordinates, type ParallelCoordinatesProps } from "./ParallelCoordinates";
import {
  parallelCoordinatesModel,
  type ParallelAxis,
  type ParallelLine,
  type PlottedAxis,
  type PlottedLine,
} from "./parallelCoordinatesModel";

const AXES: ParallelAxis[] = [
  { key: "a", label: "Alpha axis", unit: "x" },
  { key: "dead", label: "Dead axis" },
  { key: "b", label: "Beta axis", unit: "bps" },
];
const line = (id: string, a: string | null, b: string | null): ParallelLine => ({
  id,
  label: id.toUpperCase(),
  values: { a, b, dead: null },
});

describe("ParallelCoordinates", () => {
  it("exports the model shapes", () => {
    const axes: PlottedAxis[] = parallelCoordinatesModel(AXES, [line("x", "1", "2")]).axes;
    const lines: PlottedLine[] = parallelCoordinatesModel(AXES, [line("x", "1", "2")]).lines;
    expect(axes.map((a) => a.key)).toEqual(["a", "b"]);
    expect(lines[0]?.segments).toHaveLength(1);
  });

  it("keeps a line with no plotted point as a table row without a path", () => {
    const props: ParallelCoordinatesProps = {
      title: "T",
      axes: AXES,
      lines: [line("x", "1", "5"), line("y", "2", "6"), line("z", null, "#N/A N/A")],
    };
    const lines = [...props.lines.slice(0, 2), { ...line("z", null, null) }];
    const { container } = render(<ParallelCoordinates {...props} lines={lines} />);
    expect(container.querySelectorAll("path[data-issuer]")).toHaveLength(2);
    expect(container.querySelector("path[data-issuer='z']")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Table" }));
    expect(screen.getByRole("rowheader", { name: "Z" })).toBeInTheDocument();
  });

  it("names and heads the table with the kept axes only", () => {
    render(
      <ParallelCoordinates
        title="T"
        axes={AXES}
        lines={[line("x", "1", "5"), line("y", "2", "6"), line("z", "3", "7")]}
      />,
    );
    expect(screen.getByRole("img")).toHaveAccessibleName(
      "3 issuers across 2 measures: Alpha axis, Beta axis. The table view lists every figure.",
    );
    fireEvent.click(screen.getByRole("button", { name: "Table" }));
    expect(screen.getAllByRole("columnheader").map((h) => h.textContent)).toEqual([
      "Issuer",
      "Alpha axis",
      "Beta axis",
    ]);
  });

  it("strokes the selected path with the chart-1 variable and the rest with chart-other", () => {
    const { container } = render(
      <ParallelCoordinates
        title="T"
        axes={AXES}
        selectedId="y"
        lines={[line("x", "1", "5"), line("y", "2", "6"), line("z", "3", "7")]}
      />,
    );
    expect(container.querySelector("path[data-issuer='y']")).toHaveAttribute(
      "stroke",
      "var(--color-chart-1)",
    );
    expect(container.querySelector("path[data-issuer='x']")).toHaveAttribute(
      "stroke",
      "var(--color-chart-other)",
    );
  });

  it("draws a lone point as a dot path and never plots a gap as zero", () => {
    const model = parallelCoordinatesModel([AXES[0], AXES[2]] as ParallelAxis[], [
      line("x", "1", null),
      line("y", "3", "4"),
    ]);
    expect(model.lines[0]?.segments).toEqual([[{ axis: 0, t: 0 }]]);
    const { container } = render(
      <ParallelCoordinates
        title="T"
        axes={AXES}
        lines={[line("x", "1", null), line("y", "3", "4"), line("z", "2", "6")]}
      />,
    );
    expect(container.querySelector("path[data-issuer='x']")?.getAttribute("d")).toMatch(
      /^M\S+ \S+ L\S+ \S+$/,
    );
  });
});
