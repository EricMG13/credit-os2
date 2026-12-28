// D155: a purpose report prints from the modules' own tables and passages as written, and names any
// exhibit it does not show. SYNTHETIC publications; headings and columns follow the producers
// (cp3c.py T3D.1, the CP-3C `### Funding gap` register, CP-3B T3C.1, the CP-6 owner chart table).
import { cleanup, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { context, date, folder, open, publication, table, text } from "./purposeReport.fixture";
import type { Snapshot } from "../publishedReport";
import { buildReportView } from "../reportView";
import { specialistOverview } from "./purposeReport";
import { reportExports } from "./reportExport";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

/** A publication whose module handoffs open with `## Findings`. */
function findings(pathway: string) {
  const built = publication(pathway);
  built.run.issuer = "Synthetic Borrower";
  return {
    ...built,
    add: (module: string, sections: Parameters<typeof built.add>[1]) => {
      const { id } = built.add(module, [context("Findings"), ...sections]);
      return built.snapshot.workspace.outputs[id];
    },
  };
}

const MATURITY = [
  "Facility",
  "Principal (US$ m)",
  "Maturity date",
  `Months from ${date}`,
  "Inside CP-2D horizon",
  "Refinancing need (US$ m)",
];

it("prints the current producer's maturity table and funding-gap register as written", () => {
  const { snapshot, add } = findings("covenant_refinancing");
  const maturities = table("Refinancing need by maturity", MATURITY, [
    ["Term loan (F1)", "100.00", "2027-03-31", "16", "Yes", "40.00"],
  ]);
  const note = "The need excludes an uncommitted facility of 25.00.";
  maturities.blocks.push({ type: "text", line: 24, end: 24, text: note });
  add("CP-3C", [
    text("Bottom line", "Funding need is near."),
    maturities,
    table(
      "Funding gap",
      ["Line", "Amount", "Drawn", "Years", "Committed", "Currency", "Scale"],
      [["Funding gap", "40.00", "—", "—", "—", "USD", "millions"]],
      40,
    ),
  ]);
  const { container } = open(snapshot, "covenant-refinancing");
  expect(screen.getByRole("cell", { name: "100.00" })).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "Funding gap" })).toBeInTheDocument();
  expect(screen.getAllByRole("cell", { name: "40.00" })).toHaveLength(2);
  expect(screen.getByText(note)).toBeVisible();
  expect(container.textContent).not.toMatch(
    /No (?:refinancing need by maturity|funding gap) table/,
  );
  expect(
    screen.getByText("No liquidity and cash runway table is shown in this report."),
  ).toBeVisible();
});

it("names each covenant and distressed table it does not show", () => {
  const covenant = findings("covenant_refinancing");
  covenant.add("CP-3C", [text("Bottom line", "Funding need is near.")]);
  open(covenant.snapshot, "covenant-refinancing");
  for (const name of ["refinancing need by maturity", "liquidity and cash runway", "funding gap"])
    expect(screen.getByText(`No ${name} table is shown in this report.`)).toBeVisible();
  cleanup();

  const distressed = findings("distressed_restructuring");
  distressed.add("CP-2A", [text("Bottom line", "The downside case is described.")]);
  open(distressed.snapshot, "distressed-restructuring");
  for (const name of ["downside stress", "break points"])
    expect(screen.getByText(`No ${name} table is shown in this report.`)).toBeVisible();
});

it("prints downside and break-point tables whatever their columns, with no delivery-written period", () => {
  const { snapshot, add } = findings("distressed_restructuring");
  add("CP-2A", [
    text("Bottom line", "The downside case is described."),
    table("Downside stress", ["Case", "FCF (EUR m)"], [["Severe", "-120"]]),
    table("Break points", ["Condition", "EBITDA decline, %"], [["FCF reaches zero", "14.5"]], 40),
  ]);
  const { container } = open(snapshot, "distressed-restructuring");
  expect(screen.getByRole("cell", { name: "-120" })).toBeInTheDocument();
  expect(screen.getByRole("cell", { name: "14.5" })).toBeInTheDocument();
  expect(screen.getByRole("heading", { name: "Downside stress" })).toBeInTheDocument();
  expect(container.textContent).not.toMatch(/Historical|No (?:downside stress|break points) table/);
});

const CELLS_NOT_SHOWN =
  'This report does not show what the module wrote in the cells of this table that read "Withheld".';

function maturityWithSource(resources: string) {
  const { snapshot, add } = findings("covenant_refinancing");
  add("CP-3C", [
    text("Bottom line", "Funding need is near."),
    table(
      "Refinancing need by maturity",
      ["Window", "Debt maturing", "Committed resources", "Reporting unit", "Source"],
      [["Within 24 months", "646", resources, "USD million", "annual-report.pdf, pages 43–45"]],
    ),
  ]);
  return snapshot;
}

it("keeps a row's figures and unit when only its undrawn Source column holds a reference", () => {
  const { container } = open(maturityWithSource("310"), "covenant-refinancing");
  expect(screen.getByRole("cell", { name: "646" })).toBeInTheDocument();
  expect(screen.getByRole("cell", { name: "310" })).toBeInTheDocument();
  expect(container.textContent).not.toMatch(/Withheld|annual-report|pages 43/);
});

it("says in words that cells are withheld when a drawn cell cannot be printed", () => {
  open(maturityWithSource("310, see facility.pdf"), "covenant-refinancing");
  expect(screen.getAllByRole("cell", { name: "Withheld" }).length).toBeGreaterThan(0);
  expect(screen.queryByRole("cell", { name: "646" })).toBeNull();
  expect(screen.getByText(CELLS_NOT_SHOWN)).toBeVisible();
});

const EXPOSURE =
  "The fund holds USD 1,000,000 par of two Synthetic Borrower notes. Both mature in 2029.";
const STRESS = "At 40% of par the holding would lose USD 600,000.";

function portfolio(basis?: string, held = true) {
  const { snapshot, run, add } = findings("portfolio_decision");
  const position = text("Portfolio Fit", STRESS, 12);
  add("CP-3", [
    text("Portfolio view", EXPOSURE),
    position,
    {
      ...table(
        "T3C.1 - Register",
        ["Input", "Available / Missing", "Source", "Limitation", "Portfolio Impact"],
        [["Current holdings / exposure", `Available as at ${date}`, "Book", "None", "Sizing"]],
      ),
    },
  ]);
  const committee = add("CP-6", [
    text("Bottom line", "Add to the position."),
    text("Committee challenge", "The challenge is that exit depth is untested.", 12),
    text("Limitations", "No mandate was supplied.", 14),
    ...(basis
      ? [
          table(
            "Chart data: portfolio limits",
            [
              "Limit",
              "Current exposure",
              "Proposed exposure",
              "Limit value",
              "Reporting unit",
              "Basis and limitation",
            ],
            [["Largest obligor", "1.10", "1.90", "3.00", "% NAV", basis]],
          ),
        ]
      : []),
  ]);
  if (!committee) throw new Error("Missing committee fixture");
  if (basis) committee.charts = [{ kind: "limits", title: "Portfolio limits", table: 20 }];
  if (held)
    run.actionTreatment = {
      "CP-6": {
        output: committee.id,
        sha256: committee.sha256,
        scope: "committee",
        state: "withheld",
        reason: "Committee action requires more work.",
      },
    };
  vi.stubGlobal("fetch", () =>
    Promise.resolve(
      Response.json({
        basis: {
          folder,
          output: committee.id,
          sha256: committee.sha256,
          asOf: date,
          tableLines: [20],
        },
      }),
    ),
  );
  return snapshot;
}

const PASSAGES_NOT_SHOWN = "No portfolio passage of the security selection module is shown.";

it("states the position passages as not shown under the committee hold alone (D166)", () => {
  const snapshot = portfolio();
  const sections =
    snapshot.workspace.handoffs[
      snapshot.workspace.outputs[`${folder}/CP-3-selected.md`]?.sha256 ?? ""
    ];
  sections?.push(
    table(
      "T3C.0 — Actual held-instrument evidence",
      ["Instrument", "Par USD"],
      [["Note A", "750"]],
      60,
    ),
  );
  const run = snapshot.workspace.runs[folder];
  if (!run) throw new Error("Missing run");
  const { container } = open(snapshot, "portfolio-decision");
  expect(container.textContent).not.toMatch(/USD 1,000,000|USD 600,000|Add to the position/);
  expect(screen.getByText(PASSAGES_NOT_SHOWN)).toBeVisible();
  expect(screen.getByRole("cell", { name: "750" })).toBeInTheDocument();
  expect(screen.getByText("Committee action requires more work.")).toBeVisible();
  expect(screen.getByText("The challenge is that exit depth is untested.")).toBeVisible();
  expect(screen.getByText("No mandate was supplied.")).toBeVisible();
  expect(screen.getByText("No portfolio limits chart is shown in this report.")).toBeVisible();
  const overview = specialistOverview(buildReportView(snapshot, folder, run), run, (t) => t);
  expect(overview?.findings).toEqual([]);
  expect(overview?.restriction?.reason).toContain(PASSAGES_NOT_SHOWN);
});

it("still offers and states the report when the unprinted position passages cite a page", () => {
  const snapshot = portfolio();
  const output = snapshot.workspace.outputs[`${folder}/CP-3-selected.md`];
  for (const { blocks } of snapshot.workspace.handoffs[output?.sha256 ?? ""] ?? [])
    for (const block of blocks) if (block.type === "text") block.text += " (Filing p.4)";
  const run = snapshot.workspace.runs[folder];
  if (!run) throw new Error("Missing run");
  open(snapshot, "portfolio-decision");
  expect(screen.getByText(PASSAGES_NOT_SHOWN)).toBeVisible();
  const overview = specialistOverview(buildReportView(snapshot, folder, run), run, (t) => t);
  expect(overview?.restriction?.reason).toContain(PASSAGES_NOT_SHOWN);
});

it("offers no portfolio PDF for written passages without a recorded hold", () => {
  expect(reportExports(portfolio(undefined, false), folder, "live").options).toEqual([]);
});

it("draws the limits chart for a basis of any wording that states no figure but a date", async () => {
  const { container } = open(
    portfolio(`Compliance monitor dated ${date}; shares of fund net asset value.`),
    "portfolio-decision",
  );
  expect(
    await screen.findByRole("figure", { name: "Portfolio exposure and limits" }),
  ).toBeInTheDocument();
  expect(screen.getByText("1.10%")).toBeInTheDocument();
  expect(container.textContent).not.toContain("1.90");
});

it("draws no limits chart when the basis states a figure that could be the withheld proposal", () => {
  open(portfolio("The monitor supports moving to 1.90% of NAV."), "portfolio-decision");
  expect(screen.getByText("No portfolio limits chart is shown in this report.")).toBeVisible();
  expect(screen.queryByText("1.10%")).toBeNull();
});

const POSITION_NOT_SHOWN =
  "No portfolio passage or table of the security selection module is shown.";

/** The portfolio publication with a hold recorded on the position module too. */
function holdPosition(snapshot: Snapshot) {
  const run = snapshot.workspace.runs[folder];
  const output = snapshot.workspace.outputs[`${folder}/CP-3-selected.md`];
  if (!run || !output) throw new Error("Missing position fixture");
  run.actionTreatment = {
    ...run.actionTreatment,
    "CP-3": {
      output: output.id,
      sha256: output.sha256,
      scope: "instrument",
      state: "withheld",
      reason: "Instrument preference requires more work.",
    },
  };
  return run;
}

it("prints nothing the position module wrote while it carries a hold, in the PDF or Overview", () => {
  const snapshot = portfolio();
  const run = holdPosition(snapshot);
  const { container } = open(snapshot, "portfolio-decision");
  expect(container.textContent).not.toMatch(/USD 1,000,000|USD 600,000/);
  expect(screen.getByText(POSITION_NOT_SHOWN)).toBeVisible();
  expect(screen.getByText("Instrument preference requires more work.")).toBeVisible();
  expect(screen.getByText("Instrument preference withheld")).toBeVisible();
  const overview = specialistOverview(buildReportView(snapshot, folder, run), run, (t) => t);
  expect(overview?.findings).toEqual([]);
  expect(overview?.restriction?.reason).toContain(POSITION_NOT_SHOWN);
});

it("offers no portfolio PDF for an earlier-format run the retained readers decline", () => {
  const snapshot = portfolio();
  const run = snapshot.workspace.runs[folder];
  if (!run) throw new Error("Missing run");
  run.assessmentScope = "unverified";
  run.methodChanges = ["Earlier methods"];
  expect(reportExports(snapshot, folder, "live").options).toEqual([]);
});

it.each([
  "Compliance monitor dated 2024-06-30.",
  `Compliance monitor dated ${date}, restating 2024-06-30.`,
  "Compliance monitor, undated.",
])("draws no limits chart for a basis not dated the run's as-of date: %s", (basis) => {
  open(portfolio(basis), "portfolio-decision");
  expect(screen.getByText("No portfolio limits chart is shown in this report.")).toBeVisible();
  expect(screen.queryByText("1.10%")).toBeNull();
});

const RETAINED_EXPOSURE =
  "LQD reported 33,773,000 USD par of five ARCC notes at a combined 33,762,233.40 USD value, 0.109532894% of matching fund NAV. This measures the named issuer's held exposure; a small NAV share alone does not prove unused capacity, diversification compliance or easy exit. Two notes maturing in2029 account for 17,698,117.83 USD, 52.419866957% of this issuer holding's value; this is the fund's ARCC maturity grouping, not ARCC's total refinancing wall.";
const HELD = ["1", "US04010LBB80", "2028-06-15", "5.25", "1000", "990", "0.01", "10"];

it("states a retained exposure passage as not shown under the hold and keeps its holdings", () => {
  const { snapshot, run, add } = findings("portfolio_decision");
  run.assessmentScope = "unverified";
  run.methodChanges = ["Earlier methods"];
  const heads = "XML ordinal / CUSIP|ISIN|Maturity|Reported coupon %|Par USD|Value USD";
  const gate = ["Input", "Available / Missing", "Source", "Limitation", "Portfolio Impact"];
  const limitation = "Historical fund report, not current trade inventory";
  add("CP-3", [
    text("Portfolio view", RETAINED_EXPOSURE),
    table(
      "T3C.0 — Actual held-instrument evidence",
      `${heads}|Reported %NAV|Value on loan USD`.split("|"),
      [HELD],
    ),
    table(
      "T3C.1 — Portfolio Input Gate",
      gate,
      [["Holdings and denominator", `Available for${date}`, "Book", limitation, "Observations"]],
      40,
    ),
  ]);
  const committee = add("CP-6", [text("Bottom line", "Add to the position.")]);
  if (!committee) throw new Error("Missing committee fixture");
  run.actionTreatment = {
    "CP-6": {
      output: committee.id,
      sha256: committee.sha256,
      scope: "committee",
      state: "withheld",
      reason: "Committee action requires more work.",
    },
  };
  const { container } = open(snapshot, "portfolio-decision");
  expect(container.textContent).not.toContain("LQD reported");
  expect(screen.getByText(PASSAGES_NOT_SHOWN)).toBeVisible();
  expect(screen.getByRole("cell", { name: "US04010LBB80" })).toBeInTheDocument();
});

it("U18-07 names the missing holdings exhibit in reader language", () => {
  const snapshot = portfolio();
  const { container } = open(snapshot, "portfolio-decision");
  expect(screen.getByText("Committee action requires more work.")).toBeVisible();
  expect(screen.getByText("The challenge is that exit depth is untested.")).toBeVisible();
  expect(container.textContent).not.toContain("Add to the position.");
  expect(
    screen.getByText("No reported held positions table is shown in this report."),
  ).toBeVisible();
  expect(container.textContent).not.toContain("held-positions");
});
