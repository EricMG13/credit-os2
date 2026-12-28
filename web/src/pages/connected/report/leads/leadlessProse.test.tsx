// Under docs/rulings/2026-12-08-shaped-credit-narrative.md (amending D-34 & G-4): in each module
// page whose slots draw findings through FindingParagraph, both lead-less paragraphs and paragraphs
// with a Lead line render openly via ShapedNarrative (no zero-line "Read more" or <details>).
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { Modules } from "../Modules";
import { leadProps, markdownHandoff } from "./lead.fixture";

afterEach(cleanup);

function page(module: string, name: string, markdown: string) {
  const output = markdownHandoff(module, markdown);
  const { run, snapshot, view } = leadProps(output);
  render(
    <Modules
      run={run}
      snapshot={{ ...snapshot, chips: {} }}
      module={module}
      view={{ ...view, modules: [{ id: module, name, state: "Delivered", outputs: [output] }] }}
    />,
  );
}

function expectDrawnInFull(text: string, heading: string, headed = true) {
  const paragraph = screen.getByText(text);
  expect(paragraph).toBeVisible();
  expect(paragraph.closest("details")).toBeNull();
  expect(
    screen.queryAllByRole("button", { name: heading }).filter((button) => !button.closest("nav")),
  ).toEqual([]);
  expect(screen.queryByText(heading, { selector: "summary" })).toBeNull();
  // The section heading stays drawn, as a plain heading above its paragraphs.
  if (headed) expect(screen.getByRole("heading", { name: heading })).toBeVisible();
}

const FOUND = "## Findings\n\n### Bottom line\n\nA synthetic bottom line.\n\n";

it("CP-1A: a lead-less paragraph is drawn in full", () => {
  page(
    "CP-1A",
    "Business",
    `${FOUND}### Transaction summary and new debt issues\n\nA USD 3,000 million secured issue funded the dividend.\n`,
  );
  expectDrawnInFull(
    "A USD 3,000 million secured issue funded the dividend.",
    "Transaction summary and new debt issues",
  );
});

it("CP-2G: both lead-less and led paragraphs render openly without Read more", () => {
  page(
    "CP-2G",
    "Forward view",
    `${FOUND}### Key findings\n\nLead: Cash follows the stated case\nCash improves with higher receipts.\n\n### Against the view\n\nA receipts shortfall would reverse the case.\n`,
  );
  expectDrawnInFull("A receipts shortfall would reverse the case.", "Against the view");
  expect(screen.getByText("Cash follows the stated case")).toBeVisible();
  expect(screen.getByText("Cash improves with higher receipts.")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Read more" })).toBeNull();
});

it("CP-2A: a lead-less paragraph is drawn in full", () => {
  page(
    "CP-2A",
    "Downside",
    `${FOUND}### Against the view\n\nA longer outage would deepen the shortfall.\n`,
  );
  expectDrawnInFull("A longer outage would deepen the shortfall.", "Against the view");
});

it("CP-2: a lead-less paragraph is drawn in full under its section heading", () => {
  page(
    "CP-2",
    "Fundamental credit",
    `${FOUND}### Against the view\n\nA funding gap would weaken the credit.\n`,
  );
  expectDrawnInFull("A funding gap would weaken the credit.", "Against the view");
});

it("CP-2: a lead-less outlook paragraph is drawn in full", () => {
  page(
    "CP-2",
    "Fundamental credit",
    `${FOUND}### Outlook and qualitative downside\n\nOver the next 12 months to 24 months, funding matters.\n`,
  );
  // The outlook slot places paragraphs by horizon card, so no section heading is drawn there.
  expectDrawnInFull(
    "Over the next 12 months to 24 months, funding matters.",
    "Outlook and qualitative downside",
    false,
  );
});

it("CP-1 (financial foundation template): two lead-less paragraphs are drawn in full", () => {
  page(
    "CP-1",
    "Financial foundation",
    `${FOUND}### Contrary evidence and what would change the view\n\nA refinancing would change the view.\n\nA covenant reset would change the view.\n`,
  );
  const heading = "Contrary evidence and what would change the view";
  expectDrawnInFull("A refinancing would change the view.", heading);
  expectDrawnInFull("A covenant reset would change the view.", heading);
});

it("CP-2G: two lead-less sections each keep their own heading", () => {
  page(
    "CP-2G",
    "Forward view",
    `${FOUND}### Key findings\n\nCash follows the stated case.\n\n### Against the view\n\nA receipts shortfall would reverse the case.\n`,
  );
  expectDrawnInFull("Cash follows the stated case.", "Key findings");
  expectDrawnInFull("A receipts shortfall would reverse the case.", "Against the view");
});

it("CP-2A: a led paragraph renders its lead and supporting body openly with no Read more", () => {
  page(
    "CP-2A",
    "Downside",
    `${FOUND}### Against the view\n\nLead: Outages deepen the shortfall\nA longer outage would deepen the shortfall.\n`,
  );
  expect(screen.getByText("Outages deepen the shortfall")).toBeVisible();
  expect(screen.getByText("A longer outage would deepen the shortfall.")).toBeVisible();
  expect(screen.queryByText("Against the view", { selector: "summary" })).toBeNull();
  expect(screen.queryByRole("button", { name: "Read more" })).toBeNull();
});
