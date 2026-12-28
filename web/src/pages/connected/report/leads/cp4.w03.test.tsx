import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { regionNamed } from "../regionQueries";
import { LegalLead } from "./cp4";
import { markdownHandoff } from "./lead.fixture";
import { legalPage } from "./legal.fixture";

afterEach(cleanup);

const WIDE_STRUCTURE = `## Findings

### Bottom line

Borrower and domestic subsidiaries guarantee the senior secured facilities.

### Capital structure

| Instrument | Rank and security | Principal (USD m) | Obligor/guarantor | Collateral | Governing document |
| --- | --- | --- | --- | --- | --- |
| Revolving credit facility | Senior secured first lien | 910 | Borrower and Domestic Restricted Subsidiaries | Substantially all domestic assets | Credit agreement |
| 5.875% Senior Notes due 2029 | Senior unsecured | 500 | Parent and Domestic Restricted Subsidiaries; foreign subsidiaries excluded | Unsecured | 2029 Indenture |

### Map: legal entities

| From | Relationship | Edge type | To | Evidence |
| --- | --- | --- | --- | --- |
| Parent | Guarantees | Guarantee | Borrower | Credit agreement s.2 |

### Covenant baskets

| Basket | Type | Floor | Share of EBITDA | Ratio test | Estimated Capacity | Usage |
| --- | --- | --- | --- | --- | --- | --- |
| General debt basket | Grower | 250 USD million | 10% | Secured leverage at or below 4.75x | Not supplied: missing | Not supplied: missing |
`;

describe("CP-4 W-03: Structure Obligor/guarantor scroll/unclip and slot bottom padding", () => {
  it("gives the Structure slot full-row width, an overflow-x-auto scroll frame, and visible scroll affordance for wide Obligor/guarantor tables", () => {
    const structureSlot = LegalLead.slots?.find(({ id }) => id === "structure");
    expect(structureSlot?.size).toBe("table");

    const { container } = render(legalPage(markdownHandoff("CP-4", WIDE_STRUCTURE)));
    const structure = regionNamed("Structure");

    // Wide table content (Obligor/guarantor) sits inside an overflow-x-auto horizontal scroll container
    // with a visible scroll affordance so right-edge columns never clip silently.
    const table = within(structure).getByRole("table");
    expect(within(table).getByRole("columnheader", { name: "Obligor/guarantor" })).toBeVisible();
    expect(
      within(table).getByText(
        "Parent and Domestic Restricted Subsidiaries; foreign subsidiaries excluded",
      ),
    ).toBeVisible();
    expect(table.closest(".overflow-x-auto")).not.toBeNull();
    expect(structure.querySelector("[data-scroll-affordance='horizontal']")).not.toBeNull();
    expect(within(structure).getByText(/Scroll horizontally|Scroll sideways/i)).toBeVisible();

    // Both #module-slot-baskets and #module-slot-structure receive pb-3 breathing room.
    const basketsSlotEl = container.querySelector("#module-slot-baskets");
    const structureSlotEl = container.querySelector("#module-slot-structure");
    expect(basketsSlotEl?.querySelector(".pb-3") ?? basketsSlotEl).toHaveClass("pb-3");
    expect(structureSlotEl?.querySelector(".pb-3") ?? structureSlotEl).toHaveClass("pb-3");
  });

  it("does not display the wide-table scroll hint on narrow 2-column Capital structure tables", () => {
    const narrow = `## Findings

### Bottom line

Borrower identified.

### Capital structure

| Item | Value |
| --- | --- |
| Observed | 1 |
`;
    render(legalPage(markdownHandoff("CP-4", narrow)));
    const structure = screen.getByRole("region", { name: "Structure" });
    expect(within(structure).queryByText(/Scroll horizontally|Scroll sideways/i)).toBeNull();
  });
});
