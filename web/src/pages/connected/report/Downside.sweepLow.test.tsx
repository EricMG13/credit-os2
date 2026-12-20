import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import type { OutputEntry, Table } from "../publishedReport";
import { Downside, downsideView } from "./Downside";

afterEach(cleanup);

function table(line: number, headers: string[], rows: string[][]): Table {
  return {
    type: "table",
    line,
    headers,
    rows: rows.map((cells, i) => ({ line: line + 2 + i, cells })),
  };
}

function entry(stressedInterestCover: string): OutputEntry {
  const cases = table(
    3,
    [
      "Scenario ID",
      "Name",
      "EBITDA decline s",
      "Cash-interest increase k",
      "Anchor",
      "What the assumption leaves out",
      "Category",
      "Confidence",
    ],
    [
      ["c", "Observed period", "0", "0", "LTM to 2025-03-31", "", "", ""],
      [
        "a",
        "Lower margin",
        "0.10",
        "0",
        "Stress assumption",
        "Funding unchanged",
        "Analyst Interpretation",
        "Medium",
      ],
    ],
  );
  const results = table(
    20,
    ["Metric", "a", "c", "Source"],
    [
      ["Free cash flow (USD millions)", "50.00", "62.00", "Filing p.1"],
      ["Interest cover (x)", stressedInterestCover, "1.70", "Filing p.2"],
    ],
  );
  return {
    output: { module: "CP-2A", id: "bound", label: "Downside", sha256: "hash", href: "file.md" },
    sections: [
      { heading: "T2DS.1 Scenarios", level: 3, line: 2, blocks: [cases] },
      { heading: "T2DS.4 Stressed flows and metrics", level: 3, line: 19, blocks: [results] },
    ],
    selected: true,
  };
}

// REPORTS-Q-015: a null word the module wrote keeps its reason on the page.
it.each([
  "Not meaningful (negative EBITDA)",
  "n.m.",
  "n.m. (negative EBITDA)",
  "n.m. — negative EBITDA",
])("keeps the written words of %s", (written) => {
    const data = downsideView(entry(written));
    if (!data) throw new Error("scenario matrix rejected");
    render(<Downside data={data} href={(line) => `#evidence/0-${String(line)}`} />);
    const row = within(screen.getByRole("region", { name: "Downside scenarios" })).getByRole(
      "row",
      {
        name: /^Cover/,
      },
    );
    expect(within(row).getByText(written)).toBeVisible();
    expect(within(row).getAllByText("–").length).toBeGreaterThan(0);
  },
);
