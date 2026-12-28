// E-RP-08 (redo D-1): the capital-structure ladder names its period compactly; Northbridge's
// handoff writes FY2024 (answer key written by hand from proof/handoffs/CP-1.md).
import { cleanup, render, screen } from "@testing-library/react";
import path from "node:path";
import { afterEach, expect, it } from "vitest";
import type { OutputEntry } from "../../../publishedReport";
import { fixtureEntry } from "../markdown.fixture";
import { leadProps } from "../lead.fixture";
import { CapitalLadder } from "./DebtStack";

afterEach(cleanup);

const HANDOFF = path.resolve(import.meta.dirname, "../../../../../../../proof/handoffs/CP-1.md");

it("draws the ladder's date as FY24, not FY2024", () => {
  const plain = fixtureEntry("CP-1", HANDOFF);
  const stack = plain.sections
    .flatMap((section) => section.blocks)
    .find((block) => block.type === "table" && block.headers[0] === "Facility");
  if (stack?.type !== "table") throw new Error("no debt stack");
  const columns = { label: 0, rank: 1, secured: 2, amount: 3, leverage: 4 };
  const chart = { title: "Debt stack", kind: "stack", unit: "US$m", table: stack.line, ...columns };
  const entry = fixtureEntry("CP-1", HANDOFF, {
    charts: [chart] as OutputEntry["output"]["charts"],
  });
  render(<CapitalLadder lead={leadProps(entry)} />);
  expect(screen.getByText("Cash and net debt as of FY24")).toBeVisible();
});
