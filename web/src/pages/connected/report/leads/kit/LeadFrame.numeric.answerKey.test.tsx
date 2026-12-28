// Answer key S2 L-S2b: a table cell that is a figure followed by one basis-tag word is drawn as the
// bare figure is (right-aligned, tabular, text exactly as written). A word alone, or a longer
// phrase, stays a text cell.
import { render } from "@testing-library/react";
import { TableView } from "./LeadFrame";

const RIGHT = "text-right font-mono tabular-nums";
const WORDS = ["Reported", "Adjusted", "Covenant", "PF", "RR"];

function cellClass(cell: string) {
  const { container, unmount } = render(
    <TableView caption="Basis" headers={["Measure", "Value"]} rows={[["Row", cell]]} />,
  );
  const td = [...container.querySelectorAll("tbody td")].find((node) => node.textContent === cell);
  const found = { exists: td !== undefined, className: td?.className ?? "" };
  unmount();
  return found;
}

describe("table cell alignment with a basis tag", () => {
  it("the bare figure is the reference", () => {
    const bare = cellClass("500");
    expect(bare.exists).toBe(true);
    expect(bare.className).toContain(RIGHT);
  });

  it.each(["500 Reported", "3,395 Adjusted", ...WORDS.map((word) => `1.5x ${word}`)])(
    "%s is drawn as a figure, text kept",
    (cell) => {
      const drawn = cellClass(cell);
      expect(drawn.exists).toBe(true);
      expect(drawn.className).toContain(RIGHT);
      expect(drawn.className).not.toContain("text-left");
    },
  );

  it.each(["Reported", "Adjusted EBITDA"])("%s stays a text cell", (cell) => {
    const drawn = cellClass(cell);
    expect(drawn.exists).toBe(true);
    expect(drawn.className).toContain("text-left");
    expect(drawn.className).not.toContain(RIGHT);
  });
});
