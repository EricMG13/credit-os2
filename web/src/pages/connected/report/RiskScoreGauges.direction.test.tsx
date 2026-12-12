import { createHash } from "node:crypto";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { expect, it } from "vitest";
import type { PublishedChanges, PublishedRun } from "../publishedReport";
import { PublishedTraceProvider } from "./PublishedTrace";
import { RiskScoreGauges } from "./RiskScoreGauges";
import { leadProps } from "./leads/fixtures/load";
import { entry, section, table } from "./overview/rows.fixture";

const syntheticEarlier = { run: "acme-full-001", as_of: "2024-09-30", pathway: "full" };
const syntheticCurrent = { run: "acme-full-002", as_of: "2025-09-30", pathway: "full" };
const syntheticReason = "Both credit analyses formed the view from the same forecast horizon.";

function syntheticHandoff(
  run: string,
  module: "CP-2" | "CP-8",
  heading: string,
  line: number,
  headers: string[],
  cells: string[],
) {
  const lines = Array<string>(line + 2).fill("");
  lines[0] = `# ${module} synthetic handoff`;
  lines[2] = "## Findings";
  lines[line - 3] = `### ${heading}`;
  lines[line - 1] = `| ${headers.join(" | ")} |`;
  lines[line] = `| ${headers.map(() => "---").join(" | ")} |`;
  lines[line + 1] = `| ${cells.join(" | ")} |`;
  const sha256 = createHash("sha256")
    .update(lines.join("\n") + "\n")
    .digest("hex");
  const handoff = entry(module, [], [section(heading, line - 2, table(line, headers, [cells]))]);
  return { ...handoff, output: { ...handoff.output, sha256, id: `${run}/${module}.md` } };
}

function syntheticAssessment(run: string, view: string) {
  return syntheticHandoff(
    run,
    "CP-2",
    "T2.14 Credit assessment",
    22,
    ["Assessment", "View", "Basis"],
    ["Credit Direction", view, "Forecast refinancing pressure."],
  );
}

function syntheticGauge(view = "Deteriorating") {
  const earlierCp2 = syntheticAssessment(syntheticEarlier.run, "Stable");
  const cp2 = syntheticAssessment(syntheticCurrent.run, view);
  const cp8 = syntheticHandoff(
    syntheticCurrent.run,
    "CP-8",
    "Credit direction comparison",
    55,
    ["Assessment", "Earlier", "Current", "Comparability", "Reason"],
    ["Credit Direction", "Stable", "Deteriorating", "Comparable", syntheticReason],
  );
  const fixture = leadProps(cp2);
  const record = {
    state: "comparable" as const,
    reason: syntheticReason,
    earlier: {
      run: syntheticEarlier.run,
      as_of: syntheticEarlier.as_of,
      assessment: "Stable",
      source: { module: "CP-2" as const, sha256: earlierCp2.output.sha256 },
    },
    current: {
      run: syntheticCurrent.run,
      as_of: syntheticCurrent.as_of,
      assessment: "Deteriorating",
      source: { module: "CP-2" as const, sha256: cp2.output.sha256 },
    },
    source: { module: "CP-8" as const, sha256: cp8.output.sha256, line: 57 },
  };
  const changes: PublishedChanges = {
    pack: { prior: { ...syntheticEarlier }, current: { ...syntheticCurrent } },
    verdicts: { credit_direction: record },
  };
  const prior: PublishedRun = {
    ...fixture.run,
    folder: syntheticEarlier.run,
    asOf: syntheticEarlier.as_of,
    pathway: syntheticEarlier.pathway,
    issuerKey: "acme",
  };
  const run: PublishedRun = {
    ...prior,
    folder: syntheticCurrent.run,
    asOf: syntheticCurrent.as_of,
    changes,
  };
  const lead = {
    ...fixture,
    run,
    snapshot: {
      catalogue: { real: [] },
      chips: {},
      workspace: {
        runs: { [prior.folder]: prior, [run.folder]: run },
        outputs: {},
        handoffs: {},
        models: [],
      },
    },
    view: { ...fixture.view, entries: [cp2, cp8] },
  };
  return { lead, changes, record, prior, cp8 };
}

const syntheticTile = () => within(screen.getByLabelText("Credit assessment summary"));

it("shows the synthetic comparable direction and links to the exact CP-8 row", () => {
  const { lead, cp8 } = syntheticGauge();
  render(<RiskScoreGauges lead={lead} />);
  const tile = syntheticTile();
  expect(tile.getByText("Deteriorating · vs 30 Sep 2024", { exact: true })).toBeVisible();
  const sources = tile.getAllByRole("link", { name: "Source" });
  expect(sources).toHaveLength(2);
  expect(sources[0]).toHaveAttribute(
    "href",
    `/report/acme-full-002#evidence/acme-full-002%2FCP-2.md~${lead.entry.output.sha256}-24`,
  );
  expect(sources[1]).toHaveAttribute(
    "href",
    `/report/acme-full-002#evidence/acme-full-002%2FCP-8.md~${cp8.output.sha256}-57`,
  );
});

it("tints the credit direction value and basis with its source", () => {
  const { lead } = syntheticGauge();
  render(
    <PublishedTraceProvider
      snapshot={lead.snapshot}
      folder={lead.run.folder}
      entries={lead.view.entries}
      route="modules"
    >
      <RiskScoreGauges lead={lead} />
    </PublishedTraceProvider>,
  );
  const tile = syntheticTile();
  const source = tile.getByRole("button", { name: "Show sources for Credit Direction" });
  fireEvent.click(source);
  const owner = source.closest('[data-trace-item]:has([aria-expanded="true"])');
  expect(owner).toContainElement(tile.getByText("Deteriorating · vs 30 Sep 2024"));
  expect(owner).toContainElement(tile.getByText("Forecast refinancing pressure."));
});

it.each<[string, (fixture: ReturnType<typeof syntheticGauge>) => void]>([
  [
    "not comparable",
    ({ changes, record }) => {
      changes.verdicts = { credit_direction: { ...record, state: "not_comparable" } };
    },
  ],
  [
    "not assessed",
    ({ changes, record }) => {
      changes.verdicts = {
        credit_direction: {
          ...record,
          state: "not_assessed",
          earlier: { ...record.earlier, assessment: null },
        },
      };
    },
  ],
  [
    "unpublished",
    ({ changes }) => {
      changes.verdicts = {};
    },
  ],
  [
    "with an unmatched listed date",
    ({ prior }) => {
      prior.asOf = "2024-06-30";
    },
  ],
  [
    "with an unmatched record run",
    ({ record }) => {
      record.earlier.run = "acme-full-000";
    },
  ],
  [
    "with a different CP-2 hash",
    ({ record }) => {
      record.current.source.sha256 = "f".repeat(64);
    },
  ],
  [
    "with an absent CP-8 line",
    ({ record }) => {
      record.source.line = 58;
    },
  ],
  [
    "with a CP-8 parse error",
    ({ cp8 }) => {
      Object.assign(cp8.output, { parseError: "Synthetic parse error" });
    },
  ],
  [
    "with malformed CP-8 sections",
    ({ cp8 }) => {
      Object.assign(cp8, { sections: [null, { blocks: {} }] });
    },
  ],
  [
    "with a malformed published record",
    ({ changes }) => {
      changes.verdicts = JSON.parse(
        '{"credit_direction":{"state":"comparable","earlier":null}}',
      ) as PublishedChanges["verdicts"];
    },
  ],
])("keeps one Source when the synthetic comparison is %s", (_, modify) => {
  const fixture = syntheticGauge();
  modify(fixture);
  render(<RiskScoreGauges lead={fixture.lead} />);
  const tile = syntheticTile();
  expect(tile.getByText("Deteriorating", { exact: true })).toBeVisible();
  expect(tile.getAllByRole("link", { name: "Source" })).toHaveLength(1);
});

it("keeps the synthetic CP-2 view when the published assessment differs despite a matching hash", () => {
  const { lead } = syntheticGauge("Stable");
  render(<RiskScoreGauges lead={lead} />);
  const tile = syntheticTile();
  expect(tile.getByText("Stable", { exact: true })).toBeVisible();
  expect(tile.getAllByRole("link", { name: "Source" })).toHaveLength(1);
});

it("matches the synthetic assessment across emphasis, whitespace and case", () => {
  const { lead } = syntheticGauge("`*   __dETERIORATING__   *`");
  render(<RiskScoreGauges lead={lead} />);
  expect(syntheticTile().getByText(/vs 30 Sep 2024/)).toBeVisible();
});

it("matches the synthetic Stable view using the scorecard's Unicode case folding", () => {
  const { lead, record } = syntheticGauge("ſTABLE");
  record.current.assessment = "Stable";
  render(<RiskScoreGauges lead={lead} />);
  expect(syntheticTile().getByText("ſTABLE · vs 30 Sep 2024", { exact: true })).toBeVisible();
});
