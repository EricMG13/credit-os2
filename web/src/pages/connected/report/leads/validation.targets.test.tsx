import path from "node:path";
import { cleanup, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { entry as buildEntry, table } from "../overview/rows.fixture";
import { fixtureEntry } from "./markdown.fixture";
import { renderValidationSlots } from "./validation.fixture";

afterEach(cleanup);

const draw = () => {
  renderValidationSlots(
    fixtureEntry("CP-5", path.resolve(import.meta.dirname, "fixtures", "cp5_tdg_replay.md")),
  );
  return screen.getByRole("region", { name: "Clearance" });
};

const scoped = () =>
  buildEntry(
    "CP-5",
    [],
    [
      { heading: "Findings", level: 2, line: 1, blocks: [] },
      {
        heading: "T5B.8 Integrity verdict",
        level: 3,
        line: 20,
        blocks: [
          table(
            22,
            ["Item", "Value"],
            [
              ["Status", "Restricted over the evaluated set"],
              ["Evaluated set", "CP-1, CP-2"],
            ],
          ),
        ],
      },
    ],
  );

const COUNT = /^(?:Critical|Material|Minor|Scope limit)\s*\d+$/;

it("S3-T8: each severity count chip is a button at least 32 px tall", () => {
  const chips = within(draw()).getAllByRole("button", { name: COUNT });
  expect(chips).toHaveLength(4);
  for (const chip of chips) expect(chip.className).toMatch(/(^|\s)min-h-8(\s|$)/);
});

it("S3-T8: the status block takes its own line, so the count chips wrap beneath it", () => {
  const tile = draw();
  const status = tile.querySelector("[data-clearance]") as HTMLElement;
  const group = within(tile).getByRole("group", { name: "Gaps by severity" });
  const row = group.parentElement as HTMLElement;
  expect(row.className).toMatch(/(^|\s)flex-wrap(\s|$)/);
  const block = [...row.children].find((child) => child.contains(status)) as HTMLElement;
  expect(block.className).toMatch(/(^|\s)w-full(\s|$)/);
  expect(block.className).toMatch(/(^|\s)min-w-0(\s|$)/);
});

it("S3-T8: the status chip does not shrink and its words wrap beside or below it", () => {
  renderValidationSlots(scoped());
  const status = screen
    .getByRole("region", { name: "Clearance" })
    .querySelector("[data-clearance]") as HTMLElement;
  expect(status.className).toMatch(/(^|\s)shrink-0(\s|$)/);
  expect(status.parentElement?.className).toMatch(/(^|\s)flex-wrap(\s|$)/);
  const scope = within(status.parentElement as HTMLElement).getByText("over the evaluated set");
  expect(scope.className).toMatch(/(^|\s)min-w-0(\s|$)/);
  expect(scope.className).toMatch(/(^|\s)basis-\S+/);
});
