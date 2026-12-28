import { vi } from "vitest";
import type { OutputEntry, PublishedRun, Snapshot, Table } from "../../publishedReport";
import type { ReportView } from "../../reportView";
import { sectionsOf } from "./markdown.fixture";
import type { LeadProps } from "./types";

/** For tests only: a lead's markdown handoff entry. */
export function markdownHandoff(
  module: string,
  markdown: string,
  output: Partial<OutputEntry["output"]> = {},
): OutputEntry {
  return {
    output: {
      module,
      id: `run/${module}`,
      label: module,
      sha256: "h",
      href: `${module}.md`,
      ...output,
    },
    sections: sectionsOf(markdown),
    selected: true,
  };
}

/** For tests only: finds the line number of the first table under `heading` in markdown. */
export function tableLineOf(markdown: string, heading: string) {
  const section = sectionsOf(markdown).find((item) => item.heading === heading);
  const block = section?.blocks.find((item) => item.type === "table");
  if (!block) throw new Error(`no table under ${heading}`);
  return block.line;
}

/** For tests only: measure every figure box as `width` px wide (jsdom has no layout). */
export function measuredAs(width: number) {
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
  vi.spyOn(HTMLElement.prototype, "getBoundingClientRect").mockReturnValue({ width } as DOMRect);
}

/** For tests only: a lead's props for one module output, with the run's other outputs and models. */
export function leadProps(
  entry: OutputEntry,
  others: OutputEntry[] = [],
  models: unknown[] = [],
): LeadProps {
  return {
    snapshot: {} as Snapshot,
    run: { folder: "run" } as PublishedRun,
    view: { entries: [entry, ...others], models } as unknown as ReportView,
    entry,
    entryIndex: 0,
  };
}

/** For tests only: a section holding one table. */
export const tableSection = (heading: string, at: Table, level = 3) => ({
  heading,
  level,
  line: at.line - 1,
  blocks: [at],
});

/** For tests only: the `## Findings` and `### Bottom line` a module writes first. */
export function bottomLine(text: string, line = 2) {
  return [
    { heading: "Findings", level: 2, line: line - 1, blocks: [] },
    {
      heading: "Bottom line",
      level: 3,
      line,
      blocks: [{ type: "text" as const, line: line + 1, end: line + 1, text }],
    },
  ];
}

export const EVENT_HEADERS = [
  "Event date",
  "Date precision",
  "Published",
  "Event",
  "Status",
  "Source",
  "Credit relevance",
];
