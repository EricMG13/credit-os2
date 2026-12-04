// F-WRP3-048 / T-WRP3-048-E04 (D-WRP3-012): a verified portfolio_decision run of another issuer,
// in its own wording, is offered the Portfolio Decision PDF. SYNTHETIC fixture, built as
// purposeReport.test.tsx builds its "prints current portfolio limits" run: a CP-3 "Portfolio view"
// passage, the T3C.1 holdings input row dated at the as-of date, and a recorded CP-6 hold. The
// control below is the same run with that file's retained-case sentence, so the passage's wording
// is the only difference.
import { expect, it } from "vitest";
import type { PublishedRun, Section, Snapshot, Table } from "../publishedReport";
import { reportExports } from "./reportExport";

const folder = "verified-fixture";
const date = "2025-11-30";

const RETAINED =
  "LQD reported 33,773,000 USD par of five ARCC notes at a combined 33,762,233.40 USD value, 0.109532894% of matching fund NAV. This measures the named issuer's held exposure; a small NAV share alone does not prove unused capacity, diversification compliance or easy exit. Two notes maturing in2029 account for 17,698,117.83 USD, 52.419866957% of this issuer holding's value; this is the fund's ARCC maturity grouping, not ARCC's total refinancing wall.";
const OTHER = "The fund holds USD 1,000,000 par of two Synthetic Borrower notes.";

function text(heading: string, value: string, line = 10): Section {
  return {
    heading,
    level: 3,
    line: line - 1,
    blocks: [{ type: "text", line, end: line, text: value }],
  };
}

function table(heading: string, headers: string[], cells: string[][], line = 20): Section {
  const block: Table = {
    type: "table",
    line,
    headers,
    rows: cells.map((values, index) => ({ line: line + index + 2, cells: values })),
  };
  return { heading, level: 3, line: line - 1, blocks: [block] };
}

function offered(exposure: string) {
  const run: PublishedRun = {
    issuer: "Synthetic Borrower",
    pathway: "portfolio_decision",
    folder,
    asOf: date,
    period: "",
    title: "",
    publicationVerified: true,
    assessmentScope: "partial",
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
  const snapshot: Snapshot = {
    reportFolder: folder,
    catalogue: { real: [] },
    workspace: { runs: { [folder]: run }, outputs: {}, handoffs: {}, models: [] },
    chips: {},
  };
  function add(module: string, sections: Section[]) {
    const id = `${folder}/${module}-selected.md`;
    const sha256 = (Object.keys(snapshot.workspace.outputs).length + 1)
      .toString(16)
      .padStart(64, "a");
    snapshot.workspace.outputs[id] = { id, run: folder, module, sha256, label: "", href: "" };
    snapshot.workspace.handoffs[sha256] = [
      { level: 2, heading: "Findings", line: 3, blocks: [] },
      ...sections,
    ];
    run.modules[module] = { outputs: [id], default: id };
    return { id, sha256 };
  }
  add("CP-3", [
    text("Portfolio view", exposure),
    table(
      "T3C.1 — Portfolio Input Gate",
      ["Input", "Available / Missing", "Source", "Limitation", "Portfolio Impact"],
      [
        [
          "Holdings and denominator",
          `Available for${date}`,
          "Synthetic fixture observations",
          "Historical fund report, not current trade inventory",
          "Dated observations only",
        ],
      ],
    ),
  ]);
  const committee = add("CP-6", [text("Bottom line", "Evaluate the portfolio exposure.")]);
  run.actionTreatment = {
    "CP-6": {
      output: committee.id,
      sha256: committee.sha256,
      scope: "committee",
      state: "withheld",
      reason: "Committee action requires more work.",
    },
  };
  return reportExports(snapshot, folder, "live").options.map((option) => option.id);
}

it("F-WRP3-048 purposeReport > offers the portfolio decision PDF for another issuer's wording", () => {
  expect(offered(RETAINED)).toContain("portfolio-decision");
  expect(offered(OTHER)).toContain("portfolio-decision");
});
