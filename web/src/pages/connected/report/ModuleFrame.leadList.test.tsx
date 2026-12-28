// Under docs/rulings/2026-12-08-shaped-credit-narrative.md (amends D-34 & G-4): both Lead-line
// and lead-less paragraphs render openly in written order and numbering with no "Read more" and no
// "Show N more" collapses; Bottom line renders open in header + Continuation, never in <ol>.
import { cleanup, render, screen, within } from "@testing-library/react";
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
  // ruling 22: numbered "1." "2." "3." in written order
  expect(t.indexOf("1.")).toBeLessThan(t.indexOf("2."));
  expect(t).toContain("3.");
  // 2026-12-08 ruling: Lead and supporting text render openly with no Read more collapse
  expect(within(region).getByText("Body of B.")).toBeVisible();
  expect(within(region).queryByRole("button", { name: "Read more" })).toBeNull();
});

it("draws a mixed fixed Findings slot in written order", () => {
  page("CP-5", "Evidence validation", ["Plain bottom."], MIXED);
  const region = screen.getByRole("region", { name: "Findings" });
  inOrder(region);
  expect(within(region).getByText("Body of B.")).toBeVisible();
  expect(within(region).queryByRole("button", { name: "Read more" })).toBeNull();
});

const FIVE = [1, 2, 3, 4, 5].map((n) => `Lead: Claim number ${String(n)}\nBody ${String(n)}.`);

// ruling 18 revised + 2026-12-08 ruling: all five draw openly with no Read more and no Show N more
it("draws every lead and supporting body openly with no Read more and no Show N more", () => {
  page("CP-2", "Fundamental credit", ["Plain bottom."], FIVE);
  const region = keyRegion();
  for (const n of [1, 2, 3, 4, 5]) {
    expect(within(region).getByText(`Claim number ${String(n)}`)).toBeVisible();
    expect(within(region).getByText(`Body ${String(n)}.`)).toBeVisible();
  }
  expect(within(region).queryByText(/Show \d+ more/)).toBeNull();
  expect(within(region).queryByRole("button", { name: "Read more" })).toBeNull();
});

it("draws LeadFindings openly for a run that holds no trace for the lines", () => {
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
  expect(screen.getByText("Claim 1")).toBeVisible();
  expect(screen.getByText("Body 1.")).toBeVisible();
  expect(screen.getByText("Claim 2")).toBeVisible();
  expect(screen.getByText("Body 2.")).toBeVisible();
  expect(screen.queryByRole("button", { name: "Read more" })).toBeNull();
  expect(document.querySelectorAll("[aria-disabled='true']")).toHaveLength(2);
});

it("draws a mixed Bottom line openly in written order without wrapping in a leads list", () => {
  page(
    "CP-2",
    "Fundamental credit",
    ["Lead: Lead X\nBody X.", "Plain Y claim.", "Lead: Lead Z\nBody Z."],
    ["Plain K."],
  );
  const header = screen.getByRole("region", { name: "Fundamental credit" });
  const t = header.textContent;
  const at = ["Lead X", "Body X.", "Plain Y claim.", "Lead Z", "Body Z."].map((x) => t.indexOf(x));
  expect(at.every((i) => i >= 0)).toBe(true);
  expect(at).toEqual([...at].sort((a, b) => a - b));
  expect(document.querySelector('[aria-label="Bottom line, leads"]')).toBeNull();
  expect(within(header).queryByRole("button", { name: "Read more" })).toBeNull();
  expect(within(header).queryByText("Read on")).toBeNull();
});
