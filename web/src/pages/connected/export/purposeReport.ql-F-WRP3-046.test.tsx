// D-WRP3-010 (T-WRP3-046-E02). The publication has the shape of purposeReport.test.tsx's builder
// (a verified covenant refinancing run with one designated CP-3C output). Rows are synthetic.
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { PublishedRun, Section, Snapshot, Table } from "../publishedReport";
import { reportExports } from "./reportExport";

afterEach(cleanup);

const folder = "verified-fixture";
const sha256 = "a".repeat(64);
const id = `${folder}/CP-3C-selected.md`;

function publication(sections: Section[]): Snapshot {
  const run: PublishedRun = {
    issuer: "Example Issuer",
    pathway: "covenant_refinancing",
    folder,
    asOf: "2025-11-30",
    period: "",
    title: "",
    publicationVerified: true,
    assessmentScope: "partial",
    modules: { "CP-3C": { outputs: [id], default: id } },
    evidence: {
      sources: [],
      unused: [],
      unrecorded: [],
      noSourcesModules: [],
      handoffs: [],
      zip: null,
      downloads: [],
      record: { hashes: [], instructions: [], calls: [], cap: null },
    },
  };
  return {
    reportFolder: folder,
    catalogue: { real: [] },
    workspace: {
      runs: { [folder]: run },
      outputs: { [id]: { id, run: folder, module: "CP-3C", sha256, label: "", href: "" } },
      handoffs: { [sha256]: sections },
      models: [],
    },
    chips: {},
  };
}

const need: Table = {
  type: "table",
  line: 20,
  headers: ["Local facility label", "September principal, GBP m", "Inside 18-month horizon"],
  rows: [{ line: 22, cells: ["Revolver", "120", "Yes"] }],
};

describe("F-WRP3-046 purposeReport", () => {
  it("does not silently drop a refinancing table for its column wording", () => {
    const snapshot = publication([
      { level: 2, heading: "Findings", line: 3, blocks: [] },
      {
        level: 3,
        heading: "Funding gap view",
        line: 9,
        blocks: [{ type: "text", line: 10, end: 10, text: "Funding need is near." }],
      },
      { level: 3, heading: "Refinancing need by maturity", line: 19, blocks: [need] },
    ]);
    const report = reportExports(snapshot, folder, "live").resolve("covenant-refinancing");
    if (report.state !== "ready") throw new Error(report.reason);
    const { container } = render(report.document.content);
    expect(screen.getByText("Funding need is near.")).toBeInTheDocument();
    const printed = screen.queryByRole("cell", { name: "120" }) !== null;
    const stated = /refinancing[^.]*not shown/i.test(container.textContent);
    expect({ printed, stated }).not.toEqual({ printed: false, stated: false });
  });
});
