// Ruling docs/rulings/2026-12-01-lead-less-prose.md, item 5 (a controller application of the
// owner's "keep the headline call visible"): a module whose opening Bottom line paragraph has no
// Lead line draws that paragraph open; one with a lead is unchanged, its lead opening to it.
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import type { OutputEntry, PublishedRun, Section, Snapshot } from "../publishedReport";
import type { ReportView } from "../reportView";
import { Modules } from "./Modules";

afterEach(cleanup);

const text = (line: number, value: string) => ({
  type: "text" as const,
  line,
  end: line,
  text: value,
});

function page(paragraphs: string[]) {
  const sections: Section[] = [
    { heading: "Findings", level: 2, line: 1, blocks: [] },
    {
      heading: "Bottom line",
      level: 3,
      line: 2,
      blocks: paragraphs.map((value, at) => text(3 + at, value)),
    },
  ];
  const entry = {
    selected: true,
    output: {
      id: "r/CP-L10.md",
      module: "CP-L10",
      label: "a",
      href: "",
      sha256: "a".repeat(64),
    },
    sections,
  } as unknown as OutputEntry;
  const view = {
    entries: [entry],
    modules: [{ id: "CP-L10", name: "Credit screening", state: "Delivered", outputs: [entry] }],
    catalogue: undefined,
    lead: undefined,
    models: [],
  } as unknown as ReportView;
  const run = { folder: "r", issuer: "Issuer", asOf: "2026-10-31", pathway: null } as PublishedRun;
  render(<Modules snapshot={{ chips: {} } as Snapshot} run={run} view={view} module="CP-L10" />);
  return screen.getByRole("region", { name: "Credit screening" });
}

it("draws a lead-less opening Bottom line paragraph open, as the module's call", () => {
  const header = page(["Leverage is stable and the covenant holds."]);
  expect(within(header).getByText("Leverage is stable and the covenant holds.")).toBeVisible();
  expect(within(header).queryByText("Bottom line", { selector: "summary" })).toBeNull();
});

it("keeps a paragraph with a lead behind its lead", () => {
  const header = page(["Lead: Leverage is stable\nThe covenant holds with room."]);
  // G-4: the lead is always open; "Read more" opens the paragraph.
  expect(within(header).getByText("Leverage is stable")).toBeVisible();
  expect(within(header).queryByText("The covenant holds with room.")).toBeNull();
  fireEvent.click(within(header).getByRole("button", { name: "Read more" }));
  expect(within(header).getByText("The covenant holds with room.")).toBeVisible();
});
