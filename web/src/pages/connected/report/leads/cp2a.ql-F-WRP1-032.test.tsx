import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { entry, section, table } from "../overview/rows.fixture";
import { modulePage } from "./lead.page";

afterEach(cleanup);

// The stress map in the shape a handoff writes it (proof/handoffs/CP-2A.md "### Map: stress
// scenario"; MAP_HEADERS and the "stress scenario" edge words in credit_os/handoff_fields.py), with
// the descriptor `_edge_map` publishes for it. No column or edge word states a side.
function stressPage() {
  const made = entry(
    "CP-2A",
    [],
    [
      section(
        "Map: stress scenario",
        26,
        table(
          28,
          ["From", "Relationship", "Edge type", "To", "Evidence"],
          [
            [
              "Mitigating test",
              "Cash covers the shortfall",
              "Test outcome",
              "Covenant held",
              "Synthetic.",
            ],
          ],
        ),
      ),
    ],
  );
  made.output.maps = [{ name: "stress scenario", table: 28, gap: null }];
  return modulePage(made, "CP-2A", "Downside pathway");
}

describe("F-WRP1-032 defect", () => {
  it("no unstated polarity", () => {
    render(stressPage());
    const card = screen.getByRole("region", { name: "Stress flow" });
    expect(card).toHaveTextContent("Cash covers the shortfall");
    expect(card).not.toHaveTextContent("No supporting paths in this stress map");
    expect(within(card).queryByRole("heading", { name: "Pressures credit" })).toBeNull();
    expect(within(card).queryByRole("heading", { name: "Supports credit" })).toBeNull();
    // D202: one neutral lane, which holds the written path.
    const lane = within(card).getByRole("region", { name: "Stress paths" });
    expect(lane).toHaveTextContent("Cash covers the shortfall");
  });
});

const complete = ["Rate shock", "raises", "cost", "Interest expense", "Filing p.1"];
const skipped = ["Interest expense", "reduces", "cash", "Not supplied: not tested", "Filing p.2"];

/** The Stress flow card of a synthetic handoff whose stress map holds these rows. */
function flowCard(rows: string[][]) {
  const head = ["From", "Relationship", "Edge type", "To", "Evidence"];
  const map = section("Map: stress scenario", 40, table(41, head, rows));
  render(modulePage(entry("CP-2A", [], [map]), "CP-2A", "Downside pathway"));
  return within(screen.getByRole("region", { name: "Stress flow" }));
}

describe("F-WRP1-032 stress flow", () => {
  it("row gap marks the slot", () => {
    const card = flowCard([complete, skipped]);
    expect(screen.getByRole("button", { name: "Stress flow · gap" })).toBeInTheDocument();
    const notDrawn = within(card.getByRole("list", { name: "Stress flow: rows not drawn" }));
    expect(notDrawn.getByRole("listitem")).toHaveTextContent(/not tested/i);
    expect(notDrawn.getByRole("link", { name: /row not drawn/ })).toHaveAttribute(
      "href",
      expect.stringContaining("#evidence/"),
    );
  });

  it("a map with every row stated lists no skipped row", () => {
    const card = flowCard([complete]);
    expect(screen.queryByRole("button", { name: "Stress flow · gap" })).toBeNull();
    expect(card.queryByRole("list", { name: "Stress flow: rows not drawn" })).toBeNull();
    expect(card.queryByText(/Row not drawn/)).toBeNull();
  });
});
