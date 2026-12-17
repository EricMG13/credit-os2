import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { Answers, Summary } from "../api";
import { ReviewSheet } from "./ReviewSheet";

afterEach(cleanup);

const LONG_FILE = "Northbridge_Group_Annual_Report_and_Accounts_2025_Final_Audited_Version.txt";
const LONG_ISSUER = "Northbridge_Group_Holdings_Limited_Senior_Secured_Notes_Issuer_Entity_Name";

const answers: Answers = {
  context: {
    run: { as_of: "2025-12-31", pathway: "credit_snapshot", case_kind: "synthetic" },
    identity: { issuer_name: LONG_ISSUER, issuer_id: "northbridge" },
  },
  modules: [],
  max_turns: 10,
  level: "basic",
  model: "gpt",
  effort: "balanced",
  submitted_by: "Analyst",
};

const summary: Summary = {
  error: "",
  digest: "server-approved",
  cap: "30",
  documents: [{ source: LONG_FILE, kind: "annual_report" }],
  ignored: [],
  modules: ["CP-0"],
  items: [
    {
      id: "run:no-agreement",
      scope: "run",
      outcome: "gap",
      reason: "No agreement is chosen among the documents.",
      fix: "Add the executed agreement.",
    },
  ],
  omitted: [],
  changes: "first run",
  model: "gpt",
  effort: "balanced",
};

function renderSheet(review: { answers: Answers; summary: Summary } = { answers, summary }) {
  return render(
    <ReviewSheet
      review={review}
      accepted={new Set()}
      onAccept={vi.fn()}
      onEdit={vi.fn()}
      onModules={vi.fn()}
      disabled={false}
    />,
  );
}

// The Deep pathway with no agreement chosen: Legal & covenants will refuse, and so will the
// Recovery & fulcrum module that reads it, so the sheet offers to leave both out.
const deepNoAgreement = {
  answers: {
    ...answers,
    context: {
      ...answers.context,
      run: { ...answers.context.run, pathway: "deep_credit_assessment" },
    },
  },
  summary: {
    ...summary,
    items: [
      {
        id: "CP-4:declared-none",
        scope: "CP-4",
        outcome: "will_refuse",
        reason: "Legal documents declared none.",
        fix: "Add the executed agreement.",
        inherited_from: [],
      },
      {
        id: "CP-4C:from:CP-4",
        scope: "CP-4C",
        outcome: "will_refuse",
        reason: "Expected to refuse because it reads CP-4.",
        fix: "",
        inherited_from: ["CP-4"],
      },
    ],
  },
};

const followsInDocument = (first: HTMLElement, second: HTMLElement) =>
  Boolean(first.compareDocumentPosition(second) & Node.DOCUMENT_POSITION_FOLLOWING);

describe("ReviewSheet", () => {
  it("C2-007 draws the decision first, and every echoed input after it behind one closed disclosure", () => {
    renderSheet();
    const decision = screen.getByRole("region", { name: "Review and start" });
    const limits = within(decision).getByRole("region", { name: "Limits to decide" });
    expect(within(decision).queryByRole("region", { name: "What it will cost" })).toBeNull();
    expect(
      within(decision).getByRole("region", { name: "What leaves the building" }),
    ).toBeInTheDocument();
    const trigger = screen.getByRole("button", {
      name: /^Everything Submit sends/u,
      expanded: false,
    });
    const panel = document.getElementById(trigger.getAttribute("aria-controls") ?? "");
    if (!panel) throw new Error("Missing Everything Submit sends panel");
    expect(panel).toHaveAttribute("hidden", "until-found");
    const inputs = within(panel).getByRole("region", { hidden: true });
    expect(inputs).toHaveAttribute("aria-label", "What will run");
    expect(followsInDocument(limits, inputs)).toBe(true);
    expect(decision).not.toContainElement(inputs);
    // One disclosure, closed until opened, holds every input; nothing is left out of it.
    const disclosure = inputs.closest('[hidden="until-found"]');
    expect(disclosure).not.toBeNull();
    expect(disclosure?.id).toBe(trigger.getAttribute("aria-controls"));
    expect(trigger).toHaveTextContent("Everything Submit sends");
    for (const title of ["Issuer and documents", "Purpose and modules", "Context"])
      expect(within(decision).queryByRole("group", { name: title })).toBeNull();
  });

  it("C2-007 still draws every block and its rows, including those that are not given", () => {
    renderSheet();
    fireEvent.click(screen.getByRole("button", { name: /^Everything Submit sends/u }));
    const inputs = screen.getByRole("region", { name: "What will run" });
    for (const title of [
      "Issuer and documents",
      "Purpose and modules",
      "Context",
      "Advanced choices",
    ]) {
      expect(within(inputs).getByRole("group", { name: title })).toBeInTheDocument();
    }
    const context = within(inputs).getByRole("group", { name: "Context" });
    expect(within(context).getAllByText("Not given").length).toBeGreaterThan(0);
    expect(within(inputs).getByText("Documents read")).toBeInTheDocument();
    expect(within(inputs).getAllByRole("button", { name: /^Edit / })).toHaveLength(6);
    expect(
      within(screen.getByRole("region", { name: "Limits to decide" })).getByRole("checkbox", {
        name: "I accept this limit",
      }),
    ).toBeInTheDocument();
  });

  // jsdom has no layout, so the wrapping is held by the classes the Documents step already uses
  // (StartRun.tsx, "wrap-anywhere" with "min-w-0"); the C2-001 probe measures it in a browser.
  it("C2-001 lets an unbroken file name and issuer name wrap inside the sheet", () => {
    renderSheet();
    fireEvent.click(screen.getByRole("button", { name: /^Everything Submit sends/u }));
    const inputs = screen.getByRole("region", { name: "What will run" });
    expect(inputs).toHaveClass("min-w-0", "wrap-anywhere");
    for (const name of ["Issuer and documents", "Purpose and modules", "Context"]) {
      expect(within(inputs).getByRole("group", { name })).toHaveClass("min-w-0");
    }
    const issuer = within(inputs).getByText(LONG_ISSUER);
    const file = within(inputs).getByText(new RegExp(LONG_FILE));
    expect(issuer.closest(".wrap-anywhere")).not.toBeNull();
    expect(file.closest(".wrap-anywhere")).not.toBeNull();
    const limits = screen.getByRole("region", { name: "Limits to decide" });
    expect(limits).toHaveClass("min-w-0", "wrap-anywhere");
  });

  // overflow-wrap: anywhere lowers a flex item's minimum width, so a title that shares a row with
  // the nowrap Edit button is squeezed and split inside a word at 390 px. A wrapping row drops
  // the button below the title instead, and the title then breaks only if one word cannot fit.
  it("C2-001 lets a block's Edit button drop below its title instead of squeezing the title", () => {
    renderSheet();
    fireEvent.click(screen.getByRole("button", { name: /^Everything Submit sends/u }));
    const inputs = screen.getByRole("region", { name: "What will run" });
    for (const name of ["Issuer and documents", "Purpose and modules", "Context"]) {
      const group = within(inputs).getByRole("group", { name });
      const title = within(group).getByRole("heading", { level: 4, name });
      expect(title.parentElement).toHaveClass("flex", "flex-wrap");
      const edit = within(group).getByRole("button", {
        name: name === "Purpose and modules" ? "Edit purpose" : `Edit ${name.toLowerCase()}`,
      });
      expect(edit.parentElement).toBe(title.parentElement);
    }
  });

  // The Button is whitespace-nowrap, so the long Leave out label set the card's minimum width and
  // the card overflowed the 316 px column on the Deep pathway; the label wraps like StartRun's
  // problem button.
  it("C2-001 lets the Leave out label wrap inside the limit card", () => {
    renderSheet(deepNoAgreement);
    const limits = screen.getByRole("region", { name: "Limits to decide" });
    fireEvent.click(screen.getByRole("button", { name: /^How to lift it$/u, expanded: false }));
    const leave = within(limits).getByRole("button", {
      name: "Leave out Legal & covenants and Recovery & fulcrum",
    });
    expect(leave).toHaveClass("max-w-full", "text-left", "whitespace-normal");
    expect(leave).not.toHaveClass("whitespace-nowrap");
    expect(
      within(limits).getByText(/^The report sections of the modules left out are not filled/),
    ).toBeInTheDocument();
  });
});

describe("the files fetched from the SEC", () => {
  const fetched = (name: string, form: string, documentType: string, filed: string) => ({
    name,
    sha256: "c".repeat(64),
    provider: "SEC EDGAR",
    url: `https://www.sec.gov/Archives/edgar/data/1590895/000159089526000032/${name}`,
    accession: "0001590895-26-000032",
    form,
    filed,
    documentType,
    fetchedAt: "2026-11-30T09:15:00Z",
  });

  it("are named with their form and filing date beside the documents read", () => {
    renderSheet({
      answers,
      summary: {
        ...summary,
        public_sources: [
          fetched("SEC 10-Q 2026-10-27 czr-20260930.htm", "10-Q", "10-Q", "2026-10-27"),
          fetched("SEC 8-K 2026-10-27 EX-99.1 ex991.htm", "8-K", "EX-99.1", "2026-10-27"),
        ],
      },
    });
    fireEvent.click(screen.getByRole("button", { name: /^Everything Submit sends/u }));
    const inputs = screen.getByRole("region", { name: "What will run" });
    const heading = within(inputs).getByText("Fetched from the SEC");
    expect(heading.nextElementSibling).toHaveTextContent(
      "SEC 10-Q 2026-10-27 czr-20260930.htm · 10-Q filed 2026-10-27" +
        "SEC 8-K 2026-10-27 EX-99.1 ex991.htm · EX-99.1 of the 8-K filed 2026-10-27",
    );
  });

  it("are not mentioned when none was fetched, or the service does not say", () => {
    renderSheet({ answers, summary: { ...summary, public_sources: [] } });
    expect(screen.queryByText("Fetched from the SEC")).toBeNull();
    cleanup();
    renderSheet();
    expect(screen.queryByText("Fetched from the SEC")).toBeNull();
  });
});

const EARLIER = { id: "run-a", as_of: "2025-09-30", pathway: "credit_snapshot" };
const history = (count: number) =>
  Array.from({ length: count }, (_, index) => ({ ...EARLIER, id: `run-${String(index)}` }));

describe("ReviewSheet comparison history", () => {
  it.each([
    [1, 0, "Compared with 1 earlier run"],
    [3, 0, "Compared with 3 earlier runs"],
    [25, 1, "Compared with 25 earlier runs; 1 older outside the window"],
    [25, 4, "Compared with 25 earlier runs; 4 older outside the window"],
  ])("says %i compared and %i older in one line", (count, overflow, line) => {
    renderSheet({
      answers,
      summary: {
        ...summary,
        prior: EARLIER,
        prior_history: history(count),
        overflow_count: overflow,
      },
    });
    fireEvent.click(screen.getByRole("button", { name: /^Everything Submit sends/u }));
    const context = screen.getByRole("group", { name: "Context" });
    expect(within(context).getByText(line, { exact: true })).toBeInTheDocument();
  });

  it.each([
    ["the service sends neither field", {}],
    ["no earlier run is compared", { prior_history: [], overflow_count: 0 }],
  ])("draws no history line when %s", (_, fields) => {
    renderSheet({ answers, summary: { ...summary, prior: EARLIER, ...fields } });
    expect(screen.queryByText(/earlier runs?\b.*|Earlier runs compared/)).toBeNull();
  });
});

it("U20-04 opens the counted disclosure directly on the existing groups and Edit controls", () => {
  renderSheet();
  const trigger = screen.getByRole("button", {
    name: /^Everything Submit sends.*groups of inputs/u,
    expanded: false,
  });
  fireEvent.click(trigger);
  const panel = within(screen.getByRole("region", { name: "What will run" }));
  const issuer = panel.getByRole("group", { name: "Issuer and documents" });
  const purpose = panel.getByRole("group", { name: "Purpose and modules" });
  const context = panel.getByRole("group", { name: "Context" });
  expect(followsInDocument(issuer, purpose)).toBe(true);
  expect(followsInDocument(purpose, context)).toBe(true);
  expect(within(issuer).getByText(LONG_FILE, { exact: false })).toBeVisible();
  expect(within(issuer).getByRole("button", { name: "Edit issuer and documents" })).toBeEnabled();
  expect(within(purpose).getByRole("button", { name: "Edit purpose" })).toBeEnabled();
  expect(panel.getAllByRole("button", { name: /^Edit /u })).toHaveLength(6);
  expect(panel.queryByText("Every input Submit sends", { exact: true })).toBeNull();
  expect(panel.queryByRole("heading", { name: "What will run", exact: true })).toBeNull();
});
