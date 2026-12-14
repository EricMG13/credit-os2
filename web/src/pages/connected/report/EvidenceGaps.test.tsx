import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import type { OutputEntry, PublishedRun } from "../publishedReport";
import { collectGaps, GapCounts, GapSummary, EvidenceGaps } from "./EvidenceGaps";
import { readGaps, registerGapRows } from "./gapReader";

afterEach(cleanup);

const run = { folder: "case" } as unknown as PublishedRun;

function entry(module: string, rows: [string, string, string][], selected = true): OutputEntry {
  return {
    selected,
    output: {
      id: `${module}/h.md`,
      module,
      label: "Saved",
      href: "h.md",
      sha256: "a".repeat(64),
    },
    sections: [
      {
        heading: "Gaps",
        level: 2,
        line: 1,
        blocks: [
          {
            type: "table",
            line: 2,
            headers: ["Gap", "Severity", "Effect"],
            rows: rows.map((cells, index) => ({ line: 3 + index, cells })),
          },
        ],
      },
    ],
  };
}

const entries = [
  entry("CP-1", [
    ["Low gap", "Low", "x"],
    ["High gap", "High", "y"],
    ["Odd gap", "Critical", "z"],
  ]),
  entry("CP-2", [
    ["Another high", "High", "w"],
    ["Unstated gap", "", "v"],
  ]),
];

it("collects every gap row the handoffs wrote and filters by module", () => {
  expect(collectGaps(entries).length).toBe(5);
  expect(collectGaps(entries, "CP-2").map(({ gap }) => gap.title)).toEqual([
    "Another high",
    "Unstated gap",
  ]);
});

it("counts every gap, one with no written severity as Minor", () => {
  render(<GapCounts items={registerGapRows(readGaps(entries))} />); // G-16: was items={collectGaps(entries)}
  const strip = within(screen.getByLabelText("Gaps by severity"));
  for (const [severity, count] of [
    ["Critical", 1],
    ["Material", 2],
    ["Minor", 2],
    ["Scope limit", 0],
  ] as const) {
    expect(strip.getByText(severity).closest("div")?.querySelector("dd")).toHaveTextContent(
      String(count),
    );
  }
});

it("preserves an alternate handoff's name and precise row address in the flat gaps list", () => {
  const alternate = entry("CP-1", [["An alternate gap", "High", "Effect text"]], false);
  render(<EvidenceGaps run={run} entries={[alternate]} />);
  const row = screen.getByRole("row", { name: /An alternate gap/ });
  expect(row).toHaveTextContent("Financial foundation · Saved");
  expect(
    within(row).getByRole("link", { name: "Show sources for An alternate gap" }),
  ).toHaveAttribute("href", `/report/case#evidence/CP-1%2Fh.md~${"a".repeat(64)}-3`);
});

it("shows the four zero counts when no module wrote a gap", () => {
  render(<GapSummary run={run} entries={[]} />);
  const strip = within(screen.getByLabelText("Gaps by severity"));
  expect(strip.getAllByText("0")).toHaveLength(4);
  const crit = strip.getByText("Critical").closest("div")?.querySelector("dd > span");
  expect(crit).not.toHaveClass("text-error-text");
  expect(screen.getByText("No gaps recorded.")).toBeVisible();
});

// Shaped like TransDigm's Source readiness and Business & governance gap tables (test run): the
// "Gap" column holds an id, the words are in the column beside it, and a paragraph leads the section.
const real: OutputEntry = {
  selected: true,
  output: { id: "CP-0/h.md", module: "CP-0", label: "Saved", href: "h.md", sha256: "b".repeat(64) },
  sections: [
    {
      heading: "Gaps",
      level: 2,
      line: 178,
      blocks: [
        {
          type: "text",
          line: 180,
          end: 180,
          text: "No legal permission is inferred from payments.",
        },
        {
          type: "table",
          line: 183,
          headers: ["Gap", "Severity", "What is not established", "Consequence and minimum remedy"],
          rows: [
            {
              line: 185,
              cells: [
                "G2",
                "MATERIAL",
                "Changes against a prior analytical assessment",
                "Prior dated assessment is not supplied.",
              ],
            },
          ],
        },
      ],
    },
  ],
};

it("titles a gap whose Gap cell is only an id with the words beside it, and keeps the id", () => {
  const [, tabled] = collectGaps([real]);
  expect(tabled?.gap.title).toBe("G2 · Changes against a prior analytical assessment");
  expect(tabled?.gap.details).toBe(
    "Consequence and minimum remedy: Prior dated assessment is not supplied.",
  );
  expect(tabled?.gap.severity).toBe("MATERIAL");
});

it("shows a prose gap with no written severity by its own words in the ledger, as Minor", () => {
  render(<EvidenceGaps run={run} entries={[real]} />);
  const row = screen.getByRole("row", { name: /No legal permission is inferred from payments/ });
  expect(row.firstElementChild).toHaveTextContent("Minor");
});

it("counts a gap written with a word no rule names as Minor, in the totals and the grid", () => {
  const odd = [entry("CP-1", [["Odd word gap", "Moderate", "x"]])];
  render(<EvidenceGaps run={run} entries={odd} />);
  render(<GapSummary run={run} entries={odd} />);
  expect(
    within(screen.getByLabelText("Gaps by severity")).getByText("Minor").closest("div"),
  ).toHaveTextContent("1");
  expect(
    screen.getByRole("button", { name: "Financial foundation, Minor: 1" }),
  ).toBeInTheDocument();
  // G-5: Evidence also lists the figures not drawn (a list of its own), so the list asked for is Highest gaps.
  expect(
    within(screen.getByRole("region", { name: "Gaps summary" })).getByRole("list"),
  ).toHaveTextContent("Odd word gap");
});

it("gives each severity a distinct mark", () => {
  const sevs = ["Critical", "Material", "Minor", "Scope limit"];
  const gapEntry = entry(
    "CP-1",
    sevs.map((s) => [`${s} gap`, s, "x"]),
  );
  render(<EvidenceGaps run={run} entries={[gapEntry]} />);
  const t = within(screen.getByRole("table", { name: "Recorded gaps" }));
  expect(new Set(sevs.map((s) => t.getByText(s).querySelector("span")?.className)).size).toBe(4);
});
