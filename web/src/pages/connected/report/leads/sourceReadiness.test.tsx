// The retained CP-0 handoff is synthetic and thin (two areas); the larger and adversarial cases are
// synthetic too, built from the module contract (src/deploy_vii/methods/cp0.md); not a real handoff.
// The consumer-shaped tables quote the retained reviews of the TransDigm run (outdated evidence, shape
// only): reviews/2026-11-12-module-output-adversarial/latest-run-tdg-proof-snapshot-opus-002.md
// (lines 70, 83, 155) and earlier-run-tdg-reader-format-001.md (line 71).
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { entry, section, table } from "../overview/rows.fixture";
import { bottomLine } from "./lead.fixture";
import { cp0Entry } from "./fixtures/load";
import { readinessPage } from "./readiness.fixture";
import {
  overallReadiness,
  readinessEvidence,
  readinessWord,
  sourceReadiness,
} from "./sourceReadinessData";
import { regionNamed } from "../regionQueries";

afterEach(cleanup);

const HEADERS = ["Area", "Readiness", "Key limitation"];

function readiness(rows: string[][], headers = HEADERS, extra: ReturnType<typeof section>[] = []) {
  return entry(
    "CP-0",
    [],
    [section("Source-readiness summary", 7, table(9, headers, rows)), ...extra],
  );
}

function objectiveGate(boundary: string) {
  return section(
    "T1 Input gate",
    7,
    table(
      9,
      ["Gate field", "Resolved input", "Readiness boundary", "Source"],
      [
        [
          "Objective and profile",
          "Public deep credit assessment",
          boundary,
          "annual report, page 1",
        ],
      ],
    ),
  );
}

const FIVE = [
  ["Financial foundation", "READY", "None stated by the issuer."],
  ["Earnings delta", "Ready with limitations", "Only two annual periods are available."],
  ["Peer benchmark", "CONDITIONAL", "Peer financials were not supplied."],
  ["Acquisition financing", "Blocked", "The financing agreement is unreadable."],
  ["Committee decision", "Not ready", "No prior deliverable was supplied."],
];

const CONSUMER_HEADERS = [
  "Consumer",
  "Readiness",
  "Evidence demand",
  "Available support",
  "Bounded limitations carried",
  "Command",
];
const CONSUMER_ROWS = [
  ["CP-2G", "READY_WITH_LIMITATIONS", "Forecast inputs", "Filings", "No Q1 filing.", "RUN"],
  [
    "CP-8",
    "CONDITIONAL",
    "Needs a prior deliverable to compare",
    "None",
    "Context states no prior case attached",
    "DO NOT RUN until a prior deliverable is supplied or scope is changed",
  ],
  [
    "CP-1",
    "READY",
    "Statements",
    "Filings",
    "Complete.",
    "DO NOT RUN until a prior deliverable is supplied",
  ],
  ["CP-3", "READY", "Terms", "Filings", "Complete.", "DO NOT RUN"],
];

describe("readiness words", () => {
  it("keeps each state as the handoff wrote it, in the library's words for its enum forms", () => {
    expect(readinessWord("READY")).toEqual({ word: "Ready", mark: "ready" });
    expect(readinessWord(" Ready ")).toEqual({ word: "Ready", mark: "ready" });
    expect(readinessWord("READY_WITH_LIMITATIONS")).toEqual({
      word: "Ready with limitations",
      mark: "limited",
    });
    expect(readinessWord("Ready with limitations")).toEqual({
      word: "Ready with limitations",
      mark: "limited",
    });
    expect(readinessWord("CONDITIONAL")).toEqual({ word: "Conditional", mark: "conditional" });
    expect(readinessWord("BLOCKED")).toEqual({ word: "Blocked", mark: "blocked" });
  });
  it('never turns "Not ready" into "Blocked"', () => {
    expect(readinessWord("Not ready")).toEqual({ word: "Not ready", mark: "blocked" });
    expect(readinessWord("NOT_READY")).toEqual({ word: "Not ready", mark: "blocked" });
  });
  it("draws any other word as written, with the neutral mark", () => {
    expect(readinessWord("Mostly ready")).toEqual({ word: "Mostly ready", mark: "other" });
    expect(readinessWord("PARTIAL")).toEqual({ word: "PARTIAL", mark: "other" });
    expect(readinessWord("")).toEqual({ word: "Not read", mark: "other" });
  });
});

describe("sourceReadiness data", () => {
  it("reads the retained handoff: two areas with their limitation, the source column left out", () => {
    const result = sourceReadiness(cp0Entry());
    expect(result).toMatchObject({ line: 9, reasonHeader: "Key limitation" });
    if (!result) throw new Error("expected rows");
    expect(result.rows.map(({ area, word, mark, reason }) => [area, word, mark, reason])).toEqual([
      [
        "Financial statements",
        "Ready with limitations",
        "limited",
        "Only the synthetic filing is available",
      ],
      ["Acquisition financing", "Conditional", "conditional", "Financing terms are absent"],
    ]);
  });
  it("shows an explicit overall verdict without treating use-specific rows as readiness areas", () => {
    const result = overallReadiness(
      entry(
        "CP-0",
        [],
        [
          objectiveGate(
            "`READY_WITH_LIMITATIONS` for the objective overall; usable historical financial evidence is present.",
          ),
          section(
            "T4 Content-to-module map",
            7,
            table(
              30,
              ["Evidence and scope", "Analytical use", "Source disposition", "Source"],
              [
                [
                  "Annual filing",
                  "Financial foundation",
                  "READY_WITH_LIMITATIONS",
                  "annual report",
                ],
              ],
            ),
          ),
        ],
      ),
    );
    expect(result).toMatchObject({
      word: "Ready with limitations",
      mark: "limited",
      context: "for the objective overall; usable historical financial evidence is present.",
    });
  });
  it("does not guess the overall verdict from ambiguous or narrative-only gate rows", () => {
    const ambiguous = entry(
      "CP-0",
      [],
      [
        objectiveGate("`READY_WITH_LIMITATIONS` for the objective overall."),
        objectiveGate("`READY_WITH_LIMITATIONS` for the objective overall."),
      ],
    );
    const narrativeOnly = entry(
      "CP-0",
      [],
      [objectiveGate("Historical readiness was reviewed; availability remains limited.")],
    );

    expect(overallReadiness(ambiguous)).toBeNull();
    expect(overallReadiness(narrativeOnly)).toBeNull();
  });
  it("keeps the handoff's order and states, and carries no count of its own", () => {
    const result = sourceReadiness(readiness(FIVE));
    if (!result) throw new Error("expected rows");
    expect(result.rows.map((row) => row.area)).toEqual(FIVE.map((row) => row[0]));
    expect(result.rows.map((row) => row.word)).toEqual([
      "Ready",
      "Ready with limitations",
      "Conditional",
      "Blocked",
      "Not ready",
    ]);
    expect(Object.keys(result)).not.toContain("counts");
  });
  it("is absent without the table, with another header, with no rows, or when two tables carry it", () => {
    expect(sourceReadiness(entry("CP-0", [], []))).toBeNull();
    expect(sourceReadiness(readiness(FIVE, ["Owner", "Readiness", "Key limitation"]))).toBeNull();
    expect(sourceReadiness(readiness([]))).toBeNull();
    const twice = readiness(FIVE, HEADERS, [section("Other", 40, table(41, HEADERS, FIVE))]);
    expect(sourceReadiness(twice)).toBeNull();
  });
  it("withholds a readiness table with competing state columns", () => {
    const handoff = readiness(
      [["Financial foundation", "READY", "Document gap.", "BLOCKED"]],
      [...HEADERS, "readiness"],
    );
    expect(sourceReadiness(handoff)).toBeNull();
  });
  it("draws a row with another state word as written, and every other row as usual", () => {
    const result = sourceReadiness(readiness([...FIVE, ["Segments", "Mostly ready", "x"]]));
    if (!result) throw new Error("expected rows");
    expect(result.rows).toHaveLength(6);
    expect(result.rows[5]).toMatchObject({ word: "Mostly ready", mark: "other" });
  });
  it("points to Evidence for a reason or an area that names a source, and says so for an empty one", () => {
    const result = sourceReadiness(
      readiness([
        [
          "Financial foundation",
          "CONDITIONAL",
          "The 10-K tdg-20240930.htm.jsonl, page 45 is partial.",
        ],
        ["Debt terms", "READY", ""],
        ["Source pack hash 0123456789abcdef0123456789abcdef", "READY", "Complete."],
      ]),
    );
    if (!result) throw new Error("expected rows");
    expect(result.rows.map(({ area, reason }) => [area, reason])).toEqual([
      ["Financial foundation", "Reason is in Evidence."],
      ["Debt terms", "This page could not read a limitation for this area."],
      ["Detail is in Evidence.", "Complete."],
    ]);
  });
  it("names a module by its page name, never by its code", () => {
    const result = sourceReadiness(
      readiness([["CP-8", "CONDITIONAL", "Needs a prior deliverable."]]),
    );
    if (!result) throw new Error("expected rows");
    expect(result.rows[0]?.area).not.toMatch(/CP-/);
    expect(result.rows[0]?.area.length).toBeGreaterThan(3);
  });
  it("draws located evidence and a conflict only from the published evidence trace", () => {
    const unrelated = section("Other", 30, table(31, ["Conflict", "Evidence"], [["a", "b"]]));
    expect(readinessEvidence(readiness(FIVE, HEADERS, [unrelated]))).toBeNull();
    const trace = section(
      "T6 evidence trace",
      40,
      table(
        41,
        ["Claim", "Material conclusion and lineage", "Exact evidence or located content", "Source"],
        [
          [
            "C6",
            "Principal amounts conflict. Conflicting.",
            "Filed amount 1,699; sheet amount 3,544.",
            "Filing p.59",
          ],
        ],
      ),
    );
    expect(readinessEvidence(readiness(FIVE, HEADERS, [unrelated, trace]))).toEqual({
      type: "table",
      line: 41,
      headers: ["Finding", "Evidence located"],
      rows: [
        {
          line: 43,
          cells: [
            "Principal amounts conflict. Conflicting.",
            "Filed amount 1,699; sheet amount 3,544.",
          ],
        },
      ],
    });
  });
});

describe("the consumer shape of the readiness table", () => {
  const result = () => sourceReadiness(readiness(CONSUMER_ROWS, CONSUMER_HEADERS));
  it("reads the consumer as the area and the bounded limitation as the reason, under the handoff's own header", () => {
    const found = result();
    if (!found) throw new Error("expected rows");
    expect(found.reasonHeader).toBe("Bounded limitations carried");
    expect(found.rows[0]).toMatchObject({
      word: "Ready with limitations",
      mark: "limited",
      reason: "No Q1 filing.",
      hold: null,
    });
    expect(found.rows[1]).toMatchObject({
      word: "Conditional",
      reason: "Context states no prior case attached",
    });
    for (const row of found.rows) expect(row.area).not.toMatch(/CP-/);
  });
  it("keeps a READY row ready and shows its hold in the command's words, without the command syntax", () => {
    const found = result();
    if (!found) throw new Error("expected rows");
    expect(found.rows[2]).toMatchObject({
      word: "Ready",
      mark: "ready",
      hold: "On hold until a prior deliverable is supplied",
    });
    expect(found.rows[1]?.hold).toBe(
      "On hold until a prior deliverable is supplied or scope is changed",
    );
    // A command that is only the token leaves nothing to quote.
    expect(found.rows[3]).toMatchObject({ word: "Ready", hold: "On hold" });
    expect(JSON.stringify(found.rows)).not.toMatch(/DO NOT RUN|\bRUN\b/);
  });
  it("names the earlier real run's free-text column as its own header", () => {
    const found = sourceReadiness(
      readiness(
        [["Legal and covenant package", "NOT_READY", "No executed agreement.", "DO NOT RUN"]],
        ["Canonical consumer", "Readiness", "Evidence demand and available support", "Command"],
      ),
    );
    if (!found) throw new Error("expected rows");
    expect(found.reasonHeader).toBe("Evidence demand and available support");
    expect(found.rows[0]).toMatchObject({
      area: "Legal and covenant package",
      word: "Not ready",
      reason: "No executed agreement.",
      hold: "On hold",
    });
  });
});

const lead = (handoff = cp0Entry()) => render(readinessPage(handoff));
const matrix = () => screen.getByRole("list", { name: "Readiness by area" });
const rowOf = (name: string) => within(matrix()).getByText(name).closest("li") as HTMLElement;

describe("SourceReadinessLead", () => {
  it("draws no headline count: the title names the subject, and there is no strip of counts", () => {
    lead(readiness(FIVE));
    expect(screen.getByRole("heading", { name: "Readiness by area" })).toBeVisible();
    expect(screen.queryByRole("group", { name: /Areas by readiness/ })).toBeNull();
    expect(document.body.textContent).not.toMatch(/\d+ of \d+ areas|\d+ areas?\b/);
  });
  it("draws one row per area with the state as a shape and the handoff's word, and the reason in words", () => {
    lead(readiness(FIVE));
    const rows = within(matrix()).getAllByRole("listitem");
    expect(rows).toHaveLength(5);
    expect(
      rows.map((row) => row.querySelector("[data-state]")?.getAttribute("data-state")),
    ).toEqual(["ready", "limited", "conditional", "blocked", "blocked"]);
    expect(
      rows.map((row) => row.querySelector("[data-shape]")?.getAttribute("data-shape")),
    ).toEqual(["dot", "half-dot", "ring", "slash", "slash"]);
    expect(within(rowOf("Peer benchmark")).getByText("Conditional")).toBeVisible();
    expect(
      within(rowOf("Peer benchmark")).getByText("Peer financials were not supplied."),
    ).toBeVisible();
    expect(within(rowOf("Committee decision")).getByText("Not ready")).toBeVisible();
    expect(within(rowOf("Committee decision")).queryByText("Blocked")).toBeNull();
    expect(within(rowOf("Acquisition financing")).getByText("Blocked")).toBeVisible();
  });
  it("draws a state word it does not know as written, with the neutral mark, and keeps the matrix", () => {
    lead(readiness([...FIVE, ["Segments", "Mostly ready", "Thin."]]));
    const row = rowOf("Segments");
    expect(within(row).getByText("Mostly ready")).toBeVisible();
    expect(row.querySelector("[data-shape]")?.getAttribute("data-shape")).toBe("neutral");
    expect(within(matrix()).getAllByRole("listitem")).toHaveLength(6);
    expect(
      screen.queryByText("The readiness table uses states this page does not recognise."),
    ).toBeNull();
  });
  it("puts the row's state in its own column and in no other", () => {
    lead(readiness([...FIVE, ["Segments", "Mostly ready", "Thin."]]));
    const columns = ["ready", "limited", "conditional", "blocked", "other"];
    for (const [area, state] of [
      ["Financial foundation", "ready"],
      ["Earnings delta", "limited"],
      ["Peer benchmark", "conditional"],
      ["Acquisition financing", "blocked"],
      ["Committee decision", "blocked"],
      ["Segments", "other"],
    ]) {
      const mark = rowOf(area as string).querySelector("[data-state]") as HTMLElement;
      expect(mark.className).toContain(
        `@min-[52rem]:col-start-${String(columns.indexOf(state as string) + 2)}`,
      );
    }
  });
  it("shows the hold of a READY row beside its state, as the command's words", () => {
    const { container } = lead(readiness(CONSUMER_ROWS, CONSUMER_HEADERS));
    const row = rowOf("Changes since the last run");
    expect(within(row).getByText("Conditional")).toBeVisible();
    const ready = [...within(matrix()).getAllByRole("listitem")].filter((item) =>
      item.querySelector('[data-state="ready"]'),
    );
    expect(ready).toHaveLength(2);
    expect(ready[0]).toHaveTextContent("On hold until a prior deliverable is supplied");
    expect(ready[1]).toHaveTextContent("On hold");
    expect(container.textContent).not.toMatch(/DO NOT RUN|\bRUN\b|CP-|READY_WITH/);
  });
  it("names the free-text column as the handoff does, in the table view too", () => {
    const { container } = lead(readiness(CONSUMER_ROWS, CONSUMER_HEADERS));
    expect(screen.getAllByText("Bounded limitations carried").length).toBeGreaterThan(0);
    expect(container.textContent).not.toContain("Key limitation");
    fireEvent.click(
      within(regionNamed("Readiness by area")).getByRole("button", {
        // G-6
        name: "Table",
      }),
    );
    const heads = [...container.querySelectorAll("thead th")].map((cell) => cell.textContent);
    expect(heads).toEqual([
      "Area",
      "Readiness",
      "Bounded limitations carried",
      "On hold",
      "Source",
    ]);
  });
  it("keeps one exact trace control per row and hides the shapes from assistive technology", () => {
    const { container } = lead(readiness(FIVE));
    const row = within(rowOf("Peer benchmark"));
    expect(row.getAllByRole("link", { name: /Source for/ })).toHaveLength(1);
    expect(row.getByRole("link", { name: "Source for Peer benchmark" })).toHaveAttribute(
      "href",
      "/report/run#evidence/run%2FCP-0~hash-CP-0-13",
    );
    const shapes = container.querySelectorAll("[data-shape]");
    expect(shapes.length).toBeGreaterThan(4);
    for (const shape of shapes) expect(shape.getAttribute("aria-hidden")).toBe("true");
  });
  it("carries a table view with every area, state and reason", () => {
    lead(readiness(FIVE));
    const area = within(regionNamed("Readiness by area")); // G-6
    fireEvent.click(area.getByRole("button", { name: "Table" }));
    const cells = [...area.getByRole("table").querySelectorAll("tbody tr")].map((row) =>
      [...row.querySelectorAll("th, td")].slice(0, 3).map((cell) => cell.textContent),
    );
    expect(cells[2]).toEqual([
      "Peer benchmark",
      "Conditional",
      "Peer financials were not supplied.",
    ]);
    expect(cells[4]?.[1]).toBe("Not ready");
    expect(cells).toHaveLength(5);
  });
  it("draws no source reference, and the retained handoff's source column stays out", () => {
    const { container } = lead();
    expect(container.textContent).not.toMatch(/Filing p\.|\.md|sha256|CP-0/);
    expect(within(matrix()).getByText("Only the synthetic filing is available")).toBeVisible();
    expect(screen.queryByText("Filing p.1")).toBeNull();
  });
  it("keeps the same ordered slots when the handoff has only area rows or has no tables", () => {
    for (const handoff of [cp0Entry(), entry("CP-0", [], [])]) {
      lead(handoff);
      const titles = [
        "Overall source readiness",
        "Readiness by area",
        "Key evidence located and conflicts",
        "Source dates",
      ];
      // G-6: only the cards a handoff fills are drawn, each in its declared place.
      const slots = titles
        .filter((name) => screen.queryAllByRole("region", { name }).length > 0) // G-6
        .map((name) => regionNamed(name)); // G-6
      for (const [index, current] of slots.entries()) {
        const next = slots[index + 1];
        if (next)
          expect(
            current.compareDocumentPosition(next) & Node.DOCUMENT_POSITION_FOLLOWING,
          ).toBeTruthy();
      }
      expect(screen.queryByRole("region", { name: "Overall source readiness" })).toBeNull(); // G-6
      cleanup();
    }
  });
  it("shows the retained capability and objective scopes together", () => {
    lead(
      entry(
        "CP-0",
        [],
        [
          section(
            "T1 input gate",
            6,
            table(
              7,
              ["Required field", "Entry value or resolution", "Basis", "Readiness effect"],
              [
                ["Issuer", "TransDigm Group Incorporated", "Settings", "Present"],
                [
                  "Overall source determination",
                  "READY_WITH_LIMITATIONS for retrospective analysis",
                  "Coverage tables",
                  "Missing peer evidence",
                ],
              ],
            ),
          ),
          section(
            "T4 content-to-module map",
            14,
            table(
              15,
              [
                "Analytical capability",
                "Located content and evidence demand",
                "Source readiness",
                "Restricted decision or remaining requirement",
                "Source",
              ],
              [
                [
                  "Peer benchmark",
                  "Market quote sheet",
                  "CONDITIONAL",
                  "No peer financial filings were supplied.",
                  "Market quotes.md, page 1",
                ],
                [
                  "Changes since the last run",
                  "Not supplied: no prior assessment",
                  "Inapplicable to this source-readiness scope",
                  "Historical comparison cannot be made.",
                  "",
                ],
              ],
            ),
          ),
        ],
      ),
    );
    expect(
      within(regionNamed("Overall source readiness")).getByText(
        // G-6
        "for retrospective analysis",
      ),
    ).toBeVisible();
    expect(within(rowOf("Peer benchmark")).getByText("Conditional")).toBeVisible();
    expect(
      within(rowOf("Changes since the last run")).getByText(
        "Inapplicable to this source-readiness scope",
      ),
    ).toBeVisible();
    expect(document.body.textContent).not.toContain("Market quotes.md");
  });
  it("draws the objective-level state and preserves its row in the trace table", () => {
    lead(entry("CP-0", [], [objectiveGate("`READY_WITH_LIMITATIONS` for the objective overall.")]));
    const tile = regionNamed("Overall source readiness"); // G-6
    expect(within(tile).getByText("Ready with limitations")).toBeVisible();
    expect(within(tile).getByText("for the objective overall.")).toBeVisible();
    expect(screen.queryByRole("list", { name: "Readiness by area" })).toBeNull();
    expect(screen.queryByText(/could not read the readiness by area/)).toBeNull();
    fireEvent.click(
      within(tile).getByRole("button", { name: "Table view: Overall source readiness" }),
    );
    expect(within(tile).getByRole("table")).toHaveTextContent("Objective and profile");
    expect(within(tile).getByRole("table")).toHaveTextContent("Public deep credit assessment");
    expect(within(tile).queryByRole("cell", { name: "annual report, page 1" })).toBeNull();
  });
  it("keeps the slots while withholding unreadable handoff data", () => {
    const source = readiness(FIVE);
    source.output.parseError = "unreadable";
    lead(source);
    expect(screen.queryByRole("region", { name: "Readiness by area" })).toBeNull(); // G-6
    expect(screen.queryByRole("list", { name: "Readiness by area" })).toBeNull();
    expect(
      screen.getByText(/output could not be read into sections: unreadable/),
    ).toBeInTheDocument();
  });
  it("keeps the slots while withholding blocked rows", () => {
    const source = readiness(FIVE);
    source.sections.push(...bottomLine("Not assessable: no filings were supplied."));
    source.output.state = { established: false, declared: null };
    lead(source);
    expect(screen.queryByRole("region", { name: "Readiness by area" })).toBeNull(); // G-6
    expect(screen.queryByRole("list", { name: "Readiness by area" })).toBeNull();
    expect(screen.getByText(/no filings were supplied/)).toBeInTheDocument();
  });
  it("collapses to one chip column below lg and wraps the reason under the area", () => {
    lead(readiness(FIVE));
    const row = rowOf("Peer benchmark");
    expect(row.className).toContain("grid-cols-[minmax(0,1fr)_auto]");
    expect(row.className).toContain("@min-[52rem]:grid-cols-");
    const reason = within(row).getByText("Peer financials were not supplied.");
    expect(reason.closest(".col-span-2")?.className).toContain("@min-[52rem]:col-span-1");
    // Text on a phone is the page's caption size or larger, never smaller.
    expect(row.querySelector("[class*='text-[']")).toBeNull();
  });
  it("W-11: gives Source dates a full-width bento card so timeline labels have room", () => {
    lead(cp0Entry());
    const card = regionNamed("Source dates");
    expect(card).toHaveClass("col-span-12");
  });
});

it("U15-01 keeps the readiness matrix ahead of its supporting Evidence", () => {
  const trace = section(
    "T6 evidence trace",
    40,
    table(
      41,
      ["Claim", "Material conclusion and lineage", "Exact evidence or located content", "Source"],
      [
        [
          "C6",
          "Principal amounts conflict. Conflicting.",
          "Filed amount 1,699; sheet amount 3,544.",
          "Filing p.59",
        ],
      ],
    ),
  );
  lead(
    readiness([...FIVE, ["Segments", "Mostly ready", "Thin."]], HEADERS, [
      section(
        "T1 Input gate",
        20,
        table(
          21,
          ["Gate field", "Resolved input", "Readiness boundary", "Source"],
          [
            [
              "Objective and profile",
              "Public deep credit assessment",
              "`READY_WITH_LIMITATIONS` for the objective overall.",
              "annual report, page 1",
            ],
          ],
        ),
      ),
      trace,
    ]),
  );
  const [overall, byArea, evidence] = ["overall", "readiness", "source-evidence"].map((id) =>
    document.getElementById(`module-slot-${id}`)?.closest("[data-bento-card]"),
  );
  if (!overall || !byArea || !(evidence instanceof HTMLElement))
    throw new Error("Missing a populated readiness slot");
  expect(overall.compareDocumentPosition(byArea) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(byArea.compareDocumentPosition(evidence) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  expect(
    within(regionNamed("Overall source readiness")).getByText("Ready with limitations"),
  ).toBeVisible();
  for (const [area, state] of [
    ["Earnings delta", "Ready with limitations"],
    ["Peer benchmark", "Conditional"],
    ["Acquisition financing", "Blocked"],
    ["Committee decision", "Not ready"],
    ["Segments", "Mostly ready"],
  ] as const) {
    expect(within(rowOf(area)).getByText(state, { exact: true })).toBeVisible();
  }
  expect(
    within(rowOf("Peer benchmark")).getByRole("link", { name: "Source for Peer benchmark" }),
  ).toHaveAttribute("href", "/report/run#evidence/run%2FCP-0~hash-CP-0-13");
  expect(within(evidence).getByText("Filed amount 1,699; sheet amount 3,544.")).toBeVisible();
  expect(within(evidence).queryByText("Filing p.59")).toBeNull();
  // With dense packing a six-column Evidence tile can fit beside a four- or three-column
  // Overall tile in row one, above the intervening full-row matrix. JSDOM does not lay out CSS.
  const grid = byArea.parentElement;
  const canBackfill =
    grid === overall.parentElement &&
    grid === evidence.parentElement &&
    grid?.classList.contains("[grid-auto-flow:row_dense]") &&
    (overall.classList.contains("col-span-4") ||
      overall.classList.contains("min-[1280px]:col-span-3")) &&
    byArea.classList.contains("col-span-12") &&
    evidence.classList.contains("lg:col-span-6");
  expect(canBackfill, "Evidence can backfill the row above the readiness matrix").toBe(false);
});
