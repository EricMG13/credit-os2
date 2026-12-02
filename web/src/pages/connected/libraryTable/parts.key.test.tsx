import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { libraryColumns } from "./columns";
import type { LibraryCellRender } from "./columns";
import type { FigureCell, LibraryDisplayRow, LibraryTableRow } from "./model";
import { GroupHeader, RunsPart } from "./parts";

const tableRow = (over: Partial<LibraryTableRow> = {}): LibraryTableRow => ({
  id: "issuer-001",
  issuer: "Issuer 001",
  sectorL1: "Technology",
  sectorL2: null,
  pathway: "Full credit assessment",
  period: "FY24",
  state: "Delivered",
  asOf: "2025-03-31",
  totalLev: null,
  securedLev: null, // O-18 revised 2026-12-02
  netLev: null,
  intCover: null,
  rating: null,
  nextEvent: null,
  runs: [],
  ...over,
});

const issuerDisplay = (row: LibraryTableRow): LibraryDisplayRow => ({
  kind: "issuer",
  id: `issuer:${row.id}`,
  row,
  expanded: false,
});

function makeRender() {
  const delta = vi.fn<LibraryCellRender["delta"]>(() => <span>delta badge</span>);
  const render: LibraryCellRender = {
    delta,
    state: () => <span>state chip</span>,
    expand: () => <button type="button">expand</button>,
    open: () => <a href="/open">Open link</a>,
  };
  return { render, delta };
}

function columnOf(render: LibraryCellRender, key: string) {
  const found = libraryColumns(render).find((c) => c.key === key);
  if (!found) throw new Error(`column ${key} missing`);
  return found;
}

describe("S5 key 3: library parts and columns", () => {
  it("1: GroupHeader is a toggle button with its count and aria-expanded", () => {
    const onToggle = vi.fn();
    render(<GroupHeader l1="Technology" count={120} collapsed onToggle={onToggle} />);
    const button = screen.getByRole("button");
    expect(button.textContent).toBe("Technology (120)");
    expect(button).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(button);
    expect(onToggle).toHaveBeenCalledTimes(1);
  });

  it("2: eleven columns in order, sortable except Open, numeric only for the figures", () => {
    // O-18 revised 2026-12-02
    const columns = libraryColumns(makeRender().render);
    expect(columns.map((c) => c.header)).toEqual([
      "Issuer",
      "Sector L1",
      "Sector L2",
      "Report",
      "Total lev",
      "Secured lev", // O-18 revised 2026-12-02
      "Net lev",
      "Int cover",
      "Rating",
      "Next event",
      "Open",
    ]);
    expect(columns.map((c) => c.key)).toEqual([
      "issuer",
      "sectorL1",
      "sectorL2",
      "report",
      "totalLev",
      "securedLev", // O-18 revised 2026-12-02
      "netLev",
      "intCover",
      "rating",
      "nextEvent",
      "open",
    ]);
    expect(columns.map((c) => c.header)).not.toContain("Senior lev");
    expect(columns.map((c) => c.header)).not.toContain("Liquidity");
    expect(columns.filter((c) => c.sortable !== true).map((c) => c.header)).toEqual(["Open"]);
    expect(columns.filter((c) => c.numeric === true).map((c) => c.header)).toEqual([
      "Total lev",
      "Secured lev", // O-18 revised 2026-12-02
      "Net lev",
      "Int cover",
    ]);
  });

  it("3: the net lev cell shows the figure and calls the delta once; missing figures and group rows give null", () => {
    const { render: cells, delta } = makeRender();
    const netLev: FigureCell = {
      key: "net_leverage",
      value: "2.25",
      unit: "x",
      period: "FY24",
      prior: { value: "3.00", period: "FY23" },
      change: "-0.75",
    };
    const column = columnOf(cells, "netLev");
    const view = render(<>{column.cell(issuerDisplay(tableRow({ netLev })))}</>);
    expect(view.container.textContent).toContain("2.25x");
    expect(delta).toHaveBeenCalledTimes(1);
    expect(delta.mock.calls[0]?.[0]).toBe(netLev);
    expect(column.cell(issuerDisplay(tableRow({ netLev: null })))).toBeNull();
    const group: LibraryDisplayRow = {
      kind: "group",
      id: "group:Technology",
      l1: "Technology",
      count: 120,
      collapsed: false,
    };
    for (const each of libraryColumns(cells)) expect(each.cell(group)).toBeNull();
  });

  it("4: RunsPart links each run to its Changes and Deliverables", () => {
    render(
      <RunsPart
        runs={[
          {
            id: "r1",
            label: "Full credit assessment · FY24",
            changesHref: "/c",
            deliverablesHref: "/d",
          },
        ]}
      />,
    );
    expect(screen.getByRole("link", { name: "Changes" })).toHaveAttribute("href", "/c");
    expect(screen.getByRole("link", { name: "Deliverables" })).toHaveAttribute("href", "/d");
  });

  it("5: the next event cell shows the case date and its label", () => {
    const column = columnOf(makeRender().render, "nextEvent");
    const nextEvent = { date: "2025-03-31", label: "Synthetic note" };
    const view = render(<>{column.cell(issuerDisplay(tableRow({ nextEvent })))}</>);
    expect(view.container.textContent).toContain("31 March 2025");
    expect(view.container.textContent).toContain("Synthetic note");
  });
});
