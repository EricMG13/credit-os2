// Answer key T15 (S2 spec 1.9.9 and 1.3; rulings G-8, G-16, G-5): S3's gap reader is the one source of
// every limitation count and list. Run: Northbridge Full, the tracked proof/handoffs/*.md.
import { cleanup, render, screen, within } from "@testing-library/react";
import path from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { OutputEntry, PublishedRun, Snapshot } from "../publishedReport";
import { buildReportView, moduleState } from "../reportView";
import { ReportReader } from "../ReportLibrary";
import { RunContext } from "@/pages/library/parts/RunContext";
import { ModuleHeader, ModuleLimitations } from "./ModuleFrame";
import { moduleFrame } from "./moduleFrameModel";
import { readGaps, type GapReaderRow } from "./gapReader";
import { fixtureEntry } from "./leads/markdown.fixture";
import { unfilledSlotRows } from "./leads/kit/unfilledSlots";

const MODULES = [
  "CP-0",
  "CP-1",
  "CP-1A",
  "CP-1B",
  "CP-1C",
  "CP-1D",
  "CP-2",
  "CP-2A",
  "CP-2D",
  "CP-2E",
  "CP-2G",
  "CP-2H",
  "CP-3",
  "CP-3C",
  "CP-3D",
  "CP-4",
  "CP-4C",
  "CP-5",
  "CP-6",
  "CP-DR",
] as const;
// The brief's hand count of `Limitations` paragraphs per delivered module.
const HAND: Record<string, number> = {
  "CP-0": 0,
  "CP-1": 0,
  "CP-1A": 1,
  "CP-1B": 1,
  "CP-1C": 0,
  "CP-1D": 1,
  "CP-2": 1,
  "CP-2A": 1,
  "CP-2D": 1,
  "CP-2E": 1,
  "CP-2G": 1,
  "CP-2H": 1,
  "CP-3": 1,
  "CP-3C": 2,
  "CP-3D": 1,
  "CP-4": 1,
  "CP-4C": 1,
  "CP-5": 1,
  "CP-6": 1,
  "CP-DR": 1,
};
const HAND_COUNT = MODULES.reduce((sum, id) => sum + (HAND[id] ?? 0), 0);

const PROOF = path.resolve(import.meta.dirname, "../../../../../proof/handoffs");
const entries = MODULES.map((id) => fixtureEntry(id, path.join(PROOF, `${id}.md`)));
const sha = (id: string) => id.replace(/\W/g, "").padEnd(64, "0");

const run = {
  folder: "northbridge",
  issuer: "Northbridge",
  issuerKey: "northbridge",
  asOf: "2026-03-31",
  period: "FY2025",
  pathway: "full_credit_assessment",
  modules: Object.fromEntries(
    MODULES.map((id) => [id, { outputs: [`northbridge/${id}`], default: `northbridge/${id}` }]),
  ),
  record: { steps: MODULES.map((module) => ({ module })) },
  publicationVerified: true,
  evidence: { sources: [], unused: [], unrecorded: [], handoffs: [], downloads: [], zip: null },
} as unknown as PublishedRun;

const snapshot = {
  catalogue: { real: [] },
  workspace: {
    runs: { nbKey: run },
    outputs: Object.fromEntries(
      MODULES.map((id) => [
        `northbridge/${id}`,
        { id: `northbridge/${id}`, run: "nbKey", module: id, sha256: sha(id), label: id, href: "" },
      ]),
    ),
    handoffs: Object.fromEntries(entries.map((e) => [sha(e.output.module), e.sections])),
    models: [],
  },
  chips: {},
} as unknown as Snapshot;

const view = buildReportView(snapshot, "nbKey", run);
const limitationRows = (module?: string) =>
  readGaps(view.entries, { module, limitations: { view, run } }).filter(
    (row) => row.kind === "limitation",
  );

function open(hash: string) {
  vi.stubGlobal(
    "fetch",
    vi.fn((url: string) =>
      Promise.resolve(
        url === "/connected/snapshot?run=northbridge"
          ? Response.json(snapshot)
          : Response.json({ error: "not found" }, { status: 404 }),
      ),
    ),
  );
  window.history.replaceState(null, "", `/report/northbridge${hash}`);
  return render(<ReportReader id="northbridge" mode="synthetic" />);
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  window.history.replaceState(null, "", "/");
});

describe("T15 the reader is the one source of limitation counts", () => {
  it("the reader's count equals the hand count", () => {
    expect(view.entries).toHaveLength(MODULES.length);
    expect(limitationRows().length).toBe(HAND_COUNT);
  });

  it("1 Overview draws one 'N limitations' link to What's missing, no 'could not do' tile", async () => {
    open("#overview");
    await screen.findByRole("region", { name: "The call" });
    expect(screen.queryAllByText("What this run could not do")).toHaveLength(0);
    const links = screen.getAllByRole("link", { name: /^(\d+) limitations?$/ });
    expect(links).toHaveLength(1);
    const link = links[0] as HTMLElement;
    expect(link.getAttribute("href")).toMatch(/#evidence\/missing/);
    expect(Number(/^(\d+)/.exec(link.textContent)?.[1])).toBe(limitationRows().length);
  });

  it("2 What's missing lists exactly the reader's limitation rows under their modules", async () => {
    open("#evidence/missing");
    const rows = limitationRows();
    const region = await screen.findByRole("region", { name: "Module limitations" });
    const items = within(region).getAllByRole("listitem");
    expect(items).toHaveLength(rows.length);
    for (const row of rows) {
      expect(items.filter((item) => item.textContent.includes(row.reason))).toHaveLength(1);
    }
  });

  it("3 the module header's source control carries the reader's count; no limitation block is drawn", () => {
    const entry = view.entries.find((e) => e.output.module === "CP-3C") as OutputEntry;
    const rows = readGaps(view.entries, { module: "CP-3C", limitations: { view, run } });
    const gaps = rows.filter((r) => r.kind !== "limitation").length;
    const limits = rows.filter((r) => r.kind === "limitation");
    const expected =
      gaps > 0
        ? `Sources · ${String(gaps)} ${gaps === 1 ? "gap" : "gaps"}`
        : `Sources · ${String(limits.length)} ${limits.length === 1 ? "limitation" : "limitations"}`;
    expect(limits).toHaveLength(2);
    const frame = moduleFrame(entry, { pathway: run.pathway });
    render(
      <RunContext.Provider value={{ traces: {}, open: () => undefined }}>
        <ModuleHeader
          module={{ id: "CP-3C", name: "CP-3C", state: moduleState(entry) }}
          entry={entry}
          bottomLine={frame.bottomLine}
          owed={frame.missing.includes("Bottom line")}
          hollow={frame.hollow["Bottom line"]}
          folder={run.folder}
          pathway={run.pathway}
          basis={frame.basis}
          gapRows={rows}
        />
      </RunContext.Provider>,
    );
    expect(screen.getByRole("button", { name: expected })).toBeTruthy();
    cleanup();
    render(
      <RunContext.Provider value={{ traces: {}, open: () => undefined }}>
        <ModuleLimitations
          section={frame.limitations}
          hollow={frame.hollow.Limitations}
          owed={frame.missing.includes("Limitations")}
          gaps={[]}
          entry={entry}
          folder={run.folder}
          span={12}
          pathway={run.pathway}
        />
      </RunContext.Provider>,
    );
    for (const row of limits) expect(screen.queryByText(row.reason)).toBeNull();
  });

  it("4 unfilledSlotRows returns reader rows", () => {
    const rows: GapReaderRow[] = unfilledSlotRows("CP-1", []);
    expect(rows).toEqual([]);
  });
});
