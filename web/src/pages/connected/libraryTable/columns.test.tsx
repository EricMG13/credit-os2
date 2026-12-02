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

  it("marks each desk value stale on a last good read, and a missing one not at all", () => {
    const { columns } = setup();
    const stale = issuerRow({ ...full, stale: true, sectorL2: null });
    expect(text(columns.find((c) => c.key === "sectorL1")?.cell(stale))).toBe("Technologystale");
    expect(text(columns.find((c) => c.key === "rating")?.cell(stale))).toBe("BB+stale");
    expect(columns.find((c) => c.key === "sectorL2")?.cell(stale)).toBeNull();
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
});

describe("Next event qualifiers", () => {
  const WITHIN = "Timing falls within the recorded period; the exact date is unresolved.";
  const UNPLACED =
    "Some dated rows in this report could not be placed on the Calendar, so an earlier date may exist.";
  const nextCell = (nextEvent: NonNullable<LibraryTableRow["nextEvent"]>) =>
    render(
      <>
        {
          setup()
            .columns.find((c) => c.key === "nextEvent")
            ?.cell(issuerRow({ ...full, nextEvent })) as never
        }
      </>,
    );

  it("draws the recorded-period qualifier beside a quarter-dated event, in near-black small text", () => {
    const view = nextCell({
      date: "2026-03-31",
      label: "Quarter-end test",
      withinRecordedPeriod: true,
    });
    expect(view.getByText(WITHIN)).toHaveClass("text-text-small-strong");
    expect(view.queryByText(UNPLACED)).toBeNull();
  });

  it("draws the unplaced qualifier beside the event it does find", () => {
    const view = nextCell({ date: "2029-06-30", label: "Notes due", unplaced: true });
    expect(view.getByText(UNPLACED)).toHaveClass("text-text-small-strong");
    expect(view.queryByText(WITHIN)).toBeNull();
  });

  it("draws no qualifier when neither flag is set", () => {
    const view = nextCell({ date: "2026-09-15", label: "Notes call date" });
    expect(view.queryByText(/exact date is unresolved/)).toBeNull();
    expect(view.queryByText(/earlier date may exist/)).toBeNull();
  });
});
