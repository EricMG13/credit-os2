// C-S2-I2 (C-O20, C-S2-18 revised; ruling 2026-12-01-lead-less-prose): in each module page whose
// slots draw findings through FindingParagraph, a paragraph with no `Lead:` line is drawn in full,
// never behind a <details> or a control named by its section heading. A paragraph with a `Lead:`
// line shows the lead and its own "Read more".
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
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
  expect(screen.queryByRole("button", { name: heading })).toBeNull();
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

it("CP-2G: a lead-less paragraph is drawn in full, and a led one opens with Read more", () => {
  page(
    "CP-2G",
    "Forward view",
    `${FOUND}### Key findings\n\nLead: Cash follows the stated case\nCash improves with higher receipts.\n\n### Against the view\n\nA receipts shortfall would reverse the case.\n`,
  );
  expectDrawnInFull("A receipts shortfall would reverse the case.", "Against the view");
  expect(screen.getByText("Cash follows the stated case")).toBeVisible();
  const body = screen.getByText("Cash improves with higher receipts.");
  expect(body).not.toBeVisible();
  const more = screen.getByRole("button", { name: "Read more" });
  expect(more).toHaveAttribute("aria-expanded", "false");
  fireEvent.click(more);
  expect(more).toHaveAttribute("aria-expanded", "true");
  expect(body).toBeVisible();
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

it("CP-2A: a led paragraph shows its lead and its own Read more", () => {
  page(
    "CP-2A",
    "Downside",
    `${FOUND}### Against the view\n\nLead: Outages deepen the shortfall\nA longer outage would deepen the shortfall.\n`,
  );
  expect(screen.getByText("Outages deepen the shortfall")).toBeVisible();
  const body = screen.getByText("A longer outage would deepen the shortfall.");
  expect(body).not.toBeVisible();
  expect(screen.queryByText("Against the view", { selector: "summary" })).toBeNull();
  const more = screen.getByRole("button", { name: "Read more" });
  fireEvent.click(more);
  expect(body).toBeVisible();
});
