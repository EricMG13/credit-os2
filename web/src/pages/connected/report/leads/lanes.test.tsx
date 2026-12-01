import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { entry, table } from "../overview/rows.fixture";
import { bottomLine, EVENT_HEADERS, tableSection } from "./lead.fixture";
import { refinancingPage } from "./refinancing.fixture";

afterEach(cleanup);

it("lists an unplaced Refinancing date with its written source", () => {
  const tile = "Refinancing dates";
  // No descriptor: the store withholds a lane with one bad row; the handoff's table stands.
  const made = entry(
    "CP-3C",
    [],
    [
      ...bottomLine("Leverage is high."),
      tableSection(
        "Events: Refinancing",
        table(80, EVENT_HEADERS, [
          ["2026-03-31", "day", "—", "Notes mature", "Scheduled — maturity", "Filing", "Wall"],
          ["TBD", "unknown", "—", "Unplaced row event", "Scheduled — x", "Filing", "Wall"],
        ]),
      ),
    ],
  );
  render(refinancingPage(made));
  const region = screen.getByRole("region", { name: tile });
  expect(within(region).getByText("Notes mature")).toBeVisible();
  expect(
    within(region).getByText("This page could not place 1 of the 2 dated rows:"),
  ).toBeVisible();
  const unplaced = within(region).getByRole("list", { name: `${tile}, rows not placed by date` });
  const [row] = within(unplaced).getAllByRole("listitem");
  if (!row) throw new Error("unplaced row missing");
  expect(within(row).getByText("TBD")).toBeVisible();
  expect(within(row).getByText("Unplaced row event")).toBeVisible();
  // Row 2 of the table at line 80 is on line 83.
  expect(within(row).getByRole("link", { name: "Source for Unplaced row event" })).toHaveAttribute(
    "href",
    expect.stringMatching(/#evidence\/.*83/),
  );
});
