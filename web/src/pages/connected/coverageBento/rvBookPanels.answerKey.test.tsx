// Re-keyed at S6-C5b (phase-c-plan.md 3.6, 3.11, 6.2; S6-Q6; C3-Q6): the two RV cards take the
// reply's blocks (`RvBlock` of coverage/rvReply, 3.3) and draw them through `DataTable`.
// The Phase A items 1-8 keyed `indexStatisticsTable` and `sectorAveragesTable` over strings; both
// the string rule (a lone dash, `#...`) and the bucket sort / duplicate-bucket throw are superseded
// by tokens and by "rows are in the block's own order, nothing is sorted on load" (3.6, 3.11), so
// they are replaced here by keys on the components. The implementer does not edit this file.
// Every expected string is worked by hand through displayNumber(text, unit, "table")
// (web/src/utils/displayNumber.ts:36-54) from the CSV cell the fixture block copies:
//   tests/fixtures/market-data/index-statistics.csv:2-5, telecoms-ratings-average.csv:2-10.
// Units are RV_UNITS (3.3): "YTM"/"Mid YTM" are %, "3Y DM"/"Mid 3Y DM" are bps; % keeps one place and bps
// none (displayNumber.ts:13-18), a negative is in parentheses (S6-Q28), a grouped thousand has a comma.
// Not keyed: the Maturity cell's notation (3.6 does not say how a card draws a date token), the
// trace button and the default block (page-level, Coverage.bento K4-15).
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { IndexStatisticsPanel, SectorAveragesPanel } from "./RvBookPanelViews";
import type { RvBlock } from "../coverage/rvReply";
import {
  gone,
  INDEX_BLOCK,
  TELECOMS_AVERAGE_BLOCK,
  type RvAverageBlock,
  type RvBlockWire as WireBlock,
  type RvToken,
} from "../coverage/replyFixture";

afterEach(cleanup);

const STALE_TITLE = "Last good read of the RV book"; // phase-c-plan.md 3.8 rule 2

/** A reply block as the reader (3.3) hands it to a card: id `${tab}#${line}`, `stale` is the file's. */
const asBlock = (wire: WireBlock, title: string, stale = false): RvBlock => ({
  id: `${wire.tab}#${String(wire.line)}`,
  title,
  columns: wire.columns,
  headers: wire.headers,
  rows: wire.rows,
  stale,
});

const INDEX = asBlock(INDEX_BLOCK, "index-statistics");
const UNMAPPED = asBlock(TELECOMS_AVERAGE_BLOCK, "telecoms-ratings-average");
// A block stacked on a mapped tab (3.3: title "L1 · L2"); its Ba2 "# Issuers" is 9 so the two blocks differ.
const MAPPED_WIRE: RvAverageBlock = {
  ...TELECOMS_AVERAGE_BLOCK,
  tab: "software",
  line: 20,
  sector: { l1: "Communications", l2: "Telecommunications" },
  rows: TELECOMS_AVERAGE_BLOCK.rows.map((row, at) =>
    at === 0 ? { ...row, "# Issuers": { text: "9", kind: "number" } satisfies RvToken } : row,
  ),
};
const MAPPED = asBlock(MAPPED_WIRE, "Communications · Telecommunications");

/** Table found by its name, whether the kit draws it as a grid or a table. */
const tablesNamed = (name: string) => [
  ...screen.queryAllByRole("grid", { name }),
  ...screen.queryAllByRole("table", { name }),
];
const textOf = (node: Element): string => {
  const copy = node.cloneNode(true) as Element;
  copy.querySelectorAll("[hidden]").forEach((hidden) => {
    hidden.remove();
  });
  return copy.textContent;
};
/** Rows below the heading row, each as its cells' texts (the row's label first). */
const bodyOf = (table: Element): string[][] =>
  within(table as HTMLElement)
    .getAllByRole("row")
    .slice(1)
    .map((row) => [...row.children].map((cell) => textOf(cell)));
const headOf = (table: Element): string[] =>
  within(table as HTMLElement)
    .getAllByRole("columnheader")
    .map((head) => textOf(head));
const rowFor = (table: Element, label: string): string[] => {
  const found = bodyOf(table).find((cells) => cells[0] === label);
  if (!found) throw new Error(`no row ${label}`);
  return found;
};
const cellAt = (table: Element, label: string, heading: string): string | undefined =>
  rowFor(table, label)[headOf(table).indexOf(heading)];

const INDEX_DETAILED_HEAD = [
  "Index",
  "Market Value ($Bn)",
  "Avg Price",
  "Δ 1D",
  "Δ 1W",
  "Δ 1M",
  "Δ 3M",
  "Δ 6M",
  "Δ 1YR",
  "Δ YTD",
  "YTM",
  "3Y DM",
];
const SECTOR_DETAILED_HEAD = [
  "Rating",
  "# Issuers",
  "Size ($Mn)",
  "Margin",
  "Maturity",
  "Bid",
  "Ask",
  "Δ 1D",
  "Δ 1W",
  "Δ 1M",
  "Δ 3M",
  "Δ 6M",
  "Δ 1YR",
  "Δ YTD",
  "Mid YTM",
  "Mid 3Y DM",
];

describe("Index statistics: tokens in, DataTable out", () => {
  it("detailed: one table named by the card, the book's own headings, the Index ID never drawn", () => {
    const { container } = render(<IndexStatisticsPanel blocks={[INDEX]} depth="detailed" />);
    const tables = tablesNamed("Index statistics");
    expect(tables).toHaveLength(1);
    const [table] = tables;
    if (!table) throw new Error("no table");
    expect(headOf(table)).toEqual(INDEX_DETAILED_HEAD);
    // index-statistics.csv:2-5, in the block's order.
    expect(bodyOf(table).map((cells) => cells[0])).toEqual([
      "Synthetic Leveraged Loan Index: Ba",
      "Synthetic Leveraged Loan Index: Ba/B",
      "Synthetic Leveraged Loan Index: B",
      "Synthetic Leveraged Loan Index: Caa",
    ]);
    expect(container.textContent).not.toContain("SYNIDX0");
    expect(container.textContent).not.toContain("Index ID");
  });

  it("detailed: the Ba and Ba/B rows' cells (csv:2, :3), with units, parentheses and grouping", () => {
    render(<IndexStatisticsPanel blocks={[INDEX]} depth="detailed" />);
    const [table] = tablesNamed("Index statistics");
    if (!table) throw new Error("no table");
    expect(rowFor(table, "Synthetic Leveraged Loan Index: Ba")).toEqual([
      "Synthetic Leveraged Loan Index: Ba",
      "342.7",
      "99.17",
      "(0.0625)",
      "0.0625",
      "(0.1875)",
      "(0.3125)",
      "(0.3125)",
      "(0.25)",
      "0.9375",
      "5.9%",
      "240bps",
    ]);
    // Avg Price keeps its written zero (97.10); Δ 1D is a supplied zero, not a gap.
    expect(rowFor(table, "Synthetic Leveraged Loan Index: Ba/B")).toEqual([
      "Synthetic Leveraged Loan Index: Ba/B",
      "1,309.2",
      "97.10",
      "0",
      "(0.125)",
      "(0.1875)",
      "0.25",
      "(0.5)",
      "0.1875",
      "(0.6875)",
      "7.4%",
      "407bps",
    ]);
  });

  it("compact: Index, Δ 1M, YTM, 3Y DM, and the Ba row reads (0.1875), 5.9%, 240bps", () => {
    render(<IndexStatisticsPanel blocks={[INDEX]} depth="compact" />);
    const [table] = tablesNamed("Index statistics");
    if (!table) throw new Error("no table");
    expect(headOf(table)).toEqual(["Index", "Δ 1M", "YTM", "3Y DM"]);
    expect(rowFor(table, "Synthetic Leveraged Loan Index: Ba")).toEqual([
      "Synthetic Leveraged Loan Index: Ba",
      "(0.1875)",
      "5.9%",
      "240bps",
    ]);
  });

  it("rows are in the block's own order: nothing is sorted on load (3.11)", () => {
    const reversed: RvBlock = { ...INDEX, rows: [...INDEX.rows].reverse() };
    render(<IndexStatisticsPanel blocks={[reversed]} depth="compact" />);
    const [table] = tablesNamed("Index statistics");
    if (!table) throw new Error("no table");
    expect(bodyOf(table).map((cells) => cells[0])).toEqual([
      "Synthetic Leveraged Loan Index: Caa",
      "Synthetic Leveraged Loan Index: B",
      "Synthetic Leveraged Loan Index: Ba/B",
      "Synthetic Leveraged Loan Index: Ba",
    ]);
  });

  it("two blocks draw two tables in the reply's order; one block draws one", () => {
    const second = asBlock(
      {
        ...INDEX_BLOCK,
        tab: "index-two",
        line: 8,
        rows: INDEX_BLOCK.rows.slice(2),
      },
      "index-two",
    );
    const { unmount } = render(<IndexStatisticsPanel blocks={[INDEX, second]} depth="compact" />);
    const tables = tablesNamed("Index statistics");
    expect(tables).toHaveLength(2);
    expect(bodyOf(tables[0] as Element)).toHaveLength(4);
    expect(bodyOf(tables[1] as Element).map((cells) => cells[0])).toEqual([
      "Synthetic Leveraged Loan Index: B",
      "Synthetic Leveraged Loan Index: Caa",
    ]);
    unmount();
    render(<IndexStatisticsPanel blocks={[second, INDEX]} depth="compact" />);
    const swapped = tablesNamed("Index statistics");
    expect(bodyOf(swapped[0] as Element)).toHaveLength(2);
    expect(bodyOf(swapped[1] as Element)).toHaveLength(4);
    // No block title is drawn: each row names its Index (3.6).
    expect(document.body.textContent).not.toContain("index-two");
  });

  it("a block with no supplied value is skipped; with none at all the card draws nothing (G-5)", () => {
    const allGone: RvBlock = {
      ...INDEX,
      id: "empty#1",
      rows: INDEX.rows.map((row) =>
        Object.fromEntries(
          Object.entries(row).map(([column, token]) => [
            column,
            column === "Index" || column === "Index ID" ? token : gone("#N/A N/A"),
          ]),
        ),
      ),
    };
    const { container, unmount } = render(
      <IndexStatisticsPanel blocks={[allGone]} depth="detailed" />,
    );
    expect(container).toBeEmptyDOMElement();
    unmount();
    render(<IndexStatisticsPanel blocks={[allGone, INDEX]} depth="compact" />);
    expect(tablesNamed("Index statistics")).toHaveLength(1);
    expect(document.body.textContent).not.toContain("#N/A");
    cleanup();
    const none = render(<IndexStatisticsPanel blocks={[]} depth="compact" />);
    expect(none.container).toBeEmptyDOMElement();
  });

  it("no bookkeeping is drawn: no tab title, no token, and no mark beside a cell, stale or not", () => {
    for (const stale of [false, true]) {
      const { container, unmount } = render(
        <IndexStatisticsPanel blocks={[{ ...INDEX, stale }]} depth="detailed" />,
      );
      expect(container.textContent).not.toContain("index-statistics");
      const [table] = tablesNamed("Index statistics");
      if (!table) throw new Error("no table");
      // C3-Q6: the file's mark is one per card (K4-15 counts it on the page), never beside a value.
      expect(table.querySelectorAll(`[title="${STALE_TITLE}"]`)).toHaveLength(0);
      unmount();
    }
  });
});

describe("Sector averages: tokens in, DataTable out, one block shown", () => {
  const draw = (over: { chosen?: string | null; blocks?: readonly RvBlock[] } = {}) => {
    const onChoose = vi.fn<(id: string) => void>();
    const view = render(
      <SectorAveragesPanel
        blocks={over.blocks ?? [MAPPED, UNMAPPED]}
        chosen={over.chosen ?? null}
        onChoose={onChoose}
        depth="detailed"
      />,
    );
    return { ...view, onChoose };
  };

  it("with no pick the first block is drawn: the book's headings, the buckets in the book's order", () => {
    draw();
    const tables = tablesNamed("Sector averages");
    expect(tables).toHaveLength(1);
    const [table] = tables;
    if (!table) throw new Error("no table");
    expect(headOf(table)).toEqual(SECTOR_DETAILED_HEAD);
    // telecoms-ratings-average.csv:2-10
    expect(bodyOf(table).map((cells) => cells[0])).toEqual([
      "Ba2",
      "Ba3",
      "B1",
      "B2",
      "B3",
      "Caa1",
      "Caa2",
      "Caa3",
      "WR",
    ]);
    // The mapped block's Ba2 "# Issuers" is 9; the unmapped block's is 1.
    expect(cellAt(table, "Ba2", "# Issuers")).toBe("9");
  });

  it("rows are in the block's own order, whatever the buckets: nothing is sorted on load", () => {
    const shuffled: RvBlock = { ...UNMAPPED, rows: [...UNMAPPED.rows].reverse() };
    draw({ blocks: [shuffled], chosen: shuffled.id });
    const [table] = tablesNamed("Sector averages");
    if (!table) throw new Error("no table");
    expect(bodyOf(table).map((cells) => cells[0])).toEqual([
      "WR",
      "Caa3",
      "Caa2",
      "Caa1",
      "B3",
      "B2",
      "B1",
      "Ba3",
      "Ba2",
    ]);
  });

  it("a chosen block is the one drawn; the cells are exact (csv:2, :3, :4, :5)", () => {
    draw({ chosen: UNMAPPED.id });
    const [table] = tablesNamed("Sector averages");
    if (!table) throw new Error("no table");
    expect(cellAt(table, "Ba2", "# Issuers")).toBe("1");
    expect(cellAt(table, "Ba2", "Size ($Mn)")).toBe("1,870");
    expect(cellAt(table, "Ba2", "Margin")).toBe("182.5");
    expect(cellAt(table, "Ba2", "Bid")).toBe("99.13");
    expect(cellAt(table, "Ba2", "Δ 1M")).toBe("(0.31)");
    expect(cellAt(table, "Ba2", "Mid YTM")).toBe("6.1%");
    expect(cellAt(table, "Ba2", "Mid 3Y DM")).toBe("209bps");
    // Rounded for display as the grid does (displayNumber.ts:13-18): 240.67 -> 241bps; 6.72 -> 6.7%.
    expect(cellAt(table, "Ba3", "Mid 3Y DM")).toBe("241bps");
    expect(cellAt(table, "B1", "Mid YTM")).toBe("6.7%");
    expect(cellAt(table, "B2", "# Issuers")).toBe("11");
  });

  it("compact: Rating, # Issuers, Mid YTM, Mid 3Y DM", () => {
    render(
      <SectorAveragesPanel blocks={[UNMAPPED]} chosen={null} onChoose={vi.fn()} depth="compact" />,
    );
    const [table] = tablesNamed("Sector averages");
    if (!table) throw new Error("no table");
    expect(headOf(table)).toEqual(["Rating", "# Issuers", "Mid YTM", "Mid 3Y DM"]);
    expect(rowFor(table, "B2")).toEqual(["B2", "11", "7.2%", "333bps"]);
  });

  it("a cell not supplied is a dash, never zero; a supplied zero is 0 (csv:9 and a written zero)", () => {
    const patched: RvBlock = {
      ...UNMAPPED,
      rows: UNMAPPED.rows.map((row) =>
        row.Rating && "text" in row.Rating && row.Rating.text === "Ba2"
          ? { ...row, Bid: gone("#N/A N/A"), Ask: gone() }
          : row,
      ),
    };
    draw({ blocks: [patched], chosen: patched.id });
    const [table] = tablesNamed("Sector averages");
    if (!table) throw new Error("no table");
    expect(cellAt(table, "Ba2", "Bid")).toBe("–");
    expect(cellAt(table, "Ba2", "Ask")).toBe("–");
    // Caa3 has no issuers: a supplied "0", then dashes (telecoms-ratings-average.csv:9).
    expect(cellAt(table, "Caa3", "# Issuers")).toBe("0");
    for (const heading of SECTOR_DETAILED_HEAD.slice(2)) {
      expect(cellAt(table, "Caa3", heading)).toBe("–");
    }
    expect(document.body.textContent).not.toContain("#N/A");
  });

  it("a block with every value missing draws nothing; a skipped block is not offered a table", () => {
    const allGone: RvBlock = {
      ...UNMAPPED,
      rows: UNMAPPED.rows.map((row) =>
        Object.fromEntries(
          Object.entries(row).map(([column, token]) => [
            column,
            column === "Rating" ? token : gone("-"),
          ]),
        ),
      ),
    };
    const { container } = draw({ blocks: [allGone], chosen: allGone.id });
    expect(container).toBeEmptyDOMElement();
  });

  it("no blocks: nothing is drawn", () => {
    const { container } = draw({ blocks: [] });
    expect(container).toBeEmptyDOMElement();
  });

  describe("the selector 'Sector averages for'", () => {
    it("shows the block drawn, and lists every block in the reply's order", async () => {
      draw();
      const button = screen.getByRole("button", { name: /Sector averages for/ });
      expect(button).toHaveTextContent("Communications · Telecommunications");
      fireEvent.click(button);
      const options = await screen.findAllByRole("option");
      expect(options.map((option) => option.textContent)).toEqual([
        "Communications · Telecommunications",
        "telecoms-ratings-average",
      ]);
    });

    it("pressing the second option asks the page to choose that block, once, by its id", async () => {
      const { onChoose } = draw();
      fireEvent.click(screen.getByRole("button", { name: /Sector averages for/ }));
      fireEvent.click(await screen.findByRole("option", { name: "telecoms-ratings-average" }));
      expect(onChoose).toHaveBeenCalledTimes(1);
      expect(onChoose).toHaveBeenCalledWith("telecoms-ratings-average#1");
    });

    it("an unmapped block is named by its tab title; no other tab title is in the document (L2)", async () => {
      draw({ chosen: UNMAPPED.id });
      expect(screen.getByRole("button", { name: /Sector averages for/ })).toHaveTextContent(
        "telecoms-ratings-average",
      );
      fireEvent.click(screen.getByRole("button", { name: /Sector averages for/ }));
      await screen.findAllByRole("option");
      // The mapped block is named by its sector; its tab "software" is never drawn.
      expect(document.body.textContent).not.toContain("software");
      expect(document.body.textContent).not.toContain("#20");
      expect(document.body.textContent).not.toContain("#1");
    });

    it("a mapped block shown, the menu closed: the unmapped tab title and every token are absent", () => {
      draw({ chosen: MAPPED.id });
      // The kit's HiddenSelect is an aria-hidden native select naming every block; L2 is about drawn text (S6-C7-K, 2026-12-02).
      const visibleText = (root: HTMLElement): string => {
        const clone = root.cloneNode(true) as HTMLElement;
        clone.querySelectorAll('[aria-hidden="true"]').forEach((n) => {
          n.remove();
        });
        return clone.textContent;
      };
      const text = visibleText(document.body);
      expect(text).not.toContain("telecoms-ratings-average");
      expect(text).not.toContain("software");
      expect(text).not.toContain("#N/A");
    });
  });

  it("no mark beside a cell, stale or not (C3-Q6: the file's mark is one per card, counted at K4-15)", () => {
    for (const stale of [false, true]) {
      const block = { ...UNMAPPED, stale };
      const { unmount } = draw({ blocks: [block], chosen: block.id });
      const [table] = tablesNamed("Sector averages");
      if (!table) throw new Error("no table");
      expect(table.querySelectorAll(`[title="${STALE_TITLE}"]`)).toHaveLength(0);
      unmount();
    }
  });
});
