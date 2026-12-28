import { fireEvent, render, screen } from "@testing-library/react";
import { expect, it } from "vitest";
import type { OutputEntry } from "../publishedReport";
import type { buildReportView } from "../reportView";
import { RunCharts } from "./RunCharts";

type View = ReturnType<typeof buildReportView>;

const entry = (cell: string): OutputEntry => ({
  selected: true,
  output: {
    id: "debt",
    sha256: "d".repeat(64),
    module: "CP-1",
    label: "",
    href: "",
    state: { established: true, declared: null },
    summary: null,
    charts: [{ title: "Debt maturities", table: 21, columns: [1], unit: "US$m" }],
  },
  sections: [
    {
      heading: "Chart data: debt maturities",
      level: 3,
      line: 20,
      blocks: [
        {
          type: "table",
          line: 21,
          headers: ["Period", "Debt"],
          rows: [{ line: 23, cells: ["FY2027", cell] }],
        },
      ],
    },
  ],
});

const viewOf = (output: OutputEntry): View => ({
  catalogue: undefined,
  lead: undefined,
  entries: [output],
  models: [],
  modules: [{ id: "CP-1", name: "Financial foundation", state: "Delivered", outputs: [output] }],
});

it.each(["Not supplied: x", "Not calculable: x", "Not applicable: x"])(
  "REPORTS-Q-023: %j gets the hatched gap style",
  (cell) => {
    render(<RunCharts view={viewOf(entry(cell))} folder="current" />);
    fireEvent.click(screen.getByRole("button", { name: "Table for Debt maturities" }));
    expect(screen.getByText(cell).className).toContain("gap-hatch");
  },
);
