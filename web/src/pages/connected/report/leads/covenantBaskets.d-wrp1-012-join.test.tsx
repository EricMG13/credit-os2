// D-WRP1-012, the shape the CP-4 checker accepts: the five-column `Covenant baskets` table, with
// capacity and usage written only in T4C.5 (headings, headers and names as in
// proof/handoffs/CP-4.md). The usage and capacity words are synthetic.
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { OutputEntry, Snapshot } from "../../publishedReport";
import { PublishedTraceProvider } from "../PublishedTrace";
import { modulePage } from "./lead.page";
import { sectionsOf } from "./markdown.fixture";

afterEach(cleanup);

const USAGE = "USD 50 millions not allocated to this basket";
const FORMULA = "Greater of USD 250 million and 10% of covenant EBITDA";

const register = (name: string, usage: string, capacity: string) =>
  `| Debt | ${name} | ${FORMULA} | Secured leverage at or below 4.75x | ${usage} | ${capacity} | Not supplied: usage unavailable | Formula Extracted Only | Agreement §3 |`;

function basketRow(rows: string[], basket = "General debt basket", inReport = false) {
  const markdown = `## Findings

### Covenant baskets

| Basket | Type | Floor | Share of EBITDA | Ratio test |
| --- | --- | --- | --- | --- |
| ${basket} | Grower | 250 USD million | 10% | Secured leverage at or below 4.75x |

### T4C.5 - Register

| Capacity Type | Basket / Test | Formula | Conditions | Usage | Estimated Capacity | Remaining Capacity | Status | Source |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
${rows.join("\n")}
`;
  // A stored output's hash is 64 hex digits: the report's trace provider resolves no other address.
  const entry: OutputEntry = {
    output: {
      module: "CP-4",
      id: "run/CP-4",
      label: "CP-4",
      sha256: "a".repeat(64),
      href: "CP-4.md",
    },
    sections: sectionsOf(markdown),
    selected: true,
  };
  const page = modulePage(entry, "CP-4", "Legal & covenants");
  render(
    inReport ? (
      <PublishedTraceProvider
        snapshot={{ chips: {} } as Snapshot}
        folder="run"
        entries={[entry]}
        route="modules"
      >
        {page}
      </PublishedTraceProvider>
    ) : (
      page
    ),
  );
  const baskets = within(screen.getByRole("region", { name: "Baskets and capacity" }));
  return baskets.getByRole("row", { name: /General debt basket/ });
}

// A gap draws an aria-hidden dash followed by its sr-only reason (a11y M1).
const UNAVAILABLE = "–Value not available";

function cells(rows: string[], basket?: string) {
  const row = basketRow(rows, basket);
  const drawn = within(row).getAllByRole("cell");
  return { capacity: drawn[5]?.textContent, usage: drawn[6]?.textContent };
}

describe("typed baskets take capacity and usage from the T4C.5 row of the same name", () => {
  it("draws the written usage and capacity", () => {
    const drawn = cells([
      register("General debt basket", USAGE, "At most USD 120 millions before conditions"),
    ]);
    expect(drawn).toEqual({ usage: USAGE, capacity: "At most USD 120 millions before conditions" });
  });

  it.each(["**General debt basket**", "`General debt basket`"])(
    "reads the name %s without Markdown marks, as the CP-4 checker does",
    (basket) => {
      const rows = [register("General debt basket", USAGE, "Not supplied: covenant EBITDA")];
      expect(cells(rows, basket).usage).toBe(USAGE);
    },
  );

  it("dashes unstated cells and a capacity that only repeats the formula", () => {
    const unstated = register("General debt basket", "Not supplied: allocations", FORMULA);
    expect(cells([unstated])).toEqual({ usage: UNAVAILABLE, capacity: UNAVAILABLE });
  });

  it.each(["General debt basket (secured)", "General debt", "general debt basket"])(
    "does not join the register row named %s",
    (name) => {
      expect(cells([register(name, USAGE, "USD 120 millions")])).toEqual({
        usage: UNAVAILABLE,
        capacity: UNAVAILABLE,
      });
    },
  );

  it("picks neither of two register rows with the basket's name, and says so", () => {
    const drawn = cells([
      register("General debt basket", USAGE, "USD 120 millions"),
      register("General debt basket", "USD 70 millions drawn", "USD 90 millions"),
    ]);
    const notice = "Not drawn: 2 capacity rows share this name";
    expect(drawn).toEqual({ usage: notice, capacity: notice });
  });

  it.each([
    ["alone", false],
    ["under the report's trace provider", true],
  ])("the joined row's one control opens both written rows, %s", (_where, inReport) => {
    const written = register("General debt basket", USAGE, "1,234.56 USD millions");
    const row = basketRow([written], undefined, inReport);
    fireEvent.click(
      within(row).getByRole("button", { name: "Show sources for General debt basket" }),
    );
    const drawer = screen.getByRole("dialog");
    for (const words of [USAGE, "1,234.56 USD millions", "Agreement §3", "250 USD million"])
      expect(drawer).toHaveTextContent(words);
  });
});
