import { expect, it } from "vitest";
import type { ModuleSlot } from "../types";
import { unfilledSlotRows } from "./unfilledSlots";

const funding: ModuleSlot = {
  id: "funding",
  title: "Funding",
  label: "Funding gap",
  size: "list", // G-6
  read: () => null,
};
const debt: ModuleSlot = {
  id: "debt",
  title: "Debt",
  label: "Debt stack",
  size: "list", // G-6
  read: () => null,
};

it("lists a slot that read nothing as an unfilled-slot row", () => {
  expect(
    unfilledSlotRows("CP-1", [
      { slot: funding, filled: null },
      { slot: debt, filled: { content: "x", sectionLines: [] } },
    ]),
  ).toEqual([
    {
      kind: "unfilled-slot",
      module: "CP-1",
      severity: null,
      reason: "Funding gap: not in this run",
      dedupKey: "CP-1|unfilled-slot|funding",
    },
  ]);
});

it("lists nothing when every slot is filled", () => {
  expect(
    unfilledSlotRows("CP-1", [
      { slot: funding, filled: { content: "x", sectionLines: [] } },
      { slot: debt, filled: { content: "y", sectionLines: [] } },
    ]),
  ).toEqual([]);
});
