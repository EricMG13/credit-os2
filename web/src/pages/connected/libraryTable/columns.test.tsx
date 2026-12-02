import { render } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { libraryColumns } from "./columns";
import type { LibraryCellRender } from "./columns";
import type { FigureCell, LibraryDisplayRow, LibraryTableRow } from "./model";

const fig = (value: string, extra: Partial<FigureCell> = {}): FigureCell => ({
  key: "k",
  value,
  unit: "x",
  period: "FY24",
  ...extra,
});

const full: LibraryTableRow = {
  id: "i1",
  issuer: "Acme",
  sectorL1: "Technology",
  sectorL2: "Software",
  pathway: "Full credit assessment",
  period: "FY24",
  state: "Delivered",
  asOf: "2025-03-31",
  totalLev: fig("4.10"),
  netLev: fig("2.25", { prior: { value: "3.00", period: "FY23" }, change: "-0.75" }),
  intCover: fig("6.00"),
  rating: "BB+",
  nextEvent: { date: "2025-03-31", label: "Call" },
  runs: [],
};

function setup() {
  const delta = vi.fn<LibraryCellRender["delta"]>(() => <i>D</i>);
  const state = vi.fn<LibraryCellRender["state"]>(() => <i>S</i>);
  const expand = vi.fn<LibraryCellRender["expand"]>(() => <i>E</i>);
  const open = vi.fn<LibraryCellRender["open"]>(() => <i>O</i>);
  return { columns: libraryColumns({ delta, state, expand, open }), delta, state, expand, open };
}

const issuerRow = (row: LibraryTableRow): LibraryDisplayRow => ({
  kind: "issuer",
  id: `issuer:${row.id}`,
  row,
  expanded: false,
});

const text = (node: unknown) => render(<>{node as never}</>).container.textContent;

describe("libraryColumns cells", () => {
  it("draws every column of a full issuer row", () => {
    const { columns, delta, state, expand, open } = setup();
    const display = issuerRow(full);
    const out = Object.fromEntries(columns.map((c) => [c.key, text(c.cell(display))]));
    expect(out).toEqual({
      issuer: "EAcme",
      sectorL1: "Technology",
      sectorL2: "Software",
      report: "Full credit assessment · FY24S",
      totalLev: "4.10x",
      netLev: "2.25xD",
      intCover: "6.00x",
      rating: "BB+",
      nextEvent: "31 March 2025Call",
      open: "O",
    });
    expect(delta).toHaveBeenCalledTimes(1);
    expect(state).toHaveBeenCalledWith(full);
    expect(expand).toHaveBeenCalledWith(display);
    expect(open).toHaveBeenCalledWith(full);
  });

  it("returns null for missing values and for runs rows", () => {
    const { columns } = setup();
    const bare = issuerRow({
      ...full,
      sectorL2: null,
      totalLev: null,
      netLev: null,
      intCover: null,
      rating: null,
      nextEvent: null,
    });
    for (const key of ["sectorL2", "totalLev", "netLev", "intCover", "rating", "nextEvent"]) {
      expect(columns.find((c) => c.key === key)?.cell(bare)).toBeNull();
    }
    const runs: LibraryDisplayRow = { kind: "runs", id: "runs:i1", row: full, runs: [] };
    for (const c of columns) expect(c.cell(runs)).toBeNull();
  });

  it("calls no delta without a prior and change", () => {
    const { columns, delta } = setup();
    text(columns.find((c) => c.key === "totalLev")?.cell(issuerRow(full)));
    expect(delta).not.toHaveBeenCalled();
  });

  it("treats an unreadable figure as missing and draws no delta", () => {
    const { columns, delta } = setup();
    const unreadable = fig("n.a.", { prior: { value: "3.00", period: "FY23" }, change: "-0.75" });
    const cell = columns
      .find((c) => c.key === "netLev")
      ?.cell(issuerRow({ ...full, netLev: unreadable }));
    expect(cell).toBeNull();
    expect(delta).not.toHaveBeenCalled();
  });

  it("leaves the Issuer column unpinned", () => {
    expect(setup().columns.some((c) => c.pinned === true)).toBe(false);
  });
});
