import { readFileSync } from "node:fs";
import path from "node:path";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import type { OutputEntry } from "../../publishedReport";
import { Modules } from "../Modules";
import { entry, section, table } from "../overview/rows.fixture";
import { leadProps } from "./fixtures/load";
import { sectionsOf } from "./markdown.fixture";

afterEach(cleanup);

function credit(sections: OutputEntry["sections"]) {
  const output = entry("CP-2", [], sections);
  const { run, snapshot, view } = leadProps(output);
  render(
    <Modules
      run={run}
      snapshot={{ ...snapshot, chips: {} }}
      module="CP-2"
      view={{
        ...view,
        modules: [
          { id: "CP-2", name: "Fundamental credit", state: "Delivered", outputs: [output] },
        ],
      }}
    />,
  );
}

const found = { heading: "Findings", level: 2, line: 1, blocks: [] };

function passage(heading: string, line: number, text: string): OutputEntry["sections"][number] {
  return {
    heading,
    level: 3,
    line,
    blocks: [{ type: "text", line: line + 1, end: line + 1, text }],
  };
}

it("preserves published ranks and leaves repeated or unwritten ranks open", () => {
  credit([
    found,
    section(
      "cp2.cp_model_strengths_weaknesses",
      10,
      table(
        11,
        [
          "direction",
          "rank",
          "label",
          "mechanism",
          "evidence_ids",
          "status",
          "source_id",
          "source_locator",
          "as_of",
          "Source",
          "Figure",
          "Credit effect",
        ],
        [
          [
            "STRENGTH",
            "2",
            "Known rank",
            "Repeat demand",
            "M2",
            "READY",
            "annual.txt",
            "p. 4",
            "2024-09-30",
            "annual.txt",
            "3.29x",
            "Supports servicing",
          ],
          ["STRENGTH", "3", "Conflicting rank A", "", "M3", "READY", "", "", ""],
          ["STRENGTH", "3", "Conflicting rank B", "", "M4", "READY", "", "", ""],
        ],
      ),
    ),
  ]);
  const strengths = within(screen.getByRole("list", { name: "Strengths" }));
  const rows = strengths.getAllByRole("listitem");
  expect(rows[0]).toHaveTextContent("#1–");
  expect(rows[1]).toHaveTextContent("#2Known rank");
  expect(rows[1]).toHaveTextContent("Credit effectSupports servicing");
  const known = strengths.getByText("Known rank").closest("li");
  if (!known) throw new Error("Ranked item is missing");
  expect(within(known).getByRole("link", { name: "Source for Known rank: 3.29x" })).toHaveAttribute(
    "href",
    expect.stringMatching(/-13$/),
  );
  expect(rows[2]).toHaveTextContent("#3–");
  expect(strengths.queryByText("Conflicting rank A")).toBeNull();
});

it("keeps unranked prose and leaves missing outlook horizons in place", () => {
  credit([
    found,
    passage("Strengths and weaknesses", 8, "A located finding."),
    passage(
      "Key findings",
      11,
      "The synthetic issuer's cover is thin at 3.1x.\nBasis: annual.txt, page 2",
    ),
    passage(
      "Outlook and qualitative downside",
      15,
      "Over the next 12 months to 24 months, funding matters.",
    ),
  ]);
  const ranks = within(screen.getByRole("region", { name: "Ranked strengths and weaknesses" })); // G-6
  // C-S2-I2: a lead-less paragraph is drawn in full, no control to open
  expect(ranks.getByText("A located finding.")).toBeVisible();
  const outlook = within(screen.getByRole("region", { name: "Outlook" })); // G-6
  const near = within(outlook.getByRole("region", { name: "12–24m" }));
  // C-S2-I2: drawn in full
  expect(near.getByText("Over the next 12 months to 24 months, funding matters.")).toBeVisible();
  expect(within(outlook.getByRole("region", { name: "3–5y" })).getByText("–")).toBeVisible();
  expect(screen.getByText("The synthetic issuer's cover is thin at 3.1x.")).toBeVisible();
  expect(document.getElementById("module-slot-findings")).toBeNull();
  // G-6: the transmission slot read nothing, so it draws no card.
  expect(document.querySelectorAll("[id^=module-slot-]")).toHaveLength(2); // G-6
});

it("draws no cards when the module states it could not assess the issuer", () => {
  credit([
    found,
    passage("Bottom line", 3, "Not assessable: the issuer files were not supplied."),
    passage(
      "Outlook and qualitative downside",
      15,
      "Over the next 12 months to 24 months, an older draft expected stable funding.",
    ),
  ]);
  // G-6: every slot read nothing, so no card is drawn and the older draft is not shown.
  expect(document.querySelectorAll("[id^=module-slot-]")).toHaveLength(0); // G-6
  expect(screen.queryByRole("region", { name: "Outlook" })).toBeNull(); // G-6
  expect(screen.queryByText(/older draft/)).toBeNull();
});

const replay = readFileSync(
  path.resolve(import.meta.dirname, "fixtures", "cp2_tdg_replay.md"),
  "utf8",
);

/** The replay as an older handoff: no typed strengths and weaknesses table, only T2.10. */
const untyped = replay.replace(/### cp2\.cp_model_strengths_weaknesses[\s\S]*?(?=\n### cpdr)/, "");

const cards = (name: string) =>
  within(screen.getByRole("list", { name }))
    .getAllByRole("listitem")
    .map((item) => item.textContent);

/** Opens Records on the registers table whose title ends with the words for rows not ranked. */
function unrankedRecord(title: string) {
  const records = within(screen.getByRole("region", { name: "Statements and records" })); // G-6
  fireEvent.click(records.getByRole("button", { name: "Show records" }));
  const kind = records.queryByRole("button", { name: /^Registers/ });
  if (kind) fireEvent.click(kind);
  const name = `${title}: rows not shown in the ranking`;
  const tab = records.queryByRole("button", { name });
  if (tab) fireEvent.click(tab);
  expect(records.getByRole("heading", { name })).toBeVisible();
  return within(records.getByRole("table"));
}

// H1: T2.10 ranks both directions in one sequence (REF_CP-2 step 10).
it("ranks the materiality filter within each side and draws each rank as written", () => {
  credit(sectionsOf(untyped));
  expect(cards("Strengths")).toEqual([
    expect.stringMatching(/^#2Certified installed-base replacement economics/),
    expect.stringMatching(/^#3Cash conversion and paid-interest protection/),
    expect.stringMatching(/^#6Deferred major principal wall and demonstrated access/),
  ]);
  expect(cards("Weaknesses")).toEqual([
    expect.stringMatching(/^#1Cash extraction and leverage reset/),
    expect.stringMatching(/^#4Nearer receivables funding and cash timing/),
    expect.stringMatching(/^#5Recurrent adjustment categories/),
  ]);
});

const FILTER = ["Rank", "Driver", "Risk Mechanic", "Credit Implication", "Direction"];

it("claims no rank for an empty place and keeps every unshown filter row in Records", () => {
  credit([
    found,
    { heading: "Analytical appendix", level: 3, line: 9, blocks: [] },
    section(
      "T2.10 Materiality filter",
      10,
      table(11, FILTER, [
        ["2", "Driver two", "m", "e", "Positive"],
        ["5", "Driver five", "m", "e", "Positive"],
        ["7", "Driver seven", "m", "e", "Positive"],
        ["9", "Driver nine", "m", "e", "Positive"],
        ["1", "Driver one", "m", "e", "Negative"],
        ["", "Driver unranked", "m", "e", "Negative"],
        ["3", "Driver mixed", "m", "e", "Mixed"],
      ]),
    ),
  ]);
  expect(cards("Strengths").join()).not.toContain("Driver nine");
  expect(cards("Weaknesses")).toEqual([
    expect.stringMatching(/^#1Driver one/),
    expect.stringMatching(/^–/),
    expect.stringMatching(/^–/),
  ]);
  const record = unrankedRecord("Materiality filter");
  for (const driver of ["Driver nine", "Driver unranked", "Driver mixed"])
    expect(record.getByText(driver)).toBeVisible();
  expect(record.queryByText("Driver two")).toBeNull();
});

// M1 and H1: the typed ledger permits ranks 1 to 5 (REF_CP-2 step 06).
const TYPED = [
  "direction",
  "rank",
  "label",
  "mechanism",
  "evidence_ids",
  "status",
  "source_id",
  "source_locator",
  "as_of",
];
const typed = (direction: string, rank: string, label: string) => [
  direction,
  rank,
  label,
  `Mechanism of ${label}`,
  "M9",
  "READY",
  "annual.txt",
  "p. 4",
  "2024-09-30",
];

it("keeps typed ledger ranks four and five in Records, without their source identities", () => {
  credit([
    found,
    section(
      "cp2.cp_model_strengths_weaknesses",
      10,
      table(
        11,
        TYPED,
        ["1", "2", "3", "4", "5"].map((rank) => typed("STRENGTH", rank, `Typed ${rank}`)),
      ),
    ),
  ]);
  const record = unrankedRecord("Fundamental credit model strengths weaknesses");
  expect(record.getByText("Typed 4")).toBeVisible();
  expect(record.getByText("Mechanism of Typed 5")).toBeVisible();
  expect(record.queryByText("Typed 1")).toBeNull();
  expect(record.getByRole("columnheader", { name: "As of" })).toBeVisible();
  for (const held of ["M9", "annual.txt", "p. 4"]) expect(record.queryByText(held)).toBeNull();
});

it("fills a typed card's credit effect only from the one filter row naming the same driver", () => {
  credit([
    found,
    section(
      "cp2.cp_model_strengths_weaknesses",
      10,
      table(11, TYPED, [
        typed("STRENGTH", "1", "Same driver"),
        typed("STRENGTH", "2", "Twice written"),
        typed("STRENGTH", "3", "Other side only"),
        typed("WEAKNESS", "1", "Similar driver"),
      ]),
    ),
    section(
      "T2.10 Materiality filter",
      30,
      table(31, FILTER, [
        ["1", "**Same  driver**", "m", "The module's own effect", "Positive"],
        ["2", "Twice written", "m", "First effect", "Positive"],
        ["3", "Twice written", "m", "Second effect", "Positive"],
        ["4", "Other side only", "m", "Negative effect", "Negative"],
        ["5", "Similar driver economics", "m", "Near effect", "Negative"],
      ]),
    ),
  ]);
  const [first, second, third] = cards("Strengths");
  expect(first).toContain("Credit effectThe module's own effect");
  expect(second).toContain("Credit effect–");
  expect(third).toContain("Credit effect–");
  expect(cards("Weaknesses")[0]).toContain("Credit effect–");
  const ranks = within(screen.getByRole("list", { name: "Strengths" }));
  expect(
    ranks.getByRole("link", { name: "Source for Same driver: credit effect" }),
  ).toHaveAttribute("href", expect.stringMatching(/-33$/));
  const twice = ranks.getAllByRole("listitem")[1];
  if (!twice) throw new Error("Second card is missing");
  // The gap control is named by its state; its subject is the button's description.
  const gap = twice.querySelector('[aria-description*="Twice written, credit effect"]');
  if (!gap) throw new Error("Gap control is missing");
  fireEvent.click(gap);
  expect(screen.getByRole("dialog")).toHaveTextContent("not in this run");
});

// H2: REF_CP-2 step 08 names "Short-term outlook: 12-24 months" and "Medium-term outlook: 3-5 years".
const horizon = (name: string) =>
  within(within(screen.getByRole("region", { name: "Outlook" })).getByRole("region", { name })); // G-6

it.each([
  ["Over the next 12–24 months, near text.", "Over the next three to five years, later text."],
  ["Over the next 12 to 24 months, near text.", "Over the next 3-5 years, later text."],
  ["Short-term outlook: near text.", "Medium-term outlook: later text."],
  [
    "**Short-term outlook (12-24 months):** near text.",
    "**Medium-term outlook (3–5 years):** later text.",
  ],
  ["Over 12-24 months, near text.", "In the medium term, later text."],
  ["In the near term, near text.", "Over three to five years, later text."],
])("places %j and %j in their horizons", (near, later) => {
  credit([found, passage("Outlook", 8, near), passage("Outlook", 12, later)]);
  for (const [name, text] of [
    ["12–24m", "near text."],
    ["3–5y", "later text."],
  ] as const) {
    // C-S2-I2: drawn in full
    expect(horizon(name).getByText(text, { exact: false })).toBeVisible();
    expect(horizon(name).queryByText("–")).toBeNull();
  }
});

it("draws an outlook paragraph it cannot place beneath the horizons", () => {
  credit([
    found,
    passage("Outlook and qualitative downside", 8, "Over the next 12–24 months, near text."),
    passage("Outlook and qualitative downside", 12, "Sector tailwinds are modest."),
    passage("Outlook and qualitative downside", 16, "Over the next 12 months, one year only."),
  ]);
  const outlook = within(screen.getByRole("region", { name: "Outlook" })); // G-6
  // C-S2-I2: drawn in full, no "Other outlook passages" control
  expect(outlook.getByText("Sector tailwinds are modest.")).toBeVisible();
  expect(outlook.getByText("Over the next 12 months, one year only.")).toBeVisible();
  expect(horizon("12–24m").queryByText(/tailwinds|one year only/)).toBeNull();
});

it("keeps the written Findings with no empty rank or horizon shells", () => {
  credit([found, passage("Key findings", 12, "The synthetic issuer's cover is thin at 3.1x.")]);
  expect(screen.getByText("The synthetic issuer's cover is thin at 3.1x.")).toBeVisible();
  expect(screen.queryByRole("list", { name: "Strengths" })).toBeNull();
  expect(screen.queryByRole("list", { name: "Weaknesses" })).toBeNull();
  expect(screen.queryByRole("region", { name: "12–24m" })).toBeNull();
  expect(screen.queryByRole("region", { name: "3–5y" })).toBeNull();
  const sources = screen
    .getAllByRole("button", { name: /^Sources.*gap/i })
    .find((button) => button.getAttribute("aria-description") === "Sources for this module");
  if (!sources) throw new Error("Module Sources control is missing");
  fireEvent.click(sources);
  const pane = within(screen.getByRole("dialog"));
  expect(pane.getByRole("link", { name: "Open in Evidence" })).toHaveAttribute(
    "href",
    "#evidence/missing/CP-2",
  );
});

it("shows source-written prognosis without inventing an Outlook horizon", () => {
  credit([found, passage("Outlook and qualitative downside", 12, "Sector tailwinds are modest.")]);
  const outlook = within(screen.getByRole("region", { name: "Outlook" }));
  expect(outlook.getByText("Sector tailwinds are modest.")).toBeVisible();
  expect(outlook.queryByRole("region", { name: "12–24m" })).toBeNull();
  expect(outlook.queryByRole("region", { name: "3–5y" })).toBeNull();
  fireEvent.click(outlook.getByRole("button", { name: "Show sources for this passage" }));
  const drawer = within(screen.getByRole("dialog"));
  expect(drawer.getByRole("link", { name: "Open in Evidence" })).toHaveAttribute(
    "href",
    expect.stringMatching(/#evidence\/.*-13$/),
  );
});
