import type { ReactNode } from "react";
import { render } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { libraryColumns, type LibraryCellRender, type LibraryView } from "./columns";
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

function setup(view: LibraryView = "metrics") {
  const delta = vi.fn<LibraryCellRender["delta"]>(() => <i>D</i>);
  const state = vi.fn<LibraryCellRender["state"]>(() => <i>S</i>);
  const expand = vi.fn<LibraryCellRender["expand"]>(() => <i>E</i>);
  return { columns: libraryColumns({ delta, state, expand }, view), delta, state, expand };
}

const issuerRow = (row: LibraryTableRow): LibraryDisplayRow => ({
  kind: "issuer",
  id: `issuer:${row.id}`,
  row,
  expanded: false,
});

const text = (node: unknown) => render(<>{node as never}</>).container.textContent;

describe("issuer mark slot", () => {
  const slotOf = (mark: ReactNode) => {
    const delta = vi.fn<LibraryCellRender["delta"]>(() => <i>D</i>);
    const state = vi.fn<LibraryCellRender["state"]>(() => <i>S</i>);
    const expand = vi.fn<LibraryCellRender["expand"]>(() => <i>E</i>);
    const columns = libraryColumns({
      delta,
      state,
      expand,
      drawnFolder: () => "f",
      mark: () => mark,
    });
    const issuer = columns.find((c) => c.key === "issuer");
    if (!issuer) throw new Error("no issuer column");
    const slot = render(<>{issuer.cell(issuerRow(full)) as never}</>).container.querySelector(
      "[data-mark-slot]",
    );
    if (!slot) throw new Error("no mark slot");
    return slot;
  };

  it("reserves the same fixed-width slot whether or not a mark is drawn", () => {
    const empty = slotOf(null);
    const drawn = slotOf(<b data-testid="m">AB +2</b>);
    expect(empty.className).toBe(drawn.className);
    expect(empty.className).toMatch(/(^|\s)w-\d+(\s|$)/u);
    expect(empty.className).toContain("shrink-0");
    expect(empty.textContent).toBe("");
    expect(drawn.textContent).toBe("AB +2");
  });
});

describe("issuer name link", () => {
  const issuerCellText = (folder: string | null) => {
    const delta = vi.fn<LibraryCellRender["delta"]>(() => <i>D</i>);
    const state = vi.fn<LibraryCellRender["state"]>(() => <i>S</i>);
    const expand = vi.fn<LibraryCellRender["expand"]>(() => <i>E</i>);
    const columns = libraryColumns({ delta, state, expand, reportFolder: () => folder });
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
    expect(cell.textContent).toBe("EAcme No report yet");
  });

  it("AK-X7: the folder .. draws no link", () => {
    expect(issuerCellText("..").querySelector("a")).toBeNull();
    expect(issuerCellText(".").querySelector("a")).toBeNull();
  });
});

describe("libraryColumns cells", () => {
  it("draws every column of a full issuer row in metrics and status views", () => {
    const { columns, delta, expand } = setup("metrics");
    const display = issuerRow(full);
    expect(Object.fromEntries(columns.map((c) => [c.key, text(c.cell(display))]))).toEqual({
      issuer: "EAcme",
      totalLev: "4.10x",
      securedLev: "3.50x",
      netLev: "2.25xD",
      intCover: "6.00x",
      rating: "BB+",
    });
    expect(delta).toHaveBeenCalledTimes(1);
    expect(expand).toHaveBeenCalledWith(display);
    const status = setup("status");
    expect(Object.fromEntries(status.columns.map((c) => [c.key, text(c.cell(display))]))).toEqual({
      issuer: "EAcme",
      report: "Full credit assessment · FY24S",
      rating: "BB+",
      nextEvent: "31 March 2025Call",
    });
    expect(status.state).toHaveBeenCalledWith(full);
  });

  it("draws the Latest run cell without an empty period", () => {
    const { columns } = setup("status");
    const report = columns.find((c) => c.key === "report");
    const out = text(report?.cell(issuerRow({ ...full, period: "" })));
    expect(out).toBe("Full credit assessmentS");
  });

  it("returns null for missing values and for runs rows", () => {
    const { columns } = setup();
    const status = setup("status").columns;
    const bare = issuerRow({
      ...full,
      totalLev: null,
      securedLev: null,
      netLev: null,
      intCover: null,
      rating: null,
      nextEvent: null,
    });
    for (const key of ["totalLev", "securedLev", "netLev", "intCover", "rating"]) {
      expect(columns.find((c) => c.key === key)?.cell(bare)).toBeNull();
    }
    expect(status.find((c) => c.key === "nextEvent")?.cell(bare)).toBeNull();
    const runs: LibraryDisplayRow = { kind: "runs", id: "runs:i1", row: full, runs: [] };
    for (const c of [...columns, ...status]) expect(c.cell(runs)).toBeNull();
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

  it("renders a figure cell cleanly without a per-cell trace control", () => {
    const columns = libraryColumns({
      delta: () => null,
      state: () => null,
      expand: () => null,
    });
    expect(text(columns.find((c) => c.key === "intCover")?.cell(issuerRow(full)))).toBe("6.00x");
  });

  it("draws the stale mark after Rating only when the row is stale", () => {
    const { columns } = setup();
    const cell = columns.find((c) => c.key === "rating")?.cell;
    const stale = render(<>{cell?.(issuerRow({ ...full, stale: true })) as never}</>).container;
    expect(stale.textContent).toContain("BB+");
    const marks = stale.querySelectorAll('[title="Last good read of the RV book"]');
    expect(marks).toHaveLength(1);
    expect(marks[0]?.textContent).toContain("stale");
    const fresh = render(<>{cell?.(issuerRow({ ...full, stale: false })) as never}</>).container;
    expect(fresh.querySelectorAll('[title="Last good read of the RV book"]')).toHaveLength(0);
  });

  it("draws no stale mark where Rating is missing", () => {
    const gap = vi.fn<NonNullable<LibraryCellRender["gap"]>>(() => <span>gap</span>);
    const columns = libraryColumns({
      delta: () => null,
      state: () => null,
      expand: () => null,
      gap,
    });
    const cell = columns.find((c) => c.key === "rating")?.cell;
    const row = {
      ...full,
      rating: null,
      stale: true,
      gaps: [{ field: "rating", reason: "no RV book row" }],
    };
    const { container } = render(<>{cell?.(issuerRow(row)) as never}</>);
    expect(container.textContent).toBe("gap");
    expect(container.querySelectorAll('[title="Last good read of the RV book"]')).toHaveLength(0);
  });

  it("never renders a duplicate state badge across issuer and report columns (B01-F08)", () => {
    const partial = { ...full, state: "Partial" };
    const metrics = setup("metrics");
    const status = setup("status");
    const display = issuerRow(partial);
    expect(metrics.columns.map((c) => text(c.cell(display))).join("|")).toContain("S");
    expect(metrics.state).toHaveBeenCalledTimes(1);
    expect(status.columns.map((c) => text(c.cell(display))).join("|")).toContain("S");
    expect(status.state).toHaveBeenCalledTimes(1);
  });
});
