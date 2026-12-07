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
  securedLev: fig("3.50"),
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

describe("issuer name link", () => {
  const issuerCellText = (folder: string | null) => {
    const delta = vi.fn<LibraryCellRender["delta"]>(() => <i>D</i>);
    const state = vi.fn<LibraryCellRender["state"]>(() => <i>S</i>);
    const expand = vi.fn<LibraryCellRender["expand"]>(() => <i>E</i>);
    const open = vi.fn<LibraryCellRender["open"]>(() => <i>O</i>);
    const columns = libraryColumns({ delta, state, expand, open, reportFolder: () => folder });
    const issuer = columns.find((c) => c.key === "issuer");
    if (!issuer) throw new Error("no issuer column");
    return render(<>{issuer.cell(issuerRow(full)) as never}</>).container;
  };

  it("AK-X1: a folder makes the name a link to its report", () => {
    const link = issuerCellText("northbridge-2026-11-30-full").querySelector("a");
    expect(link?.getAttribute("href")).toBe("/report/northbridge-2026-11-30-full");
    expect(link?.textContent).toBe("Acme");
  });

  it("AK-X2: no folder is text with No report yet", () => {
    const cell = issuerCellText(null);
    expect(cell.querySelector("a")).toBeNull();
    expect(cell.textContent).toBe("EAcmeNo report yet");
  });

  it("AK-X7: the folder .. draws no link", () => {
    expect(issuerCellText("..").querySelector("a")).toBeNull();
    expect(issuerCellText(".").querySelector("a")).toBeNull();
  });
});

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
      securedLev: "3.50x",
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

  it("draws the Report cell without an empty period", () => {
    const { columns } = setup();
    const report = columns.find((c) => c.key === "report");
    const out = text(report?.cell(issuerRow({ ...full, period: "" })));
    expect(out).toBe("Full credit assessmentS");
  });

  it("returns null for missing values and for runs rows", () => {
    const { columns } = setup();
    const bare = issuerRow({
      ...full,
      sectorL2: null,
      totalLev: null,
      securedLev: null,
      netLev: null,
      intCover: null,
      rating: null,
      nextEvent: null,
    });
    for (const key of [
      "sectorL2",
      "totalLev",
      "securedLev",
      "netLev",
      "intCover",
      "rating",
      "nextEvent",
    ]) {
      expect(columns.find((c) => c.key === key)?.cell(bare)).toBeNull();
    }
    const runs: LibraryDisplayRow = { kind: "runs", id: "runs:i1", row: full, runs: [] };
    for (const c of columns) expect(c.cell(runs)).toBeNull();
  });

  it("draws the Secured lev cell with a delta only when change and prior exist", () => {
    const { columns, delta } = setup();
    const col = columns.find((c) => c.key === "securedLev");
    expect(col?.header).toBe("Secured lev");
    expect(col?.numeric).toBe(true);
    expect(col?.sortable).toBe(true);
    expect(text(col?.cell(issuerRow(full)))).toBe("3.50x");
    expect(delta).not.toHaveBeenCalled();
    const withDelta = fig("3.50", { prior: { value: "4.00", period: "FY23" }, change: "-0.50" });
    expect(text(col?.cell(issuerRow({ ...full, securedLev: withDelta })))).toBe("3.50xD");
    expect(delta).toHaveBeenCalledTimes(1);
    const unreadable = issuerRow({ ...full, securedLev: fig("n.a.") });
    expect(col?.cell(unreadable)).toBeNull();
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

  it("pins the Issuer column and no other (L3)", () => {
    expect(
      setup()
        .columns.filter((c) => c.pinned === true)
        .map((c) => c.key),
    ).toEqual(["issuer"]);
  });

  it("draws the stated gap in the cell of a missing value, and nothing for a missing value without one", () => {
    const gap = vi.fn<NonNullable<LibraryCellRender["gap"]>>(() => <i>G</i>);
    const columns = libraryColumns({
      delta: () => null,
      state: () => null,
      expand: () => null,
      open: () => null,
      gap,
    });
    const row = issuerRow({
      ...full,
      securedLev: null,
      gaps: [{ field: "securedLev", reason: "Not supplied" }],
    });
    expect(text(columns.find((c) => c.key === "securedLev")?.cell(row))).toBe("G");
    expect(gap).toHaveBeenCalledWith(
      expect.objectContaining({ id: "i1" }),
      "securedLev",
      "Not supplied",
    );
    expect(
      columns.find((c) => c.key === "totalLev")?.cell(issuerRow({ ...full, totalLev: null })),
    ).toBeNull();
  });

  it("draws the figure's trace control inside its cell when the caller supplies one", () => {
    const trace = vi.fn<NonNullable<LibraryCellRender["trace"]>>(() => <i>T</i>);
    const columns = libraryColumns({
      delta: () => null,
      state: () => null,
      expand: () => null,
      open: () => null,
      trace,
    });
    expect(text(columns.find((c) => c.key === "intCover")?.cell(issuerRow(full)))).toBe("6.00xT");
    expect(trace).toHaveBeenCalledWith(full.intCover, full);
  });

  it("draws the stale mark after a desk-read value only when the row is stale", () => {
    const { columns } = setup();
    const cell = columns.find((c) => c.key === "sectorL1")?.cell;
    const stale = render(<>{cell?.(issuerRow({ ...full, stale: true })) as never}</>).container;
    expect(stale.textContent).toContain("Technology");
    const marks = stale.querySelectorAll('[title="Last good read of the RV book"]');
    expect(marks).toHaveLength(1);
    expect(marks[0]?.textContent).toContain("stale");
    const fresh = render(<>{cell?.(issuerRow({ ...full, stale: false })) as never}</>).container;
    expect(fresh.querySelectorAll('[title="Last good read of the RV book"]')).toHaveLength(0);
  });

  it("draws no stale mark where the value is missing", () => {
    const gap = vi.fn<NonNullable<LibraryCellRender["gap"]>>(() => <span>gap</span>);
    const columns = libraryColumns({
      delta: () => null,
      state: () => null,
      expand: () => null,
      open: () => null,
      gap,
    });
    const cell = columns.find((c) => c.key === "sectorL2")?.cell;
    const row = {
      ...full,
      sectorL2: null,
      stale: true,
      gaps: [{ field: "sectorL2", reason: "no RV book row" }],
    };
    const { container } = render(<>{cell?.(issuerRow(row)) as never}</>);
    expect(container.textContent).toBe("gap");
    expect(container.querySelectorAll('[title="Last good read of the RV book"]')).toHaveLength(0);
  });
});
