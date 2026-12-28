// Answer key S2 T7 (G-18): grey empty squares become a bullet or icon. No empty hatched square is
// used as a marker; each marker is a [data-bullet] element hidden from assistive technology.
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import type { OutputEntry, PublishedRun, Section, Snapshot } from "../publishedReport";
import type { ReportView } from "../reportView";
import { Modules } from "./Modules";
import { GapSentence } from "./overview/Tile";

afterEach(cleanup);

const SQUARE = ".gap-hatch.size-3, .gap-hatch.size-4, .gap-hatch.size-7";
const LIMIT = "Leverage could not be tested for the prior year.";

function modulePage() {
  const text = (line: number, value: string) => ({
    type: "text" as const,
    line,
    end: line,
    text: value,
  });
  const sections: Section[] = [
    { heading: "Findings", level: 2, line: 1, blocks: [] },
    { heading: "Limitations", level: 3, line: 2, blocks: [text(3, LIMIT)] },
  ];
  const entry = {
    selected: true,
    output: { id: "r/CP-X1.md", module: "CP-X1", label: "a", href: "", sha256: "a".repeat(64) },
    sections,
  } as unknown as OutputEntry;
  const view = {
    entries: [entry],
    modules: [{ id: "CP-X1", name: "Credit screening", state: "Delivered", outputs: [entry] }],
    catalogue: undefined,
    lead: undefined,
    models: [],
  } as unknown as ReportView;
  const run = { folder: "r", issuer: "Issuer", asOf: "2026-10-31", pathway: null } as PublishedRun;
  const { container } = render(
    <Modules snapshot={{ chips: {} } as Snapshot} run={run} view={view} module="CP-X1" />,
  );
  return container;
}

it("GapSentence: a bullet, not a hatched square; text as written", () => {
  const { container } = render(<GapSentence>Not supplied by the issuer.</GapSentence>);
  expect(container.querySelector(SQUARE)).toBeNull();
  const marker = container.querySelector("[data-bullet]");
  expect(marker).not.toBeNull();
  expect(marker?.getAttribute("aria-hidden")).toBe("true");
  expect(screen.getByText("Not supplied by the issuer.")).toBeVisible();
});

// G-8 (controller amendment, T15): module limitations are no longer drawn on the page; they are
// read in the header's source icon. The key's rule (no hatched square, text exactly as written)
// now holds on that surface.
it("module Limitations: no hatched square; text as written in the header's source pane", () => {
  const page = modulePage();
  expect(screen.queryByRole("region", { name: "Limitations of this module" })).toBeNull();
  expect(within(page).queryByText(LIMIT)).toBeNull();
  expect(page.querySelector(SQUARE)).toBeNull();
  const header = screen.getByRole("region", { name: "Credit screening" });
  fireEvent.click(within(header).getByRole("button", { name: "Sources · 1 limitation" }));
  const dialog = screen.getByRole("dialog");
  expect(within(dialog).getByText(LIMIT)).toBeVisible();
  expect(dialog.querySelector(SQUARE)).toBeNull();
});
