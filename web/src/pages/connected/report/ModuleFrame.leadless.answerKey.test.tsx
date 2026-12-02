// S2 answer key T8: a paragraph with no Lead line is drawn as it was before T8.
import { cleanup, render, screen } from "@testing-library/react";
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

function page(paragraphs: string[], findings: string[] = []) {
  const sections: Section[] = [
    { heading: "Findings", level: 2, line: 1, blocks: [] },
    {
      heading: "Bottom line",
      level: 3,
      line: 2,
      blocks: paragraphs.map((value, at) => text(3 + at, value)),
    },
  ];
  if (findings.length > 0)
    sections.push({
      heading: "Key findings",
      level: 3,
      line: 20,
      blocks: findings.map((value, at) => text(21 + at, value)),
    });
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

it("a paragraph with no Lead line is drawn exactly as before T8", async () => {
  const region = page(
    ["The synthetic call is stable.", "A second paragraph with no lead."],
    ["Cover is adequate.", "Liquidity is ample."],
  );
  await expect(region.innerHTML).toMatchFileSnapshot(
    "./__snapshots__/ModuleFrame.leadless.answerKey.html",
  );
});
