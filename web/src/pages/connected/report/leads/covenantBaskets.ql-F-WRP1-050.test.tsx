// D-WRP1-012 (T-WRP1-050-H02). Two table shapes: the typed `Covenant baskets` table with its
// optional Usage column (as cp4.test.tsx writes it) and the CP-4 method's T4C.5 capacity register
// (header as in cp4Real.test.tsx and proof/handoffs/CP-4.md). The usage words are synthetic.
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { entry, section, table } from "../overview/rows.fixture";
import { modulePage } from "./lead.page";

afterEach(cleanup);

const USAGE = "USD 50 millions not allocated to this basket";

const TYPED = section(
  "Covenant baskets",
  10,
  table(
    12,
    ["Basket", "Type", "Floor", "Share of EBITDA", "Ratio test", "Estimated Capacity", "Usage"],
    [
      [
        "General debt basket",
        "Grower",
        "250 USD million",
        "10%",
        "Secured leverage at or below 4.75x",
        "0 USD million",
        USAGE,
      ],
    ],
  ),
);

const REGISTER = section(
  "T4C.5 Capacity register",
  10,
  table(
    12,
    ["Capacity Type", "Basket / Test", "Formula", "Usage", "Estimated Capacity"],
    [
      [
        "Debt",
        "General debt basket",
        "Greater of USD 250 million and 10% of covenant EBITDA",
        USAGE,
        "Not supplied: covenant EBITDA unavailable",
      ],
    ],
  ),
);

describe("F-WRP1-050 defect", () => {
  it.each([
    ["typed table", TYPED],
    ["T4C.5 register", REGISTER],
  ])("qualified usage is shown (%s)", (_shape, written) => {
    const findings = { heading: "Findings", level: 2, line: 1, blocks: [] };
    render(modulePage(entry("CP-4", [], [findings, written]), "CP-4", "Legal & covenants"));
    const baskets = within(screen.getByRole("region", { name: "Baskets and capacity" }));
    const row = baskets.getByRole("row", { name: /General debt basket/ });
    expect(row.textContent).toContain("not allocated to this basket");
    expect(row.textContent).toMatch(/50/);
  });
});
