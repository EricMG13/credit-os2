import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ReportEvidence } from "./Evidence";
import type { OutputEntry, PublishedRun, Snapshot } from "../publishedReport";

const sha = "a".repeat(64);
const entry = (module: string): OutputEntry => ({
  selected: true,
  output: { id: `case/${module}.md`, module, label: module, href: `${module}.md`, sha256: sha },
  sections: [{ heading: "Key findings", level: 2, line: 3, blocks: [] }],
});
const file = (name: string, ...readBy: string[]) => ({
  name,
  type: "pdf",
  documentDate: null,
  readBy,
  sha256: sha,
});
const run = {
  folder: "case",
  evidence: {
    sources: [file("other.pdf", "CP-1"), file("annual.pdf", "CP-2"), file("chip.pdf")],
    unused: [file("spare.pdf")],
    unrecorded: [],
  },
} as unknown as PublishedRun;
// CP-2's line 4 carries a citation of chip.pdf, which no Sources section of CP-2 names.
const citation = { file: "chip.pdf", sha256: sha, label: "S1 p.1", reason: null };
const snapshot = {
  chips: { "case/CP-2.md:4": [citation] },
  workspace: { models: [], handoffs: {}, outputs: {}, runs: {} },
} as unknown as Snapshot;

afterEach(() => {
  vi.unstubAllGlobals();
  cleanup();
});

/** The Sources hits, as [text, address], that typing `query` on the `target` tab lists. */
function search(target: string, query: string) {
  vi.stubGlobal("fetch", () => new Promise(() => {}));
  const entries = ["CP-1", "CP-2", "CP-3"].map(entry);
  const page = { snapshot, run, entries, target };
  render(<ReportEvidence {...page} mode="synthetic" />);
  const box = screen.getByRole("searchbox", { name: "Search evidence" });
  fireEvent.change(box, { target: { value: query } });
  const region = screen.queryByRole("region", { name: "Sources" });
  if (!region) return [];
  return within(region)
    .getAllByRole("link")
    .map((link) => [link.textContent, link.getAttribute("href")]);
}
const names = (hits: (string | null)[][]) =>
  hits.map(([text]) => /[a-z]+\.pdf/.exec(text ?? "")?.[0]);

describe("F-WRP2-030", () => {
  it("module filter narrows sources", () => {
    expect(names(search("find/CP-2", "other.pdf"))).toEqual([]);
  });

  it("module filter keeps what the module cites, at the row's place across all files", () => {
    const hits = search("find/CP-2", "pdf");
    expect(names(hits)).toEqual(["annual.pdf", "chip.pdf"]);
    expect(hits.map(([, href]) => href)).toEqual([
      "#evidence/sources/-/file-1",
      "#evidence/sources/-/file-2",
    ]);
  });

  it("a module citing nothing lists no sources", () => {
    expect(names(search("find/CP-3", "pdf"))).toEqual([]);
  });

  it("no module filter lists every matching file", () => {
    expect(names(search("find", "pdf"))).toEqual([
      "other.pdf",
      "annual.pdf",
      "chip.pdf",
      "spare.pdf",
    ]);
  });
});
