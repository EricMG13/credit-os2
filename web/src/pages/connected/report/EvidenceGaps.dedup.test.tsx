import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { OutputEntry, PublishedRun } from "../publishedReport";
import { GapSummary } from "./EvidenceGaps";

const baseRun: PublishedRun = {
  folder: "alsn-2026",
  issuer: "Allison Transmission",
  title: "Credit assessment",
  period: "FY2026",
  asOf: "2026-12-08",
  pathway: "full",
  modules: {},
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

function makeGapEntry(module: string, rows: string[][]): OutputEntry {
  return {
    selected: true,
    output: {
      id: `alsn/${module}.md`,
      module,
      label: module,
      href: `handoffs/${module}.md`,
      sha256: "a".repeat(64),
    },
    sections: [
      {
        heading: "Gaps",
        level: 2,
        line: 9,
        blocks: [
          {
            type: "table",
            line: 10,
            headers: ["Severity", "Gap", "Effect"],
            rows: rows.map((cells, idx) => ({ line: 12 + idx, cells })),
          },
        ],
      },
    ],
  };
}

afterEach(() => {
  cleanup();
});

describe("EvidenceGaps W-10 top-5 Highest gaps deduplication", () => {
  it("collapses repeated guarantor conflict variants with a count badge so all 5 slots carry unique signal", () => {
    const entries: OutputEntry[] = [
      makeGapEntry("CP-4", [
        [
          "Critical",
          "CP-4-GAP-001 · Q3-26 10-Q guarantor list conflicts with Amendment No. 6.",
          "Blocked",
        ],
        ["Material", "B1 revolver covenant headroom unverified", "Reduced precision"],
      ]),
      makeGapEntry("CP-5", [
        ["Critical", "CP-5 · Q3-26 10-Q guarantor list conflicts with Amendment No. 6", "Blocked"],
        ["Material", "**Q3-26 10-Q guarantor list conflicts with Amendment No. 6**", "Flagged"],
        ["Material", "Subsidiary 2031 indenture unauthenticated", "Flagged"],
      ]),
      makeGapEntry("CP-6", [
        [
          "Material",
          "CP-6-GAP-002: Q3-26 10-Q guarantor list conflicts with Amendment No. 6.",
          "Hold",
        ],
        ["Minor", "Peer leverage spread incomplete", "Note"],
      ]),
      makeGapEntry("CP-1", [
        ["Minor", "Q3-26 10-Q guarantor list conflicts with Amendment No. 6", "Note"],
        ["Minor", "Pension funding schedule absent", "Note"],
      ]),
    ];

    render(<GapSummary run={baseRun} entries={entries} />);

    const region = screen.getByRole("region", { name: "Gaps summary" });
    const list = within(region).getByRole("list");
    const items = within(list).getAllByRole("listitem");
    expect(items).toHaveLength(5);

    expect(list.textContent).toContain("×5");
    expect(list.textContent).toContain("B1 revolver covenant headroom unverified");
    expect(list.textContent).toContain("Subsidiary 2031 indenture unauthenticated");
    expect(list.textContent).toContain("Peer leverage spread incomplete");
    expect(list.textContent).toContain("Pension funding schedule absent");
  });

  it("keeps distinct fiscal-year prefixed gaps separate instead of stripping FY24/FY25", () => {
    const entries: OutputEntry[] = [
      makeGapEntry("CP-1", [
        ["Material", "FY24 - debt schedule incomplete", "Flagged"],
        ["Material", "FY25 - debt schedule incomplete", "Flagged"],
      ]),
    ];

    render(<GapSummary run={baseRun} entries={entries} />);
    const region = screen.getByRole("region", { name: "Gaps summary" });
    const items = within(within(region).getByRole("list")).getAllByRole("listitem");
    expect(items).toHaveLength(2);
    expect(region.textContent).toContain("FY24 - debt schedule incomplete");
    expect(region.textContent).toContain("FY25 - debt schedule incomplete");
  });
});
