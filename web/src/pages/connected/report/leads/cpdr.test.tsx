import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import type { OutputEntry } from "../../publishedReport";
import { table } from "../overview/rows.fixture";
import { EVENT_HEADERS, markdownHandoff, tableSection } from "./lead.fixture";
import { modulePage } from "./lead.page";
import { proofHandoff } from "./proof.fixture";

afterEach(cleanup);

const NAMES = [
  "Research questions and answers",
  "Causal downside and monitoring",
  "Research catalysts",
  "Findings",
  "Statements and records",
];

const page = (entry: OutputEntry) => modulePage(entry, "CP-DR", "Research questions");

// G-6: a slot that read nothing draws no card, so each test names the cards its handoff fills.
function assertOrder(drawn: readonly string[]) {
  const regions = screen
    .getAllByRole("region")
    .map((region) => region.getAttribute("aria-label"))
    .filter((name): name is string => name !== null && NAMES.includes(name));
  expect(regions).toEqual(drawn); // G-6
}

function lockedQuestionsFixture() {
  const made = markdownHandoff("CP-DR", "## Findings");
  made.sections.push(
    tableSection(
      "TDR.1 — Locked questions",
      table(
        20,
        ["question_id", "text"],
        [
          ["scope-1", "How are costs measured?"],
          ["scope-2", "How strong is demand?"],
          ["scope-3", "What could reset the outlook?"],
        ],
      ),
    ),
    tableSection(
      "TDR.3 — Answers",
      table(
        30,
        ["question_id", "answer_state", "answer", "contrary", "uncertainty"],
        [
          ["scope-2", "answered", "Demand was flat.", "", ""],
          [
            "scope-1",
            "partly",
            "The issuer states USD 50 million.",
            "Peers report different costs.",
            "The perimeter is unresolved.",
          ],
          ["scope-3", "answered", "Conflicting answer one.", "", ""],
          ["scope-3", "answered", "Conflicting answer two.", "", ""],
          ["total", "3", "Aggregate count.", "", ""],
        ],
      ),
    ),
  );
  return made;
}

it("joins the locked questions to their answers by ID in brief order", () => {
  render(page(lockedQuestionsFixture()));
  assertOrder(["Research questions and answers", "Statements and records"]); // G-6
  const questions = within(screen.getByRole("region", { name: NAMES[0] })); // G-6
  const rows = questions.getAllByRole("listitem");
  expect(rows[0]).toHaveTextContent("How are costs measured?");
  expect(rows[1]).toHaveTextContent("How strong is demand?");
  fireEvent.click(questions.getByText("How are costs measured?"));
  expect(questions.getByText("The issuer states USD 50 million.")).toBeVisible();
  expect(questions.getByText("Peers report different costs.")).toBeVisible();
  expect(questions.getByText("The perimeter is unresolved.")).toBeVisible();
  expect(
    questions.getByRole("link", { name: "Source for How are costs measured?" }),
  ).toHaveAttribute("href", expect.stringMatching(/-22$/));
  expect(
    questions.getByRole("link", { name: "Source for Answer to How are costs measured?" }),
  ).toHaveAttribute("href", expect.stringMatching(/-33$/));
  fireEvent.click(questions.getByText("What could reset the outlook?"));
  expect(questions.getByText("Value not available")).toBeVisible();
  expect(questions.queryByText(/Conflicting answer|Aggregate count|scope-[0-9]/)).toBeNull();
});

it("uses the written executive question and answer even when there is no locked brief", () => {
  const made = markdownHandoff(
    "CP-DR",
    "## Findings\n\n### Causal synthesis and scenarios\n\nLead: Traffic shock lifts leverage\nA traffic shock would lift leverage.",
  );
  made.sections.push(
    tableSection(
      "Executive answer",
      table(20, ["Question", "Answer", "Source"], [["Competition", "Answered", "annual.txt p. 1"]]),
    ),
  );
  render(page(made));
  assertOrder([
    "Research questions and answers",
    "Causal downside and monitoring",
    "Statements and records",
  ]); // G-6
  const questions = within(screen.getByRole("region", { name: NAMES[0] })); // G-6
  fireEvent.click(questions.getByText("Competition"));
  expect(questions.getByText("Answered")).toBeVisible();
  expect(questions.getAllByRole("link", { name: /^Source for/ })).toHaveLength(1);
  expect(questions.queryByText(/annual\.txt/)).toBeNull();
  const downside = within(screen.getByRole("region", { name: NAMES[1] })); // G-6
  expect(downside.getByText("Traffic shock lifts leverage")).toBeVisible();
  expect(downside.getByText("A traffic shock would lift leverage.")).toBeVisible();
  expect(downside.queryByRole("button", { name: "Read more" })).toBeNull();
});

it("keeps an older written synthesis and its catalyst gap in their fixed places", () => {
  render(
    page(
      markdownHandoff(
        "CP-DR",
        [
          "## Findings",
          "### Research synthesis",
          "**Competition — answered with a concentration limitation.** The count was not reported.",
          "The result remains partial.",
          "### Events: Research catalysts",
          "Not supplied: no dated research catalyst established.",
        ].join("\n\n"),
      ),
    ),
  );
  assertOrder(["Research questions and answers", "Research catalysts", "Statements and records"]); // G-6
  const questions = within(screen.getByRole("region", { name: NAMES[0] })); // G-6
  // C-S2-I (O-20 extended): a lead-less paragraph is drawn in full, not behind a summary.
  expect(questions.getByText(/The count was not reported/)).toBeVisible();
  expect(questions.getByText("The result remains partial.")).toBeVisible();
  const catalysts = within(screen.getByRole("region", { name: NAMES[2] })); // G-6
  // C-S2-I2: drawn in full
  expect(
    catalysts.getByText("Not supplied: no dated research catalyst established."),
  ).toBeVisible();
});

it("keeps dated catalysts in order, gaps in place and unrelated drawings under Records", () => {
  const made = proofHandoff("CP-DR");
  made.sections.push(
    tableSection(
      "Map: Other relationships",
      table(
        220,
        ["From", "Relationship", "Edge type", "To", "Evidence"],
        [["Other unit", "Unrelated relationship", "Other stated", "Other target", "Filing p. 1"]],
      ),
    ),
  );
  render(page(made));
  expect(document.getElementById("module-slot-research-findings")).toBeNull();
  assertOrder(["Findings", "Research catalysts", "Statements and records"]); // G-6
  expect(screen.queryByRole("region", { name: NAMES[0] })).toBeNull(); // G-6
  expect(screen.getByRole("list", { name: NAMES[2] }).parentElement).not.toHaveClass("max-w-3xl");
  const list = within(screen.getByRole("list", { name: NAMES[2] }));
  const events = list.getAllByRole("listitem");
  expect(events.map((item) => item.textContent)).toEqual([
    expect.stringContaining("2025-03-31"),
    expect.stringContaining("2025-06"),
    expect.stringContaining("2025-Q3"),
    expect.stringContaining("2026"),
  ]);
  expect(list.getByRole("link", { name: "Source for Synthetic note" })).toHaveAttribute(
    "href",
    expect.stringContaining("#evidence/"),
  );
  expect(screen.queryByText("Unrelated relationship")).toBeNull();
  const records = within(screen.getByRole("region", { name: NAMES[4] })); // G-6
  fireEvent.click(records.getByRole("button", { name: "Show records" }));
  expect(records.getByText("Other relationships")).toBeVisible();
});

it("keeps an explicit whole-lane gap and an unplaced event distinct", () => {
  const made = markdownHandoff("CP-DR", "## Findings");
  const reason = "Not supplied: no dated catalyst was established";
  made.sections.push(
    tableSection(
      "Events: Research catalysts",
      table(90, EVENT_HEADERS, [[reason, reason, reason, reason, reason, reason, reason]]),
    ),
  );
  const { rerender } = render(page(made));
  const card = document.getElementById("module-slot-research-catalysts")?.parentElement;
  expect(card).toHaveClass("col-span-12");
  let region = within(screen.getByRole("region", { name: NAMES[2] })); // G-6
  expect(region.getByText("No dated catalyst was established")).toBeVisible();
  expect(region.queryByRole("list", { name: /rows not placed/ })).toBeNull();
  made.sections.pop();
  made.sections.push(
    tableSection(
      "Events: Research catalysts",
      table(90, EVENT_HEADERS, [
        ["TBD", "unknown", "—", "Watch note", "Scheduled — review", "Filing", "Costs"],
      ]),
    ),
  );
  rerender(page(made));
  region = within(screen.getByRole("region", { name: NAMES[2] })); // G-6
  expect(region.getByRole("list", { name: /rows not placed/ })).toHaveTextContent("Watch note");
  expect(region.getByRole("link", { name: "Source for Watch note" })).toHaveAttribute(
    "href",
    expect.stringMatching(/-92$/),
  );
});

it("draws no slot card when the module is blocked", () => {
  render(
    page(
      markdownHandoff(
        "CP-DR",
        "## Findings\n\n### Bottom line\n\nNot assessable: no research brief was approved.",
      ),
    ),
  );
  assertOrder(["Statements and records"]); // G-6
  expect(screen.getByText("Not assessable: no research brief was approved.")).toBeVisible();
  for (const name of NAMES.slice(0, -1)) expect(screen.queryByRole("region", { name })).toBeNull(); // G-6
});

it("U15-02 exposes a locked answer and its own source on first read", () => {
  render(page(lockedQuestionsFixture()));
  const questions = within(screen.getByRole("region", { name: NAMES[0] }));
  const rows = questions.getAllByRole("listitem");
  expect(rows).toHaveLength(3);
  const costs = within(rows[0] as HTMLElement);
  const demand = within(rows[1] as HTMLElement);
  const outlook = within(rows[2] as HTMLElement);
  const details = costs.getByRole("button", { name: /How are costs measured\?/u });
  expect(details).toHaveAttribute("aria-expanded", "false");
  expect(costs.getByRole("link", { name: "Source for How are costs measured?" })).toHaveAttribute(
    "href",
    expect.stringMatching(/-22$/u),
  );
  expect
    .soft(costs.queryByText("The issuer states USD 50 million.", { exact: true }))
    .toBeVisible();
  expect.soft(costs.queryByText("partly", { exact: true })).toBeVisible();
  expect
    .soft(costs.queryByRole("link", { name: "Source for Answer to How are costs measured?" }))
    .toHaveAttribute("href", expect.stringMatching(/-33$/u));
  expect.soft(demand.queryByText("Demand was flat.", { exact: true })).toBeVisible();
  expect.soft(demand.queryByText("answered", { exact: true })).toBeVisible();
  expect(outlook.getByText("What could reset the outlook?")).toBeVisible();
  expect(outlook.queryByText(/Conflicting answer|\banswered\b|\bpartly\b/u)).toBeNull();
  expect(outlook.queryByRole("link", { name: /Answer to/u })).toBeNull();

  fireEvent.click(details);
  expect(details).toHaveAttribute("aria-expanded", "true");
  for (const statement of [
    "The issuer states USD 50 million.",
    /Peers report different costs\./u,
    /The perimeter is unresolved\./u,
  ]) {
    const matches = costs.getAllByText(statement);
    expect(matches).toHaveLength(1);
    expect(matches[0]).toBeVisible();
  }
});
