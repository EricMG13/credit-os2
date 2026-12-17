// S2 answer key T9b (G-9): Overview's Confidence cell draws the ring gauge, not the 0-100 bar.
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import type { OutputEntry, PublishedRun, Section, Snapshot } from "../../publishedReport";
import type { ReportView } from "../../reportView";
import { CallRow } from "./CallRow";

afterEach(cleanup);

let line = 0;
const text = (heading: string, ...paragraphs: string[]): Section => ({
  heading,
  level: 3,
  line: (line += 1),
  blocks: paragraphs.map((paragraph) => ({
    type: "text" as const,
    line: (line += 1),
    end: line,
    text: paragraph,
  })),
});

function entry(
  module: string,
  sections: Section[],
  extra: Partial<OutputEntry["output"]> = {},
): OutputEntry {
  return {
    output: {
      id: `${module}-1`,
      module,
      label: module,
      href: `${module}.md`,
      sha256: "a".repeat(64),
      ...extra,
    },
    sections: [
      { heading: module, level: 1, line: (line += 1), blocks: [] },
      { heading: "Findings", level: 2, line: (line += 1), blocks: [] },
      ...sections,
    ],
    selected: true,
  };
}

const run = {
  folder: "run-1",
  issuer: "Northbridge",
  title: "Full credit assessment",
  period: "FY2025",
  asOf: "2026-03-31",
  pathway: null,
  modules: {},
  changes: { first_run: true },
} as unknown as PublishedRun;
const snapshot = { workspace: { runs: {} } } as unknown as Snapshot;

function view(entries: OutputEntry[], lead?: OutputEntry): ReportView {
  return {
    folder: run.folder,
    entries,
    lead,
    modules: entries.map(({ output }) => ({
      id: output.module,
      name: output.module,
      state: "Delivered",
      outputs: [],
    })),
    models: [],
    catalogue: undefined,
  } as unknown as ReportView;
}

/** The run as a verified publication whose published lead is the entry's first bottom-line paragraph. */
function on(lead: OutputEntry, base: PublishedRun = run): PublishedRun {
  const block = lead.sections
    .find((section) => section.heading === "Bottom line")
    ?.blocks.find((item) => item.type === "text");
  if (block?.type !== "text") throw new Error("fixture: the lead has no bottom-line paragraph");
  return {
    ...base,
    publicationVerified: true,
    lead: {
      module: lead.output.module,
      output: lead.output.id,
      sha256: lead.output.sha256,
      line: block.line,
      text: block.text,
    },
  };
}

function tile(lead: OutputEntry, others: OutputEntry[] = []) {
  render(<CallRow snapshot={snapshot} run={on(lead)} view={view([lead, ...others], lead)} />);
  return screen.getByRole("region", { name: "Confidence" });
}

it("draws a ring with the score inside, in the band's colour, and no bar or scale", () => {
  const lead = entry("CP-2", [text("Bottom line", "The view.")], {
    confidence: { value: 53, band: "Low" },
  });
  const second = entry("CP-3", [text("Bottom line", "Pick.")], {
    confidence: { value: 56, band: "Low" },
  });
  const region = tile(lead, [second]);
  const meter = within(region).getByRole("meter");
  expect(meter).toHaveAttribute("aria-valuenow", "53");
  expect(meter).toHaveAttribute("aria-valuemin", "0");
  expect(meter).toHaveAttribute("aria-valuemax", "100");
  const gauge = region.querySelector("[data-gauge]");
  expect(gauge).toHaveTextContent("53");
  expect(region.querySelector("[data-gauge] svg [data-arc]")).toHaveClass("stroke-pastel-red-ink");
  expect(within(region).getByText("Low")).toBeVisible();
  expect(within(region).getByText("Fundamental credit")).toBeVisible();
  expect(within(region).getByText("Security selection 56 · Low")).toBeVisible();
  expect(within(region).queryByText("100")).toBeNull();
  expect(within(region).queryByText(/\/\s*100/)).toBeNull();
  expect(region.querySelector("circle[data-second]")).toBeNull();
  expect(region.querySelector('[role="img"]')).toBeNull();
});

it("U17-01 links each written confidence score to its own inputs", () => {
  const inputs = (headingLine: number, inputLine: number, written: string): Section => ({
    heading: "Confidence inputs",
    level: 3,
    line: headingLine,
    blocks: [{ type: "text", line: inputLine, end: inputLine, text: written }],
  });
  const credit = entry(
    "CP-2",
    [text("Bottom line", "The view."), inputs(30, 32, "Inputs.")],
    { confidence: { value: 53, band: "Low" } },
  );
  const selection = entry(
    "CP-3",
    [text("Bottom line", "Pick."), inputs(70, 72, "Inputs for selection.")],
    { confidence: { value: 56, band: "Low" }, sha256: "b".repeat(64) },
  );

  const confidence = within(tile(credit, [selection]));
  const ring = confidence.getByRole("meter");
  expect(ring).toHaveAttribute("aria-valuenow", "53");
  const second = confidence.getByText("Security selection 56 · Low", { exact: true });
  const primarySource = confidence.getByRole("link", { name: "Source for the confidence score" });
  const primaryHref = `/report/run-1#evidence/CP-2-1~${"a".repeat(64)}-32`;
  expect(primarySource).toHaveAttribute("href", primaryHref);
  expect(primarySource.closest("[data-trace-item]")).toContainElement(ring);
  expect(primarySource.closest("[data-trace-item]")).not.toContainElement(second);

  const secondaryHref = `/report/run-1#evidence/CP-3-1~${"b".repeat(64)}-72`;
  const links = confidence.getAllByRole("link");
  expect(links.map((link) => link.getAttribute("href"))).toContain(secondaryHref);
  const secondarySource = links.find((link) => link.getAttribute("href") === secondaryHref);
  expect(secondarySource).toBeVisible();
  expect(secondarySource).toHaveAccessibleName();
  expect(secondarySource?.closest("[data-trace-item]")).toContainElement(second);
  expect(secondarySource?.closest("[data-trace-item]")).not.toContainElement(ring);
});

it("colours a high band green and shows no second line when no second module exists", () => {
  const lead = entry("CP-2", [text("Bottom line", "The view.")], {
    confidence: { value: 89, band: "High" },
  });
  const region = tile(lead);
  expect(region.querySelector("[data-gauge] svg [data-arc]")).toHaveClass(
    "stroke-pastel-green-ink",
  );
  expect(within(region).queryByText(/Security selection/)).toBeNull();
});

it("says when the second module recorded no score", () => {
  const lead = entry("CP-2", [text("Bottom line", "The view.")], {
    confidence: { value: 53, band: "Low" },
  });
  const selection = entry("CP-3", [
    text("Bottom line", "Pick."),
    text("Confidence inputs", "Inputs for selection."),
  ]);
  const region = tile(lead, [selection]);
  expect(within(region).getByText("Security selection: no score recorded")).toBeVisible();
  expect(
    within(region).queryByRole("link", { name: /security selection confidence score/iu }),
  ).toBeNull();
});

it("says so, and draws no gauge, when the lead has no score", () => {
  const lead = entry("CP-2", [text("Bottom line", "The view.")]);
  const region = tile(lead);
  expect(
    within(region).getByText("No confidence score was recorded for this credit view."),
  ).toBeVisible();
  expect(region.querySelector("[data-gauge]")).toBeNull();
});
