import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import type { OutputEntry, PublishedRun, Snapshot } from "../publishedReport";
import { evidencePath } from "../publishedReport";
import { ReportEvidence } from "./Evidence";
import type { ForecastModel } from "./ForecastRecord";

const sha = "a".repeat(64);
const entry: OutputEntry = {
  selected: true,
  output: { id: "case/CP-2.md", module: "CP-2", label: "CP-2", href: "CP-2.md", sha256: sha },
  sections: [
    {
      heading: "Key findings",
      level: 2,
      line: 3,
      blocks: [
        { type: "text", line: 4, end: 4, text: "Leverage rose to 5.1x.\nBasis: FY2024 reported" },
      ],
    },
    {
      heading: "Gaps",
      level: 2,
      line: 8,
      blocks: [
        {
          type: "table",
          line: 9,
          headers: ["Gap", "Severity"],
          rows: [
            { line: 10, cells: ["No facility schedule", "High"] },
            { line: 11, cells: ["No peer data", "Low"] },
          ],
        },
      ],
    },
  ],
};
const evidence: PublishedRun["evidence"] = {
  sources: [],
  unused: [
    { name: "spare.txt", type: "txt", documentDate: null, readBy: [], sha256: "f".repeat(64) },
  ],
  unrecorded: [],
  noSourcesModules: [],
  handoffs: [],
  zip: null,
  downloads: [],
  record: { hashes: [], instructions: [], calls: [], cap: null },
};
const run = { folder: "case", evidence } as unknown as PublishedRun;
const snapshot = {
  workspace: { runs: {}, outputs: {}, handoffs: {}, models: [] },
  chips: {
    "case/CP-2.md:4": [
      {
        label: "annual.pdf p. 84",
        quote: null,
        excerpt: "“Net debt to EBITDA was 5.1x.”",
        file: null,
        source: "annual.pdf p. 84",
        sha256: null,
        reason: null,
      },
    ],
  },
} as unknown as Snapshot;

function show(target: string) {
  return render(
    <ReportEvidence
      snapshot={snapshot}
      run={run}
      entries={[entry]}
      target={target}
      mode="synthetic"
    />,
  );
}
beforeEach(() => vi.stubGlobal("fetch", () => new Promise(() => {})));
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it("opens the claim and its source passage side by side, first, for an address from a trace control", () => {
  const address = evidencePath("case", entry, 4).split("#evidence/")[1] ?? "";
  show(address);
  const claim = screen.getByRole("region", { name: "The claim" });
  const source = screen.getByRole("region", { name: "The source" });
  expect(within(claim).getByText("Leverage rose to 5.1x.")).toBeVisible();
  expect(within(source).getByText("“Net debt to EBITDA was 5.1x.”")).toBeVisible();
  // The split comes before the handoff's own sections.
  const handoff = screen.getByRole("region", { name: "Fundamental credit handoff" });
  expect(claim.compareDocumentPosition(handoff) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(source.compareDocumentPosition(handoff) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
});

it("maps legacy High and Low gaps into the Trust severity counts", () => {
  show("summary");
  const counts = within(screen.getByLabelText("Gaps by severity"));
  expect(counts.getByText("Critical").closest("div")).toHaveTextContent("0");
  expect(counts.getByText("Material").closest("div")).toHaveTextContent("1");
  expect(counts.getByText("Minor").closest("div")).toHaveTextContent("1");
  expect(counts.getByText("Scope limit").closest("div")).toHaveTextContent("0");
  const gaps = within(screen.getByRole("region", { name: "Gaps summary" }));
  expect(gaps.getAllByRole("listitem").map((item) => item.textContent)).toEqual([
    "MaterialNo facility schedule",
    "MinorNo peer data",
  ]);
});

it("keeps four section addresses on the segmented control and preserves the module", () => {
  show("summary/CP-2");
  const nav = within(screen.getByRole("navigation", { name: "Evidence sections" }));
  for (const [name, href] of [
    ["Trust", "#evidence/trust/CP-2"],
    ["Find a figure", "#evidence/find/CP-2"],
    ["What's missing", "#evidence/missing/CP-2"],
    ["Audit", "#evidence/audit/CP-2"],
  ])
    expect(nav.getByRole("link", { name })).toHaveAttribute("href", href);
  expect(nav.getByRole("link", { name: "Trust" })).toHaveAttribute("aria-current", "page");
  expect(nav.getAllByRole("link")).toHaveLength(4);
});

it("keeps the supplied-but-unused file in its own group on the Sources tab", () => {
  show("sources");
  const unused = within(screen.getByRole("table", { name: "Supplied, not used" }));
  expect(unused.getByText("spare.txt")).toBeVisible();
  expect(unused.getByText("f".repeat(64))).toBeVisible();
  expect(screen.queryByRole("table", { name: "Used by a module" })).toBeNull();
});

// D646: The address still scopes each record block; its button now exposes the open state.
function recordTrigger(block: "run" | "notes") {
  const target = document.getElementById(`evidence-record-${block}`);
  if (!target) throw new Error(`Missing ${block} record address`);
  const name = block === "run" ? /^Show the run record/u : /^Show model notes/u;
  return within(target).getByRole("button", { name });
}

it("closes the run record by default on the Record tab", () => {
  show("record");
  expect(recordTrigger("run")).toHaveAttribute("aria-expanded", "false");
});

const model = {
  id: "m1",
  cashflow: { notes: ["Base case is a conditional illustration."] },
  sources: [],
  register: null,
} as unknown as ForecastModel;

function showRecord(
  target: string,
  extra: Partial<PublishedRun> = {},
  models: ForecastModel[] = [model],
) {
  return render(
    <ReportEvidence
      snapshot={snapshot}
      run={{ ...run, ...extra }}
      entries={[entry]}
      target={target}
      mode="synthetic"
      models={models}
    />,
  );
}

it.each([
  ["record/run", "evidence-record-run"],
  ["record/comparison", "evidence-record-run"],
  ["record/notes", "evidence-record-notes"],
  ["record/files", "evidence-record-files"],
  ["record/CP-2G/notes", "evidence-record-notes"],
])("brings %s into view and focuses it", async (target, id) => {
  const scroll = vi.fn();
  Element.prototype.scrollIntoView = scroll;
  showRecord(target, {}, [{ ...model, id: "CP-2G" }]);
  const element = document.getElementById(id);
  expect(element).not.toBeNull();
  await vi.waitFor(() => {
    expect(scroll).toHaveBeenCalled();
  });
  expect(document.activeElement).toBe(element);
});

it("opens only the block the Record address names, and keeps #evidence/record working", () => {
  const view = showRecord("record");
  expect(recordTrigger("run")).toHaveAttribute("aria-expanded", "false");
  expect(recordTrigger("notes")).toHaveAttribute("aria-expanded", "false");
  view.unmount();
  showRecord("record/notes");
  expect(recordTrigger("notes")).toHaveAttribute("aria-expanded", "true");
  expect(recordTrigger("run")).toHaveAttribute("aria-expanded", "false");
});

it("treats a module after record as the module filter, not a target", () => {
  showRecord("record/CP-2");
  expect(screen.getByLabelText("Module")).toHaveValue("CP-2");
});

it("opens the run record on arrival when the run has a comparison note", () => {
  showRecord("record", { changes: { note: "changes: not produced" } });
  expect(recordTrigger("run")).toHaveAttribute("aria-expanded", "true");
});
