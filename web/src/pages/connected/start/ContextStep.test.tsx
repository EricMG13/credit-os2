import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ConnectedApp } from "../ConnectedApp";
import { BICS_FIXTURE, setUpConnectedPage } from "./connectedTesting";
import { chooseControl } from "./testControls";

setUpConnectedPage();

const caps = {
  credit_snapshot: "30",
  lite_credit_assessment: "20",
  deep_credit_assessment: "50",
  earnings_update: "20",
  relative_value: "20",
  covenant_refinancing: "20",
  distressed_restructuring: "20",
  portfolio_decision: "20",
  credit_screening: "10",
  short_snapshot: "20",
};
const file = new File(["sample input"], "Credit & facts.html", { type: "text/html" });

function stubFetch() {
  const entries: Record<string, unknown> = {
    "/connected/context": {
      run: {
        as_of: "",
        pathway: "credit_snapshot",
        case_kind: "synthetic",
        reporting_currency: "USD",
      },
      identity: { issuer_name: "", issuer_id: "" },
      bics: BICS_FIXTURE,
      submission_caps_usd: caps,
    },
    "/api/submissions": { id: "sub-1" },
    "/api/submissions/sub-1/files?name=Credit%20%26%20facts.html": { name: file.name },
    "/api/submissions/sub-1/reading": {
      documents: [{ source: file.name, kind: "annual_report", period_end: "2026-06-30" }],
      ignored: [],
      error: "",
    },
  };
  vi.stubGlobal(
    "fetch",
    vi.fn((path: string) => {
      if (!Object.hasOwn(entries, path)) throw new Error(`Unexpected request ${path}`);
      return Promise.resolve(Response.json(entries[path]));
    }),
  );
}

async function toContext(pathway: string, level?: string) {
  stubFetch();
  render(<ConnectedApp path="/start" mode="synthetic" />);
  fireEvent.change(await screen.findByLabelText("Issuer name", {}, { timeout: 5000 }), {
    target: { value: "Synthetic Générale" },
  });
  fireEvent.change(screen.getByLabelText("As-of date"), { target: { value: "2026-10-31" } });
  fireEvent.change(screen.getByLabelText("Documents"), { target: { files: [file] } });
  fireEvent.change(screen.getByLabelText("Your name"), { target: { value: "Ana L" } });
  fireEvent.click(screen.getByRole("button", { name: "Continue to purpose" }));
  await screen.findByRole("heading", { name: "Purpose" });
  fireEvent.click(screen.getByRole("radio", { name: pathway }));
  if (level) chooseControl("Run form level", level);
  fireEvent.click(screen.getByRole("button", { name: "Continue to context" }));
  await screen.findByRole("heading", { name: "More context" });
}

function header(title: string) {
  return screen.getByRole("button", {
    name: (name) => name === title || name.startsWith(title + " "),
  });
}

function section(title: string) {
  const panel = document.getElementById(header(title).getAttribute("aria-controls") ?? "");
  if (!panel) throw new Error("Missing panel for " + title);
  return panel;
}

function open(title: string) {
  fireEvent.click(header(title));
}

const said = (title: string) => header(title).textContent.replace(title, "").trim();

const titlesInOrder = () =>
  within(screen.getByRole("region", { name: "More context step" }))
    .getAllByRole("heading", { level: 3 })
    .map((heading) => heading.textContent);
const openTitles = () =>
  titlesInOrder().filter((title) => header(title).getAttribute("aria-expanded") === "true");

const BASIC_TITLES = [
  "For the research",
  "Dates and periods",
  "Legal documents",
  "Files with a role",
  "Ratings, quotes and facilities",
  "Issuer details",
];

describe("the More context step sections", () => {
  it("draws the sections in order, each closed, its title an h3", async () => {
    await toContext("Deep credit assessment");
    expect(titlesInOrder()).toEqual(BASIC_TITLES);
    expect(openTitles()).toEqual([]);
    for (const title of BASIC_TITLES) expect(header(title).tagName).toBe("BUTTON");
    expect(screen.getByRole("heading", { level: 2, name: "More context" })).toBeInTheDocument();
    expect(document.querySelector("legend")).toBeNull();
  });

  it("puts each control in its section", async () => {
    await toContext("Deep credit assessment");
    open("For the research");
    const research = within(section("For the research"));
    expect(research.getByLabelText("Anything the analysis should know")).toHaveAttribute(
      "aria-describedby",
      "run-analyst-questions",
    );
    expect(research.getByRole("region", { name: "Research questions" })).toBeInTheDocument();
    const dates = within(section("Dates and periods"));
    for (const name of [
      "Date of your newest file",
      "Research cutoff",
      /^Current period/,
      /^Prior period/,
    ])
      expect(dates.getByLabelText(name)).toBeInTheDocument();
    expect(within(section("Legal documents")).getByLabelText("Legal documents")).toHaveAttribute(
      "data-field",
      "legal_documents",
    );
    open("Ratings, quotes and facilities");
    const deal = within(section("Ratings, quotes and facilities"));
    for (const name of ["Ratings", "Observed quotes", "Facilities and deal terms"])
      expect(deal.getByRole("region", { name })).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 4, name: "Ratings" })).toBeInTheDocument();
    open("Issuer details");
    const issuer = within(section("Issuer details"));
    for (const name of [
      "Borrower (legal entity)",
      "Sector level 1",
      "Sector level 2",
      "Sponsors",
      "Equity ticker",
      "Bloomberg ticker",
      "Guarantors",
    ])
      expect(issuer.getByLabelText(name)).toBeInTheDocument();
    expect(issuer.getByText("Issuer's loans in the RV Book")).toBeInTheDocument();
    expect(issuer.queryByLabelText("Sector")).toBeNull();
    expect(issuer.queryByRole("checkbox", { name: "Listed equity" })).toBeNull();
  });

  it("opens and closes each section from its button with one section open at a time", async () => {
    await toContext("Deep credit assessment");
    expect(titlesInOrder()).toHaveLength(BASIC_TITLES.length);
    expect(screen.getByLabelText("Anything the analysis should know")).not.toBeVisible();
    fireEvent.click(header("For the research"));
    expect(openTitles()).toEqual(["For the research"]);
    expect(screen.getByLabelText("Anything the analysis should know")).toBeVisible();
    open("Dates and periods");
    expect(openTitles()).toEqual(["Dates and periods"]);
    fireEvent.click(header("Dates and periods"));
    expect(openTitles()).toEqual([]);
  });

  it("says what each section holds, from the form alone", async () => {
    await toContext("Deep credit assessment");
    expect(said("For the research")).toBe("Not given");
    expect(said("Dates and periods")).toBe(
      "Cutoff 2026-10-31 · periods not given · newest file 2026-06-30",
    );
    expect(said("Legal documents")).toBe("No agreement");
    expect(said("Files with a role")).toBe("None chosen");
    expect(said("Ratings, quotes and facilities")).toBe("Not given");
    expect(said("Issuer details")).toBe("Not given");

    fireEvent.change(screen.getByLabelText("Anything the analysis should know"), {
      target: { value: "Check the 2028 maturities." },
    });
    open("For the research");
    const questions = within(screen.getByRole("region", { name: "Research questions" }));
    fireEvent.click(questions.getByRole("button", { name: "Add research question" }));
    expect(said("For the research")).toBe("Note given · 1 question row, not filled");
    fireEvent.change(questions.getByLabelText(/^Question/, { selector: "input, textarea" }), {
      target: { value: "How much of EBITDA is cost savings?" },
    });
    expect(said("For the research")).toBe("Note given · 1 question");

    fireEvent.change(screen.getByLabelText(/^Current period/), { target: { value: "q3-2026" } });
    expect(said("Dates and periods")).toBe(
      "Cutoff 2026-10-31 · current q3-2026, prior not given · newest file 2026-06-30",
    );

    fireEvent.change(screen.getByLabelText("Legal documents"), { target: { value: "executed" } });
    expect(said("Legal documents")).toBe("Executed agreement · agreement file not chosen");
    fireEvent.change(screen.getByLabelText("The agreement"), { target: { value: file.name } });
    expect(said("Legal documents")).toBe(`Executed agreement · ${file.name}`);

    fireEvent.change(screen.getByLabelText("Portfolio workbook"), { target: { value: file.name } });
    expect(said("Files with a role")).toBe(`Portfolio workbook: ${file.name}`);

    open("Ratings, quotes and facilities");
    const ratings = within(screen.getByRole("region", { name: "Ratings" }));
    fireEvent.click(ratings.getByRole("button", { name: "Add rating" }));
    fireEvent.change(ratings.getByLabelText(/^Agency/), { target: { value: "Moody's" } });
    expect(said("Ratings, quotes and facilities")).toBe("1 rating · no quotes · no facilities");

    fireEvent.change(screen.getByLabelText("Sector level 1"), { target: { value: "Industrials" } });
    fireEvent.change(screen.getByLabelText("Equity ticker"), { target: { value: "SYN" } });
    expect(said("Issuer details")).toBe("Sector and equity ticker given");
  });

  it("draws the agreement only when legal documents are named", async () => {
    await toContext("Deep credit assessment");
    const legal = within(section("Legal documents"));
    expect(legal.queryByLabelText("The agreement")).toBeNull();
    fireEvent.change(legal.getByLabelText("Legal documents"), {
      target: { value: "executed" },
    });
    expect(legal.getByLabelText("The agreement")).toHaveAttribute("data-field", "agreement");
  });

  it("opens the closed section of a field with a problem, so its message shows", async () => {
    await toContext("Deep credit assessment");
    fireEvent.change(screen.getByLabelText("Legal documents"), { target: { value: "executed" } });
    expect(openTitles()).toEqual([]);
    fireEvent.click(screen.getByRole("button", { name: "Review run" }));
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Choose the uploaded file that is the agreement.",
    );
    await waitFor(() => {
      expect(openTitles()).toEqual(["Legal documents"]);
    });
    const agreement = screen.getByLabelText("The agreement");
    expect(agreement).toBeVisible();
    expect(screen.getByRole("alert")).toBeVisible();
    await waitFor(() => {
      expect(agreement).toHaveFocus();
    });
  });

  it("draws the workbook for Deep and no bridge or prior record on a standard form", async () => {
    await toContext("Deep credit assessment");
    const files = within(section("Files with a role"));
    expect(files.getByLabelText("Portfolio workbook")).toBeInTheDocument();
    expect(files.queryByLabelText("Management EBITDA bridge")).toBeNull();
    expect(files.queryByLabelText("Prior decision record")).toBeNull();
    expect(screen.queryByText("Valuation and peers")).toBeNull();
    expect(screen.queryByText("Model and modules")).toBeNull();
    expect(screen.queryByLabelText("Turns per module")).toBeNull();
  });

  it("requires the periods, says so closed, and opens Dates and periods for an Earnings Update", async () => {
    await toContext("Earnings Update");
    expect(openTitles()).toEqual(["Dates and periods"]);
    const dates = within(section("Dates and periods"));
    expect(dates.getByLabelText(/^Current period/)).toHaveAttribute("aria-required", "true");
    expect(dates.getByLabelText(/^Current period/)).toBeVisible();
    expect(said("Dates and periods")).toBe(
      "Periods required, not given · cutoff 2026-10-31 · newest file 2026-06-30",
    );
    fireEvent.change(dates.getByLabelText(/^Prior period/), { target: { value: "q2-2026" } });
    expect(said("Dates and periods")).toBe(
      "Periods required: current not given, prior q2-2026 · cutoff 2026-10-31 · newest file 2026-06-30",
    );
    const files = within(section("Files with a role"));
    expect(files.getByLabelText("Management EBITDA bridge")).toBeInTheDocument();
    expect(files.queryByLabelText("Portfolio workbook")).toBeNull();
  });

  it("omits the files section when no file control applies", async () => {
    await toContext("Relative Value");
    expect(screen.queryByRole("heading", { level: 3, name: "Files with a role" })).toBeNull();
    expect(screen.queryByLabelText("Portfolio workbook")).toBeNull();
  });

  it("draws every file control and the Advanced sections on an Advanced form", async () => {
    await toContext("Deep credit assessment", "advanced");
    const files = within(section("Files with a role"));
    for (const name of ["Management EBITDA bridge", "Portfolio workbook", "Prior decision record"])
      expect(files.getByLabelText(name)).toBeInTheDocument();
    expect(titlesInOrder()).toEqual([
      ...BASIC_TITLES,
      "Valuation and peers",
      "Module options",
      "Scenario assumptions",
      "Model and modules",
    ]);
    expect(openTitles()).toEqual([]);
    expect(within(section("Valuation and peers")).getByLabelText(/^Peer source/)).toHaveAttribute(
      "data-field",
      "valuation",
    );
    expect(said("Valuation and peers")).toBe(
      "Peer source: Research finds public peers (default) · valuation basis: Automatic",
    );
    expect(said("Module options")).toBe(
      "Relative value mode: Let the module decide (default) · Deep Debate off",
    );
    expect(said("Scenario assumptions")).toBe("None pinned");
    open("Model and modules");
    const model = within(section("Model and modules"));
    for (const name of ["Model", "Reasoning effort", "Turns per module"])
      expect(model.getByLabelText(name)).toBeInTheDocument();
    expect(model.getByLabelText("Turns per module")).toHaveAttribute("data-field", "turns");
    const requested = model.getByRole("group", { name: "Requested modules" });
    const boxes = within(requested).getAllByRole("checkbox");
    expect(said("Model and modules")).toBe(
      `GPT Sol · Balanced · 32 turns per module · all ${String(boxes.length)} modules`,
    );
    fireEvent.click(within(requested).getByRole("checkbox", { name: "Peer benchmark" }));
    expect(said("Model and modules")).toBe(
      `GPT Sol · Balanced · 32 turns per module · ${String(boxes.length - 1)} of ${String(boxes.length)} modules`,
    );
  });
});
