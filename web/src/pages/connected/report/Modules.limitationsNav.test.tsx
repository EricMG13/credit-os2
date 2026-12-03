// R4-report (R2 A4 P3): "On this page" lists Limitations only when the Limitations tile is drawn.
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

it("every navigator entry has its anchor on the page", () => {
  const sections: Section[] = [
    { heading: "Findings", level: 2, line: 1, blocks: [] },
    { heading: "Bottom line", level: 3, line: 2, blocks: [text(3, "Leverage is stable.")] },
    {
      heading: "Limitations",
      level: 3,
      line: 5,
      blocks: [text(6, "The 2024 accounts are unaudited.")],
    },
  ];
  const entry = {
    selected: true,
    output: { id: "r/CP-XX.md", module: "CP-XX", label: "a", href: "", sha256: "a".repeat(64) },
    sections,
  } as unknown as OutputEntry;
  const view = {
    entries: [entry],
    modules: [{ id: "CP-XX", name: "Credit screening", state: "Delivered", outputs: [entry] }],
    catalogue: undefined,
    lead: undefined,
    models: [],
  } as unknown as ReportView;
  const run = { folder: "r", issuer: "Issuer", asOf: "2026-10-31", pathway: null } as PublishedRun;
  render(<Modules snapshot={{ chips: {} } as Snapshot} run={run} view={view} module="CP-XX" />);
  const listed =
    screen.queryAllByRole("link", { name: "Limitations" }).length +
      screen.queryAllByRole("button", { name: "Limitations" }).length >
    0;
  const anchored = document.getElementById("module-limitations") !== null;
  expect({ listed, anchored }).toEqual({ listed: anchored, anchored });
});
