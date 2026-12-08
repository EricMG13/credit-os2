// Controller-owned answer key for docs/rulings/2026-12-08-shaped-credit-narrative.md (PR 2b — Slice 4).
// Implementers MUST NOT edit this file.
import { cleanup, render, screen, within } from "@testing-library/react";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { afterEach, describe, expect, it } from "vitest";
import type { OutputEntry, PublishedRun, Section, Snapshot } from "../publishedReport";
import type { ReportView } from "../reportView";
import { fixtureEntry } from "./leads/markdown.fixture";
import { Modules } from "./Modules";

afterEach(cleanup);

const CP3D_REPLAY = path.resolve(
  path.dirname(fileURLToPath(import.meta.url)),
  "leads/fixtures/cp3d_tdg_replay.md",
);

let nextLine = 10;
function textSec(heading: string, ...paragraphs: string[]): Section {
  return {
    heading,
    level: 3,
    line: (nextLine += 1),
    blocks: paragraphs.map((text) => ({
      type: "text" as const,
      line: (nextLine += 1),
      end: nextLine,
      text,
    })),
  };
}

function renderModule(entry: OutputEntry, name: string) {
  const view = {
    folder: "run-1",
    entries: [entry],
    modules: [{ id: entry.output.module, name, state: "Delivered", outputs: [entry] }],
    catalogue: undefined,
    lead: undefined,
    models: [],
  } as unknown as ReportView;
  const run = {
    folder: "run-1",
    issuer: "Northbridge",
    asOf: "2026-09-30",
    pathway: null,
  } as PublishedRun;
  return render(
    <Modules
      snapshot={{ chips: {} } as Snapshot}
      run={run}
      view={view}
      module={entry.output.module}
    />,
  );
}

const follows = (first: Node, second: Node) =>
  Boolean(first.compareDocumentPosition(second) & Node.DOCUMENT_POSITION_FOLLOWING);

describe("PR 2b: Centralized Tier 1 / Tier 2 narrative across fixed-slot modules", () => {
  for (const [moduleId, moduleLabel] of [
    ["CP-1B", "Earnings & margin"],
    ["CP-1C", "Peer benchmarking"],
    ["CP-1D", "Earnings quality"],
    ["CP-3D", "Market-implied risk"],
  ] as const) {
    it(`renders Tier 1 above BentoGrid and Tier 2 below BentoGrid on ${moduleId} with no double-rendered records`, () => {
      const kf = textSec(
        "Key findings",
        "**Core earnings resilience:** Operating margins held above 35% despite freight softness.",
      );
      const tableLine = (nextLine += 1);
      kf.blocks.push({
        type: "table",
        line: tableLine,
        headers: ["Driver", "Impact"],
        rows: [{ line: (nextLine += 1), cells: ["Pricing", "+180 bps"] }],
      });
      const contrary = textSec(
        "Contrary evidence and what would change the view",
        "A 15% Class 8 volume contraction would compress EBITDA margin below 30%.",
      );
      const deeper = textSec(
        "Segment commentary",
        "Defense transmission volumes grew 12% and offset commercial truck cyclicality.",
      );
      const entry: OutputEntry = {
        selected: true,
        output: {
          id: `run-1/${moduleId}.md`,
          module: moduleId,
          label: moduleLabel,
          href: `${moduleId}.md`,
          sha256: "d".repeat(64),
        },
        sections: [
          { heading: moduleId, level: 1, line: (nextLine += 1), blocks: [] },
          { heading: "Findings", level: 2, line: (nextLine += 1), blocks: [] },
          textSec("Bottom line", "Credit profile remains resilient through the cycle."),
          kf,
          contrary,
          deeper,
        ],
      };

      const { container } = renderModule(entry, moduleLabel);

      // Tier 1 visible openly
      const kfClaim = screen.getByText(/Core earnings resilience:/);
      const contraryText = screen.getByText(/Class 8 volume contraction/);
      expect(kfClaim).toBeVisible();
      expect(contraryText).toBeVisible();

      // Tier 2 commentary visible below Tier 1 and before Records
      const commentaryHeading = screen.getByText(/Segment commentary/);
      expect(commentaryHeading).toBeVisible();
      expect(follows(kfClaim, commentaryHeading)).toBe(true);

      const recordsEl = container.querySelector("#module-records");
      expect(recordsEl).not.toBeNull();
      expect(follows(commentaryHeading, recordsEl as Node)).toBe(true);

      // Inline Key findings table must appear once (not duplicated inside Statements and records)
      expect(screen.getAllByText("+180 bps")).toHaveLength(1);
      // Consumed Tier 2 prose must not be duplicated into Statements and records
      expect(screen.getAllByText(/Defense transmission volumes grew 12%/)).toHaveLength(1);

      // StageNav section labels remain concise (<= 3 words)
      const onThisPage = screen.getByRole("list", { name: "On this page" });
      const navItems = within(onThisPage).queryAllByRole("button");
      expect(navItems.length).toBeGreaterThan(0);
      for (const item of navItems) {
        const label = item.textContent.trim();
        const words = label.split(/\s+/).filter(Boolean);
        expect(words.length, `Section nav label too long: "${label}"`).toBeLessThanOrEqual(3);
      }
    });
  }

  it("keeps cp3d_tdg_replay.md safely Not assessable with no Tier 1 or Tier 2 narrative drawn", () => {
    const entry = fixtureEntry("CP-3D", CP3D_REPLAY);
    renderModule(entry, "Market-implied risk");
    expect(screen.queryByRole("heading", { name: /Analytical commentary/i })).toBeNull();
    expect(screen.queryByText(/Key findings/i, { selector: "h3, h2" })).toBeNull();
  });

  it("renders CP-2A prose-only drawing gaps without adding a false unfilled-slot gap on healthy runs", () => {
    const entry: OutputEntry = {
      selected: true,
      output: {
        id: "run-1/CP-2A.md",
        module: "CP-2A",
        label: "Downside",
        href: "CP-2A.md",
        sha256: "e".repeat(64),
      },
      sections: [
        { heading: "CP-2A", level: 1, line: (nextLine += 1), blocks: [] },
        { heading: "Findings", level: 2, line: (nextLine += 1), blocks: [] },
        textSec("Bottom line", "Downside coverage stays positive under mild stress."),
        textSec("Key findings", "Interest cover stays above 3.0x under a 10% EBITDA decline."),
        textSec(
          "Chart data: EBITDA break points",
          "Break point table was omitted because debt covenants are springing only.",
        ),
      ],
    };

    renderModule(entry, "Downside");
    expect(
      screen.getByText(/Break point table was omitted because debt covenants are springing only\./),
    ).toBeVisible();
    expect(screen.queryByText(/Figure notes: not in this run/i)).toBeNull();
  });
});
