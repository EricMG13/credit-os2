import { readFileSync } from "node:fs";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { JudgementRow } from "../overview/JudgementRow";
import { fixedResizeObserver } from "../overview/resize.fixture";
import { table } from "../overview/rows.fixture";
import { CommitteeLead } from "./committee";
import { leadProps, markdownHandoff, tableSection } from "./lead.fixture";
import { modulePage } from "./lead.page";
import { LaneTile } from "./parts";
import { proofHandoff } from "./proof.fixture";
import { RatingRegister } from "./ratingRegister";
import { securityPage } from "./security.fixture";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

it.each([
  "./cpdr.tsx",
  "./committee.tsx",
  "./securityMatrix.tsx",
  "./ratingRegister.tsx",
  "./parts.tsx",
  "../overview/JudgementRow.tsx",
])("%s uses the motion disclosure throughout", (file) => {
  const source = readFileSync(new URL(file, import.meta.url), "utf8");
  expect(source.match(/<details\b|\bmotion-none\b/u)?.[0]).toBeUndefined();
});

function panelOf(trigger: HTMLElement) {
  expect(trigger).toBeInstanceOf(HTMLButtonElement);
  const id = trigger.getAttribute("aria-controls");
  expect(id).toBeTruthy();
  const panel = document.getElementById(id ?? "");
  if (!panel) throw new Error("The controlled panel must stay mounted");
  return panel;
}

function expectState(trigger: HTMLElement, panel: HTMLElement, open: boolean) {
  expect(trigger).toHaveAttribute("aria-expanded", String(open));
  if (open) {
    expect(panel).not.toHaveAttribute("hidden");
    expect(panel).toBeVisible();
  } else {
    expect(panel).toHaveAttribute("hidden", "until-found");
    expect(panel).not.toBeVisible();
    expect(within(panel).queryAllByRole("link")).toHaveLength(0);
    expect(within(panel).queryAllByRole("button")).toHaveLength(0);
  }
}

function expectDisclosure(trigger: HTMLElement, content: string, size?: string) {
  const panel = panelOf(trigger);
  expect(trigger.tabIndex).toBe(0);
  expect(panel).toHaveTextContent(content);
  expect(trigger.querySelectorAll('svg[aria-hidden="true"]')).toHaveLength(1);
  if (size) expect(trigger).toHaveClass(size);
  expectState(trigger, panel, false);
  fireEvent.click(trigger);
  expectState(trigger, panel, true);
  fireEvent.click(trigger);
  expectState(trigger, panel, false);
  expect(panelOf(trigger)).toBe(panel);
}

it("opens each research question while retaining its full wrapping label", () => {
  const question = "How does a prolonged refinancing delay affect the issuer's debt service?";
  const answer = "The debt service reserve absorbs the first shortfall.";
  const uncertainty = "Lender consent to the reserve release remains outstanding.";
  // U15-02 (5f1df3d18, cpdr.test.tsx): the answer is drawn on first read, and the question opens a
  // disclosure only when its linked answer carries authored contrary evidence or uncertainty.
  const handoff = markdownHandoff("CP-DR", "## Findings");
  handoff.sections.push(
    tableSection(
      "TDR.1 — Locked questions",
      table(20, ["question_id", "text"], [["q-1", question]]),
    ),
    tableSection(
      "TDR.3 — Answers",
      table(
        30,
        ["question_id", "answer_state", "answer", "contrary", "uncertainty"],
        [["q-1", "answered", answer, "", uncertainty]],
      ),
    ),
  );
  render(modulePage(handoff, "CP-DR", "Research questions"));
  const trigger = screen.getByRole("button", { name: question });
  const label = within(trigger).getByText(question, { exact: true });
  expect(label.closest(".wrap-anywhere")).toBeTruthy();
  expect(trigger.closest("li")?.contains(trigger.closest(".flex-1"))).toBe(true);
  expect(within(trigger.closest("li") as HTMLElement).getByText(answer)).toBeVisible();
  expectDisclosure(trigger, uncertainty, "min-h-8");
});

const evidence =
  "Lower operating cash flow limits the issuer's options. " +
  "The company would draw on reserves before raising new debt. ".repeat(4) +
  "A supplier extension carries an additional fee.";

function committee() {
  const points = Array.from({ length: 9 }, (_, at) => [
    "r" + String(at + 1),
    "Point " + String(at + 1),
    "Counter",
    at === 8 ? evidence : "Cash balance",
    "Higher costs",
    "Refinancing progress",
    "n/a",
  ]);
  const entry = markdownHandoff("CP-6", "## Findings");
  entry.sections.push(
    tableSection(
      "T6A.4",
      table(
        20,
        [
          "Item",
          "CP-2 row",
          "Counter-case",
          "Evidence for",
          "Evidence against",
          "What would change the view",
          "Basis",
        ],
        points,
      ),
    ),
  );
  render(<CommitteeLead {...leadProps(entry)} />);
  const tile = within(screen.getByRole("region", { name: "Challenged points" }));
  const outer = tile.getByRole("button", { name: "Show 1 more point" });
  const outerPanel = panelOf(outer);
  // The inner button remains in the DOM when the outer disclosure is closed.
  const inner = outerPanel.querySelector<HTMLButtonElement>("button[aria-controls][aria-expanded]");
  if (!inner) throw new Error("The folded committee point must retain its text disclosure");
  expect(inner).toHaveTextContent(/^Show more$/u);
  return { outer, outerPanel, inner, innerPanel: panelOf(inner) };
}

it("toggles the overflow points and their clamped text independently", () => {
  const { outer, inner } = committee();
  expectDisclosure(outer, "Point 9", "min-h-8");
  fireEvent.click(outer);
  expectDisclosure(inner, evidence, "min-h-8");
  for (const trigger of [outer, inner]) {
    expect(trigger).toHaveClass("max-[480px]:min-h-11", "focus-visible:outline-2");
  }
  expect(outer).toHaveAttribute("aria-expanded", "true");
});

it.each([true, false])(
  "reveals a nested match when the outer disclosure starts open=%s",
  (open) => {
    const { outer, outerPanel, inner, innerPanel } = committee();
    if (open) fireEvent.click(outer);
    expectState(outer, outerPanel, open);
    expect(inner).toHaveAttribute("aria-expanded", "false");
    expect(innerPanel).toHaveAttribute("hidden", "until-found");

    fireEvent(innerPanel, new Event("beforematch", { bubbles: true }));

    expectState(outer, outerPanel, true);
    expectState(inner, innerPanel, true);
    expect(within(innerPanel).getByText(evidence, { exact: true })).toBeVisible();
  },
);

it("keeps the rationale button's visible cue and instrument-specific accessible name", () => {
  render(securityPage(proofHandoff("CP-3")));
  const trigger = screen.getByRole("button", { name: "Why Synthetic unsecured notes" });
  expect(trigger.querySelector(".sr-only")).toHaveTextContent(/^Synthetic unsecured notes$/u);
  expectDisclosure(trigger, "Recovery basis unavailable", "min-h-8");
});

it("keeps historical ratings in their bordered disclosure card", () => {
  render(
    <RatingRegister
      table={table(
        10,
        ["Agency", "Issuer/instrument", "Rating", "Outlook/watch", "Effective date", "Status"],
        [["Example Ratings", "Issuer", "B3", "Stable", "2024-09-30", "Superseded"]],
      )}
      href={(line) => "#evidence/run/rating-" + String(line)}
    />,
  );
  const trigger = screen.getByRole("button", { name: "Other rating records" });
  expect(trigger.closest(".rounded-ds-sm.border.border-border-hairline.p-3")).toBeTruthy();
  expectDisclosure(trigger, "Superseded");
});

it.each([
  ["withheld", "The yield comparison is unavailable."],
  ["blocked", "Not assessable: market quotes were not verified."],
])("keeps the table as written for the %s market chart", (_, bottomLine) => {
  const handoff = markdownHandoff("CP-3D", "## Findings\n\n### Bottom line\n\n" + bottomLine);
  handoff.sections.push(
    tableSection(
      "Chart data: yield against maturity",
      table(
        20,
        [
          "Instrument",
          "Maturity date",
          "Yield",
          "Spread",
          "Quote date",
          "Source class",
          "Reporting unit",
          "Basis and limitation",
        ],
        [
          [
            "Callable 2029 notes",
            "2029-06-30",
            "6.2",
            "247 bp",
            "2025-03-31",
            "Last trade",
            "%",
            "An indicative level.",
          ],
        ],
      ),
    ),
  );
  render(modulePage(handoff, "CP-3D", "Market analysis"));
  const tile = within(screen.getByRole("region", { name: "Yield against maturity" }));
  const trigger = tile.getByRole("button", { name: "The table as written" });
  expectDisclosure(trigger, "Callable 2029 notes", "min-h-11");
});

it("opens the folded dated rows and gives focus to the row named by the axis", () => {
  // The axis needs a measured plot before it draws its buttons. jsdom has no layout.
  vi.stubGlobal("ResizeObserver", fixedResizeObserver(1100));
  const events = [1, 2, 3, 4, 5].map((n) => {
    const date = "2026-0" + String(n) + "-15";
    const time = Date.parse(date);
    return {
      date,
      precision: "day",
      published: "",
      event: "Maturity " + String(n),
      status: "Scheduled — maturity",
      relevance: "",
      category: "Scheduled" as const,
      from: time,
      to: time,
      line: n + 10,
    };
  });
  render(
    <LaneTile
      label="Refinancing dates"
      title="Refinancing dates"
      span={12}
      lane={{ state: "ready", line: 9, events, unplaced: [] }}
      href={(line) => "#evidence/run/maturity-" + String(line)}
    />,
  );
  const trigger = screen.getByRole("button", { name: "Show the other 2 dated rows" });
  expect(trigger).toHaveClass("sm:min-h-8");
  expectDisclosure(trigger, "Maturity 5", "min-h-11");
  const panel = panelOf(trigger);
  const mark = within(screen.getByTestId("event-axis")).getByRole("button", {
    name: /^Maturity 5,/u,
  });
  fireEvent.click(mark);
  expectState(trigger, panel, true);
  const row = within(panel).getByText("Maturity 5", { exact: true }).closest("li");
  expect(row?.id).toBe(mark.getAttribute("aria-controls"));
  expect(row).toHaveFocus();
});

it("keeps the overview judgement table under its named disclosure", () => {
  const handoff = markdownHandoff("CP-6", "## Findings");
  handoff.sections.push(
    tableSection("Key findings", table(20, ["Metric", "Value"], [["Senior leverage", "3.6x"]])),
  );
  const { snapshot, run, view, entry } = leadProps(handoff);
  render(<JudgementRow snapshot={snapshot} run={run} view={{ ...view, lead: entry }} />);
  const trigger = screen.getByRole("button", { name: "Read the module's text" });
  expectDisclosure(trigger, "Senior leverage", "min-h-8");
});
