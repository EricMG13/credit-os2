// Verbatim excerpts of a real CP-4 handoff (offline replay of an issuer run): the covenant headroom
// chart table with its closing note, and the capacity register. Expected text is typed from it.
import { cleanup, fireEvent, render, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import type { OutputEntry } from "../../publishedReport";
import { legalPage } from "./legal.fixture";
import { sectionsOf } from "./markdown.fixture";
import { regionNamed } from "../regionQueries";

afterEach(cleanup);

const REAL = `## Findings

### Bottom line

Covenant headroom is not established.

### Chart data: covenant headroom

| Test | Threshold | Current | Headroom | Direction | Reporting unit | Basis and limitation |
|---|---|---|---|---|---|---|
| Ordinary springing maintenance | 7.50 | Not supplied: certified maintenance ratio | Not calculable: current tested ratio missing | Passes at or below | x | d887611dex101.htm.jsonl, page 188; exposure must exceed 40%; acquisition alternative not assumed |
| Acquisition-quarter maintenance alternative | 8.00 | Not supplied: acquisition qualification and tested ratio | Not calculable: current tested ratio missing | Passes at or below | x | d887611dex101.htm.jsonl, page 188; first four fiscal quarters after Material Acquisition only |
| Credit-agreement ratio distributions | 6.75 | Not supplied: payment pro forma ratio | Not calculable: current tested ratio missing | Passes at or below | x | d887611dex101.htm.jsonl, page 181; no-default condition and financing effect apply |

Thresholds describe different legal quantities and conditional tests; absent current values mean the chart does not establish compliance or proximity to breach.

### T4C.5 Capacity register

| Capacity Type | Basket / Test | Formula | Conditions | Current Input | Usage | Estimated Capacity | Remaining Capacity | Status | Severity | Risk Mechanic | Credit Implication | Evidence ID | Source |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Debt incurrence capacity | Credit additional debt, clause 13 | Grower: greater of USD 250 million and 10% general EBITDA | Borrower/guarantors; aggregate at any time outstanding; lien permission separately needed | Not supplied: legal EBITDA | Not supplied: allocation ledger | Not calculable: legal base missing | Not calculable: usage missing | Formula Extracted Only | Moderate | Fixed floor is not remaining capacity; debt permission is not lien permission. | No monetary headroom. | L2 | d887611dex101.htm.jsonl, page 59 |
`;

function real(): OutputEntry {
  const sections = sectionsOf(REAL);
  const chart = sections.find((item) => item.heading === "Chart data: covenant headroom");
  const table = chart?.blocks.find((item) => item.type === "table");
  if (!table) throw new Error("no chart table");
  return {
    output: {
      module: "CP-4",
      id: "run/CP-4",
      label: "CP-4",
      sha256: "h",
      href: "CP-4.md",
      charts: [
        {
          title: "Covenant headroom",
          table: table.line,
          label: 0,
          threshold: 1,
          current: 2,
          headroom: 3,
          direction: 4,
          unit: "x",
        },
      ],
    },
    sections,
    selected: true,
  };
}

it("marks thresholds with missing certified ratios and retains exact conditions", () => {
  render(legalPage(real()));
  const tile = within(regionNamed("Covenant headroom")); // G-6
  const rows = within(tile.getByRole("list", { name: "Covenant tests" })).getAllByRole("listitem");
  expect(rows).toHaveLength(3);
  expect(rows[0]?.querySelector("[data-threshold]")).not.toBeNull();
  expect(rows[0]?.querySelector("[data-tested-current]")).toBeNull();
  expect(rows[0]).toHaveTextContent("7.50x");
  expect(rows[0]).toHaveTextContent("Tested current –");
  const condition = "exposure must exceed 40%; acquisition alternative not assumed";
  expect(tile.queryByText(new RegExp(condition))).toBeNull();
  fireEvent.click(tile.getByRole("button", { name: "Table" }));
  expect(tile.getByText(new RegExp(condition))).toBeVisible();
});

it("shows the written grower and the unsupported legacy capacity and usage", () => {
  render(legalPage(real()));
  const tile = within(regionNamed("Baskets and capacity")); // G-6
  expect(tile.getByText("Grower: greater of USD 250 million and 10% general EBITDA")).toBeVisible();
  expect(tile.getByText("$250m")).toBeVisible();
  expect(tile.getByText("10.0%")).toBeVisible();
  const unavailable = tile.getAllByText("Value not available");
  expect(unavailable).toHaveLength(3);
  for (const reason of unavailable) expect(reason).toHaveClass("sr-only");
});
