// S12.2 (E-CV-16): target from SPEC-targets.md CV-061. Written from the Target text, not the code.
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { TELECOMS_AVERAGE_BLOCK } from "../coverage/replyFixture";
import type { RvBlock } from "../coverage/rvReply";
import { SectorAveragesPanel } from "./RvBookPanelViews";

afterEach(cleanup);

// A block as rvReply.blocksOf draws it: id `${tab}#${line}`, title "L1 · L2" when the tab is mapped,
// else the tab's own name.
const block = (tab: string, title: string): RvBlock => ({
  id: `${tab}#1`,
  title,
  columns: TELECOMS_AVERAGE_BLOCK.columns,
  headers: TELECOMS_AVERAGE_BLOCK.headers,
  rows: TELECOMS_AVERAGE_BLOCK.rows,
  stale: false,
});
const UNMAPPED_FIRST = [
  block("entertainment avg", "entertainment avg"),
  block("software avg", "Technology · Software & Tech Services"),
  block("telecoms avg", "Communications · Telecommunications"),
];

describe("E-CV-16 Sector averages for", () => {
  it("never defaults to an unmapped tab while a mapped block exists", () => {
    render(
      <SectorAveragesPanel
        blocks={UNMAPPED_FIRST}
        chosen={null}
        onChoose={vi.fn()}
        depth="compact"
      />,
    );
    expect(screen.getByRole("button", { name: /Sector averages for/ })).toHaveTextContent(
      "Technology · Software & Tech Services",
    );
  });

  it("lists the mapped blocks, then the unmapped tab by its own title", () => {
    render(
      <SectorAveragesPanel
        blocks={UNMAPPED_FIRST}
        chosen={null}
        onChoose={vi.fn()}
        depth="compact"
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: /Sector averages for/ }));
    expect(screen.getAllByRole("option").map((option) => option.textContent)).toEqual([
      "Technology · Software & Tech Services",
      "Communications · Telecommunications",
      "entertainment avg",
    ]);
  });

  it("keeps the issuer's own block as the default when it is offered", () => {
    render(
      <SectorAveragesPanel
        blocks={UNMAPPED_FIRST}
        chosen="entertainment avg#1"
        onChoose={vi.fn()}
        depth="compact"
      />,
    );
    expect(screen.getByRole("button", { name: /Sector averages for/ })).toHaveTextContent(
      "entertainment avg",
    );
  });
});
