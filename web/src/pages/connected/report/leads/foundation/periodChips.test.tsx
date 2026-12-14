// G-28 on Financial foundation: the chips offer the kinds the run holds, and the cards that follow
// them (Cash conversion, Capital structure) read the periods of the selected kind only.
import { cleanup, fireEvent, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { renderModulePage } from "../../answerKey.fixture";
import { ltmCp1 } from "../fixtures/mutations";
import { cp1Entry } from "../fixtures/load";
import { entryOfKind, heldKinds } from "./periodKind";

afterEach(cleanup);

const kindChips = () => screen.queryAllByRole("radio", { name: /^(FY|LTM|Quarter)$/ });

it("a run holding FY and LTM offers both chips, FY selected, with no caption of its own", () => {
  renderModulePage("CP-1", "Financial foundation", ltmCp1());
  expect(kindChips().map((chip) => chip.textContent)).toEqual(["FY", "LTM"]);
  expect(kindChips()[0]).toHaveAttribute("aria-checked", "true");
  // §1.9.2: the comparator reaches the change badges only, never a caption of its own.
  expect(screen.queryByText(/Changes compare/)).toBeNull();
});

it("choosing LTM selects it and a card with no LTM figures is not drawn at all (§1.9.6)", () => {
  renderModulePage("CP-1", "Financial foundation", ltmCp1());
  expect(screen.getByRole("region", { name: "Cash conversion" })).toBeVisible();
  fireEvent.click(kindChips()[1] as HTMLElement);
  expect(kindChips()[1]).toHaveAttribute("aria-checked", "true");
  expect(kindChips()[0]).toHaveAttribute("aria-checked", "false");
  // No region, no card element, no placeholder words.
  expect(screen.queryByRole("region", { name: "Cash conversion" })).toBeNull();
  expect(document.getElementById("module-slot-cash-conversion")).toBeNull();
  expect(document.body.textContent).not.toMatch(/states no .* figures/);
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

it("gives the capital structure table a full bento row", () => {
  renderModulePage("CP-1", "Financial foundation", cp1Entry());
  expect(document.getElementById("module-slot-debt-stack")?.parentElement).toHaveClass(
    "col-span-12",
  );
});
