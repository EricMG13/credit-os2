// G-28 on Financial foundation: the chips offer the kinds the run holds, and the cards that follow
// them (Cash conversion, Capital structure) read the periods of the selected kind only.
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { renderModulePage } from "../../answerKey.fixture";
import { ltmCp1 } from "../fixtures/mutations";
import { cp1Entry } from "../fixtures/load";
import { entryOfKind, heldKinds } from "./periodKind";

afterEach(cleanup);

const kindChips = () => screen.queryAllByRole("radio", { name: /^(FY|LTM|Quarter)$/ });

it("a run holding FY and LTM offers both chips, FY selected, and reads YoY", () => {
  renderModulePage("CP-1", "Financial foundation", ltmCp1());
  expect(kindChips().map((chip) => chip.textContent)).toEqual(["FY", "LTM"]);
  expect(kindChips()[0]).toHaveAttribute("aria-checked", "true");
  expect(screen.getAllByText("YoY").length).toBeGreaterThan(0);
});

it("choosing LTM selects it and the cards follow: the FY ladder gives way to the empty rule", () => {
  renderModulePage("CP-1", "Financial foundation", ltmCp1());
  const card = () => document.getElementById("module-slot-cash-conversion");
  expect(card()?.textContent).not.toMatch(/no last-twelve-months figures/);
  fireEvent.click(kindChips()[1] as HTMLElement);
  expect(kindChips()[1]).toHaveAttribute("aria-checked", "true");
  expect(kindChips()[0]).toHaveAttribute("aria-checked", "false");
  expect(
    within(card() as HTMLElement).getByText(/states no last-twelve-months figures/),
  ).toBeVisible();
});

it("the view of one kind keeps the periods of that kind and no other", () => {
  const entry = ltmCp1();
  expect(heldKinds(entry)).toEqual(["FY", "LTM"]);
  const labels = (kind: "FY" | "LTM") =>
    entryOfKind(entry, kind)
      .sections.flatMap(({ blocks }) => blocks)
      .flatMap((block) => (block.type === "table" ? block.rows.map((row) => row.cells[0]) : []));
  expect(labels("FY")).not.toContain("LTM Dec-2024");
  expect(labels("LTM")).toContain("LTM Dec-2024");
  expect(labels("LTM")).not.toContain("FY2024");
});

it("a run holding one kind is drawn as it is: one chip, selected", () => {
  renderModulePage("CP-1", "Financial foundation", cp1Entry());
  expect(kindChips().map((chip) => chip.textContent)).toEqual(["FY"]);
  expect(kindChips()[0]).toHaveAttribute("aria-checked", "true");
});
