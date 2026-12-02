// G-4: the lead list is drawn only where every paragraph of the section carries a Lead line, at
// most three leads open; a mixed section is drawn as written.
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { RunContext } from "@/pages/library/parts/RunContext";
import type { OutputEntry, PublishedRun, Section, Snapshot } from "../publishedReport";
import type { ReportView } from "../reportView";
import type { leadFor } from "./leads";
import { LeadFindings } from "./ModuleFrame";
import { Modules } from "./Modules";

// CP-2 is drawn as a plain module (no lead); CP-5 keeps its real fixed Findings slot.
vi.mock("./leads", async (original) => {
  const actual = await original<Record<string, unknown> & { leadFor: typeof leadFor }>();
  return {
    ...actual,
    leadFor: (id: string, p?: string | null) => (id === "CP-2" ? undefined : actual.leadFor(id, p)),
  };
});

afterEach(cleanup);

const text = (line: number, value: string) => ({
  type: "text" as const,
  line,
  end: line,
  text: value,
});

function page(module: string, name: string, bottom: string[], findings: string[]) {
  const sections: Section[] = [
    { heading: "Findings", level: 2, line: 1, blocks: [] },
    {
      heading: "Bottom line",
      level: 3,
      line: 2,
      blocks: bottom.map((value, at) => text(3 + at, value)),
    },
    {
      heading: "Key findings",
      level: 3,
      line: 20,
      blocks: findings.map((value, at) => text(21 + at, value)),
    },
  ];
  const entry = {
    selected: true,
    output: { id: `r/${module}.md`, module, label: "a", href: "", sha256: "a".repeat(64) },
    sections,
  } as unknown as OutputEntry;
  const view = {
    entries: [entry],
    modules: [{ id: module, name, state: "Delivered", outputs: [entry] }],
    catalogue: undefined,
    lead: undefined,
    models: [],
  } as unknown as ReportView;
  const run = { folder: "r", issuer: "Issuer", asOf: "2026-10-31", pathway: null } as PublishedRun;
  render(<Modules snapshot={{ chips: {} } as Snapshot} run={run} view={view} module={module} />);
}

const keyRegion = () => screen.getByRole("region", { name: "Key findings" });

const MIXED = ["Plain A claim.", "Lead: Lead B\nBody of B.", "Plain C claim."];

function inOrder(root: HTMLElement) {
  const t = root.textContent;
  const at = ["Plain A claim.", "Lead B", "Plain C claim."].map((s) => t.indexOf(s));
  expect(at.every((i) => i >= 0)).toBe(true);
  expect(at).toEqual([...at].sort((a, b) => a - b));
  return t;
}

it("draws a mixed Key findings section in written order and numbering", () => {
  page("CP-2", "Fundamental credit", ["Plain bottom."], MIXED);
  const region = keyRegion();
  const t = inOrder(region);
  expect(t.indexOf("01")).toBeLessThan(t.indexOf("02"));
  expect(t).toContain("03");
  expect(within(region).queryByRole("button", { name: "Read more" })).toBeNull();
});

it("draws a mixed fixed Findings slot in written order", () => {
  page("CP-5", "Evidence validation", ["Plain bottom."], MIXED);
  const region = screen.getByRole("region", { name: "Findings" });
  inOrder(region);
  expect(within(region).queryByRole("button", { name: "Read more" })).toBeNull();
});

const FIVE = [1, 2, 3, 4, 5].map((n) => `Lead: Claim number ${String(n)}\nBody ${String(n)}.`);

it("draws three leads open and the rest behind Read more", () => {
  page("CP-2", "Fundamental credit", ["Plain bottom."], FIVE);
  const region = keyRegion();
  for (const n of [1, 2, 3])
    expect(within(region).getByText(`Claim number ${String(n)}`)).toBeVisible();
  expect(within(region).queryByText("Claim number 4")).toBeNull();
  expect(within(region).queryByText("Claim number 5")).toBeNull();
  fireEvent.click(within(region).getByRole("button", { name: "Read more" }));
  expect(within(region).getAllByText("Claim number 4").length).toBeGreaterThan(0);
  expect(within(region).getAllByText("Claim number 5").length).toBeGreaterThan(0);
});

it("opens Read more for a run that holds no trace for the lines", () => {
  const entry = {
    selected: true,
    output: { id: "r/CP-2.md", module: "CP-2", label: "a", href: "", sha256: "a".repeat(64) },
    sections: [],
  } as unknown as OutputEntry;
  const blocks = [1, 2].map((n) => text(10 + n, `Lead: Claim ${String(n)}\nBody ${String(n)}.`));
  render(
    <RunContext.Provider value={{ traces: {}, open: () => undefined }}>
      <LeadFindings blocks={blocks} entry={entry} folder="r" heading="Key findings" />
    </RunContext.Provider>,
  );
  fireEvent.click(screen.getByRole("button", { name: "Read more" }));
  expect(screen.getByText("Body 1.")).toBeVisible();
});

it("draws a mixed Bottom line as written, with no lead list", () => {
  page(
    "CP-2",
    "Fundamental credit",
    ["Lead: Lead X\nBody X.", "Plain Y claim.", "Lead: Lead Z\nBody Z."],
    ["Plain K."],
  );
  const t = document.body.textContent;
  const at = ["Lead X", "Plain Y claim.", "Lead Z"].map((x) => t.indexOf(x));
  expect(at.every((i) => i >= 0)).toBe(true);
  expect(at).toEqual([...at].sort((a, b) => a - b));
  expect(document.querySelector('[aria-label="Bottom line, leads"]')).toBeNull();
});
