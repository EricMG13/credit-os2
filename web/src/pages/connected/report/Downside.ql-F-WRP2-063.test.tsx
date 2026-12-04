import { render, screen, within } from "@testing-library/react";
import { Downside, downsideView } from "./Downside";
import { standardDownside } from "./ForecastBreaks.fixture";

describe("F-WRP2-063", () => {
  it("two cover bases are not shown as missing without a reason", () => {
    const source = standardDownside("3.00", "2.10", "1.25");
    const cases = source.sections.at(-2)?.blocks[0];
    const results = source.sections.at(-1)?.blocks[0];
    if (cases?.type !== "table" || results?.type !== "table") throw new Error("tables missing");
    // The comparison reads the register in the T2DS.1 column order.
    cases.headers.splice(3, 0, "Cash-interest increase k");
    cases.headers.push("What the assumption leaves out", "Category", "Confidence");
    for (const row of cases.rows) {
      row.cells.splice(3, 0, "0");
      row.cells.push("", "", "");
    }
    results.rows.push({
      line: 111,
      cells: ["EBITDA / cash interest (x)", "1.70", "1.00", "Filing p.2"],
    });
    const data = downsideView(source);
    if (!data) throw new Error("Test scenario matrix was rejected");
    render(<Downside data={data} href={(line) => `#evidence/0-${String(line)}`} />);

    const tile = screen.getByRole("region", { name: "Downside scenarios" });
    const row = within(tile).getByRole("row", { name: /^Cover/ });
    // The recorded figures with their basis, or a statement that two are recorded and none chosen.
    expect(row).toHaveTextContent("EBITDA / cash interest");
    expect(row).toHaveTextContent("All-in cover");
    expect(row.textContent).toMatch(/2\.10x.*1\.70x|1\.70x.*2\.10x|2 measures.*not chosen/u);
  });
});
