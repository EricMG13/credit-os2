// Controller-owned answer key for docs/rulings/2026-12-08-shaped-credit-narrative.md (ModuleViewsRow).
// Implementers MUST NOT edit this file.
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { OutputEntry, PublishedRun, Section, Snapshot } from "../../publishedReport";
import type { ReportView } from "../../reportView";
import { ModuleViewsRow } from "./ModuleViewsRow";

afterEach(cleanup);

let line = 100;
function sec(heading: string, ...paragraphs: string[]): Section {
  return {
    heading,
    level: 3,
    line: (line += 1),
    blocks: paragraphs.map((text) => ({
      type: "text" as const,
      line: (line += 1),
      end: line,
      text,
    })),
  };
}

function makeEntry(module: string, bottomLine: string): OutputEntry {
  return {
    output: {
      id: `${module}-1`,
      module,
      label: module,
      href: `${module}.md`,
      sha256: "b".repeat(64),
    },
    sections: [
      { heading: module, level: 1, line: (line += 1), blocks: [] },
      { heading: "Findings", level: 2, line: (line += 1), blocks: [] },
      sec("Bottom line", bottomLine),
    ],
    selected: true,
  };
}

const snapshot = { workspace: { runs: {} } } as unknown as Snapshot;

function makeFixture() {
  const cp2 = makeEntry(
    "CP-2",
    "Lead: Core credit remains resilient\nStable EBITDA supports rapid debt reduction.",
  );
  const cp1 = makeEntry(
    "CP-1",
    "**Leverage declined:** Net leverage eased to 2.90x in Q3 2026 on cash generation.",
  );
  const cp4 = makeEntry("CP-4", "See annual_report.pdf p. 44 for covenant definitions.");
  const cp5 = makeEntry("CP-5", "Pass with Remediation.");
  const cp8 = makeEntry("CP-8", "Leverage improved 0.3x since prior run.");
  const entries = [cp2, cp1, cp4, cp5, cp8];
  const ran = (id: string) => ({ outputs: [`${id}-1`], default: `${id}-1` });
  const run = {
    folder: "run-1",
    issuer: "Northbridge",
    title: "Full credit assessment",
    period: "As of 2026-09-30",
    asOf: "2026-09-30",
    pathway: null,
    modules: {
      "CP-2": ran("CP-2"),
      "CP-1": ran("CP-1"),
      "CP-4": ran("CP-4"),
      "CP-5": ran("CP-5"),
      "CP-8": ran("CP-8"),
    },
  } as unknown as PublishedRun;
  const view = {
    folder: run.folder,
    entries,
    lead: cp2,
    modules: entries
      .filter((e) => e.output.module !== "CP-8")
      .map(({ output }) => ({
        id: output.module,
        name: output.module,
        state: "Delivered",
        outputs: [],
      })),
    models: [],
    catalogue: undefined,
  } as unknown as ReportView;
  return { run, view };
}

describe("ModuleViewsRow (controller answer key)", () => {
  it("renders shaped module bottom lines excluding lead and CP-8, preserves DECISION_MODULES holds, and keeps cited text in Evidence", () => {
    const { run, view } = makeFixture();
    render(<ModuleViewsRow snapshot={snapshot} run={run} view={view} />);
    const region = screen.getByRole("region", { name: /Module views/i });

    // Lead (CP-2) and CP-8 must not appear as cards
    expect(within(region).queryByText(/Core credit remains resilient/)).toBeNull();
    expect(within(region).queryByText(/since prior run/)).toBeNull();

    // CP-1 shaped narrative visible with link to #modules/CP-1
    expect(within(region).getByText(/Leverage declined:/)).toBeVisible();
    expect(
      within(region).getByText(/Net leverage eased to 2\.90x in Q3 2026 on cash generation\./),
    ).toBeVisible();
    const cp1Link = within(region).getByRole("link", { name: /Financial foundation/i });
    expect(cp1Link).toHaveAttribute("href", "#modules/CP-1");

    // CP-4 referenced text never leaks filename; links to Evidence
    expect(within(region).queryByText(/annual_report\.pdf/)).toBeNull();
    expect(within(region).getByRole("link", { name: /Read in Evidence/i })).toBeVisible();

    // CP-5 decision module bottom line is withheld, never shown verbatim
    expect(within(region).queryByText(/Pass with Remediation/)).toBeNull();
    expect(within(region).getByRole("link", { name: /Evidence validation/i })).toHaveAttribute(
      "href",
      "#modules/CP-5",
    );
  });

  it("filters cards by stage tabs using byStage order", () => {
    const { run, view } = makeFixture();
    render(<ModuleViewsRow snapshot={snapshot} run={run} view={view} />);
    const region = screen.getByRole("region", { name: /Module views/i });

    const financialsBtn = within(region).getByRole("button", { name: /Financials/i });
    fireEvent.click(financialsBtn);
    expect(within(region).getByText(/Leverage declined:/)).toBeVisible();
    expect(within(region).queryByRole("link", { name: /Evidence validation/i })).toBeNull();

    const allBtn = within(region).getByRole("button", { name: /^All\b/i });
    fireEvent.click(allBtn);
    expect(within(region).getByRole("link", { name: /Evidence validation/i })).toBeVisible();
  });

  it("returns null when no other module bottom lines exist (G-5 empty rule)", () => {
    const cp2 = makeEntry("CP-2", "Credit view.");
    const run = {
      folder: "run-1",
      issuer: "Northbridge",
      pathway: null,
      modules: { "CP-2": { outputs: ["CP-2-1"], default: "CP-2-1" } },
    } as unknown as PublishedRun;
    const view = {
      folder: "run-1",
      entries: [cp2],
      lead: cp2,
      modules: [{ id: "CP-2", name: "CP-2", state: "Delivered", outputs: [] }],
      models: [],
    } as unknown as ReportView;
    const { container } = render(<ModuleViewsRow snapshot={snapshot} run={run} view={view} />);
    expect(container.firstChild).toBeNull();
  });
});
