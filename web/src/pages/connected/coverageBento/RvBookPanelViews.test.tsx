import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { INDEX_BLOCK, TELECOMS_AVERAGE_BLOCK, gone } from "../coverage/replyFixture";
import type { RvBlock } from "../coverage/rvReply";
import { IndexStatisticsPanel, SectorAveragesPanel } from "./RvBookPanelViews";
import { rvBookNotes, shownBlockId, blockTables, INDEX_STATISTICS_SCHEMA } from "./rvBookPanels";

afterEach(cleanup);

const SOURCES = /^Sources · \d+ (reference|gap|limitation|note)s?$/;
const STALE_TITLE = "Last good read of the RV book";

const asBlock = (wire: typeof INDEX_BLOCK, title: string, stale = false): RvBlock => ({
  id: `${wire.tab}#${String(wire.line)}`,
  title,
  columns: wire.columns,
  headers: wire.headers,
  rows: wire.rows,
  stale,
});
const INDEX = asBlock(INDEX_BLOCK, "index-statistics");
const AVERAGES = asBlock(TELECOMS_AVERAGE_BLOCK, "telecoms-ratings-average");

describe("shownBlockId", () => {
  it("is the pick when offered, else the first offered, else null", () => {
    expect(shownBlockId(["a", "b"], "b")).toBe("b");
    expect(shownBlockId(["a", "b"], "gone")).toBe("a");
    expect(shownBlockId(["a", "b"], null)).toBe("a");
    expect(shownBlockId([], "a")).toBeNull();
  });
});

describe("blockTables", () => {
  it("draws only the columns the block holds, under the book's heading or the canonical name", () => {
    const narrow: RvBlock = {
      ...INDEX,
      columns: ["Index", "YTM", "3Y DM"],
      headers: { Index: "Index", YTM: "Yield" },
    };
    const [table] = blockTables([narrow], INDEX_STATISTICS_SCHEMA, "detailed");
    expect(table?.head).toEqual(["Index", "Yield", "3Y DM"]);
  });

  it("a row without the label column is labelled with a dash and a cell the row lacks is a dash", () => {
    const [row] = INDEX.rows;
    if (!row) throw new Error("no row");
    const rest = Object.fromEntries(
      Object.entries(row).filter(([column]) => column !== "Index" && column !== "YTM"),
    );
    const [table] = blockTables([{ ...INDEX, rows: [rest] }], INDEX_STATISTICS_SCHEMA, "compact");
    expect(table?.rows[0]?.label).toBe("–");
    expect(table?.rows[0]?.cells[1]).toBe("–");
  });
});

describe("a block table's title and missing cells", () => {
  it("carries the block's own title, so no block id is ever drawn as a label", () => {
    const [table] = blockTables([INDEX], INDEX_STATISTICS_SCHEMA, "compact");
    expect(table?.title).toBe("index-statistics");
  });

  it("lists a cell the row lacks in the drawer's gaps with no token", () => {
    const [row] = INDEX.rows;
    if (!row) throw new Error("no row");
    const rest = Object.fromEntries(Object.entries(row).filter(([column]) => column !== "YTM"));
    const tables = blockTables([{ ...INDEX, rows: [rest] }], INDEX_STATISTICS_SCHEMA, "compact");
    expect(tables[0]?.gaps).toContainEqual({
      rowLabel: "Synthetic Leveraged Loan Index: Ba",
      heading: "YTM",
      token: null,
    });
    expect(rvBookNotes(tables, null).gaps).toContainEqual({
      label: "YTM",
      rowLabel: "Synthetic Leveraged Loan Index: Ba",
      value: "blank cell",
    });
  });
});

describe("the drawer's notes", () => {
  it("lists RV book, the tab with the header row's line, the read time, and each gap with its token", () => {
    const patched: RvBlock = {
      ...INDEX,
      rows: INDEX.rows.map((row, at) =>
        at === 0 ? { ...row, YTM: gone("#N/A N/A"), "3Y DM": gone() } : row,
      ),
    };
    const tables = blockTables([patched], INDEX_STATISTICS_SCHEMA, "compact");
    const notes = rvBookNotes(tables, "12:00 UTC");
    expect(notes.references).toEqual([
      "RV book",
      "index-statistics, header row at line 1",
      "read 12:00 UTC",
    ]);
    expect(notes.gaps).toEqual([
      { label: "YTM", rowLabel: "Synthetic Leveraged Loan Index: Ba", value: "#N/A N/A" },
      { label: "3Y DM", rowLabel: "Synthetic Leveraged Loan Index: Ba", value: "blank cell" },
    ]);
    expect(rvBookNotes(tables, null).references).toHaveLength(2);
  });

  it("a block id without a line is named by the whole id", () => {
    const table = blockTables([{ ...INDEX, id: "plain" }], INDEX_STATISTICS_SCHEMA, "compact");
    expect(rvBookNotes(table, null).references).toEqual(["RV book", "plain"]);
  });
});

describe("the cards' bar", () => {
  it("each card holds one trace button named by H2's pattern, described by the card's title", () => {
    const { unmount } = render(
      <IndexStatisticsPanel blocks={[INDEX]} depth="compact" readAt={null} />,
    );
    const [index] = screen.getAllByRole("button", { name: SOURCES });
    expect(index?.getAttribute("aria-description")).toBe("Index statistics");
    expect(screen.getAllByRole("button", { name: SOURCES })).toHaveLength(1);
    unmount();
    render(
      <SectorAveragesPanel
        blocks={[AVERAGES]}
        chosen={null}
        onChoose={vi.fn()}
        depth="compact"
        readAt={null}
      />,
    );
    const [sector] = screen.getAllByRole("button", { name: SOURCES });
    expect(sector?.getAttribute("aria-description")).toBe("Sector averages");
  });

  it("opens the drawer on RV book, the tab, and the read time given", async () => {
    render(
      <IndexStatisticsPanel blocks={[INDEX]} depth="compact" readAt="2026-12-01T12:00:00+00:00" />,
    );
    fireEvent.click(screen.getByRole("button", { name: SOURCES }));
    const dialog = await screen.findByRole("dialog");
    expect(dialog).toHaveTextContent("RV book");
    expect(dialog).toHaveTextContent("index-statistics, header row at line 1");
    expect(dialog).toHaveTextContent(/read .*12:00 UTC/);
  });

  it("a stale file draws one mark on the card, none when fresh", () => {
    const { container, unmount } = render(
      <IndexStatisticsPanel blocks={[{ ...INDEX, stale: true }]} depth="compact" readAt={null} />,
    );
    expect(container.querySelectorAll(`[title="${STALE_TITLE}"]`)).toHaveLength(1);
    unmount();
    const fresh = render(<IndexStatisticsPanel blocks={[INDEX]} depth="compact" readAt={null} />);
    expect(fresh.container.querySelectorAll(`[title="${STALE_TITLE}"]`)).toHaveLength(0);
  });

  it("the trace of a card with a gap is named by its gap count and lists the token", async () => {
    const patched: RvBlock = {
      ...INDEX,
      rows: INDEX.rows.map((row, at) => (at === 0 ? { ...row, YTM: gone("#N/A N/A") } : row)),
    };
    render(<IndexStatisticsPanel blocks={[patched]} depth="compact" readAt={null} />);
    fireEvent.click(screen.getByRole("button", { name: "Sources · 1 gap" }));
    const dialog = await screen.findByRole("dialog");
    expect(within(dialog).getByText(/#N\/A N\/A/)).toBeInTheDocument();
  });
});
