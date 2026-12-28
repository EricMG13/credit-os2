// Answer key T15 (S2 spec 1.9.9 and 1.3; rulings G-8, G-16, G-5, R7b F1): S3's gap reader is the one
// source of every limitation count and list. Run: Northbridge Full, the tracked proof/handoffs/*.md,
// with CP-8's handoff beside this test (the reviewer's text).
import { cleanup, render, screen, within } from "@testing-library/react";
import path from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { PublishedRun, Snapshot } from "../publishedReport";
import { ReportReader } from "../ReportLibrary";
import { fixtureEntry } from "./leads/markdown.fixture";

const MODULES = [
  "CP-8",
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

const PROOF = path.resolve(import.meta.dirname, "../../../../../proof/handoffs");
const entries = MODULES.map((id) =>
  fixtureEntry(
    id,
    id === "CP-8"
      ? path.resolve(import.meta.dirname, "EvidenceGaps.CP-8.md")
      : path.join(PROOF, `${id}.md`),
  ),
);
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

describe("Overview's N limitations against What's missing's list, run with CP-8", () => {
  it("the link's count equals the number of limitations What's missing lists", async () => {
    open("#overview");
    await screen.findByRole("region", { name: "The call" });
    const link = screen.getAllByRole("link", { name: /^(\d+) limitations?$/ })[0] as HTMLElement;
    const linked = Number(/^(\d+)/.exec(link.textContent)?.[1]);
    cleanup();
    open("#evidence/missing");
    const region = await screen.findByRole("region", { name: "Module limitations" });
    const listed = within(region).getAllByRole("listitem").length;
    expect(listed).toBe(linked);
  });
});
