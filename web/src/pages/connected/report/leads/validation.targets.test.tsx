import path from "node:path";
import { cleanup, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { fixtureEntry } from "./markdown.fixture";
import { renderValidationSlots } from "./validation.fixture";

afterEach(cleanup);

const draw = () => {
  renderValidationSlots(
    fixtureEntry("CP-5", path.resolve(import.meta.dirname, "fixtures", "cp5_tdg_replay.md")),
  );
  return screen.getByRole("region", { name: "Clearance" });
};

const COUNT = /^(?:Critical|Material|Minor|Scope limit)\s*\d+$/;

it("S3-T8: each severity count chip is a button at least 32 px tall", () => {
  const chips = within(draw()).getAllByRole("button", { name: COUNT });
  expect(chips).toHaveLength(4);
  for (const chip of chips) expect(chip.className).toMatch(/(^|\s)min-h-8(\s|$)/);
});

it("S3-T8: the status and its words sit on their own line, never squeezed by the count chips", () => {
  const tile = draw();
  const status = tile.querySelector("[data-clearance]") as HTMLElement;
  const group = within(tile).getByRole("group", { name: "Gaps by severity" });
  const row = group.parentElement as HTMLElement;
  expect(row.className).toMatch(/(^|\s)flex-wrap(\s|$)/);
  expect(row.contains(status)).toBe(true);
  // the status block takes the full line, so the chips wrap beneath it
  const block = [...row.children].find((child) => child.contains(status)) as HTMLElement;
  expect(block.className).toMatch(/(^|\s)w-full(\s|$)/);
  // the chip's wrapper does not shrink; its words may wrap but keep a basis
  expect(status.className).toMatch(/(^|\s)shrink-0(\s|$)/);
  const scope = status.parentElement?.querySelector("p") as HTMLElement;
  expect(scope.className).toMatch(/(^|\s)min-w-0(\s|$)/);
  expect(scope.className).toMatch(/(^|\s)basis-\S+/);
});
