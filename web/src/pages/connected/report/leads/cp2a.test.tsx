import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it } from "vitest";
import { entry, table } from "../overview/rows.fixture";
import { DownsideLead } from "./cp2a";
import { bottomLine, leadProps, tableSection } from "./lead.fixture";
import { fixtureEntry, retained } from "./markdown.fixture";

afterEach(cleanup);

// The synthetic proof handoff (proof/handoffs/CP-2A.md): written to the readers' exact shapes.
const proof = () => fixtureEntry("CP-2A", retained("..", "..", "proof", "handoffs", "CP-2A.md"));

it("draws the break-point ladder in authored order on the fall-in-EBITDA axis, with the basis choice", () => {
  render(<DownsideLead {...leadProps(proof())} />);
  const ladder = screen.getByRole("region", { name: "EBITDA break points" });
  expect(ladder.className).toMatch(/lg:col-span-12/);
  const figure = within(ladder).getByRole("img");
  expect(figure).toHaveAccessibleName(
    /FCF reaches zero 10%.*Cover reaches watch level 15%.*Net leverage watch level 32%/,
  );
  // Review 4, Q3(c): the axis runs to a nice maximum above the largest break (32% → 40%) and says so.
  expect(figure.querySelector('[data-decline="0.32"]')).toHaveStyle({ width: "80%" });
  expect(within(ladder).getByText("Fall in EBITDA")).toBeVisible();
  // Screen review F1/F2: the scenarios take their own row under the ladder. In a third of the row
  // their assumptions were set a letter a line at 1024 px and a hole opened under the ladder.
  expect(screen.getByRole("region", { name: "Downside scenarios" }).className).toMatch(
    /lg:col-span-12/,
  );
  expect(within(figure).getByText("Analyst watch level, not a covenant")).toBeInTheDocument();
  fireEvent.click(within(ladder).getByRole("button", { name: "Cash-interest increase 5%" }));
  const shocked = within(ladder).getByRole("img");
  expect(shocked.querySelectorAll("[data-decline]")).toHaveLength(2);
  expect(within(shocked).getByText("Not calculated: net debt is missing")).toBeInTheDocument();
  expect(within(shocked.querySelector("ul") as HTMLElement).queryByText("0%")).toBeNull();
  expect(within(ladder).getByRole("link", { name: /^Source for / })).toHaveAttribute(
    "href",
    expect.stringContaining("#evidence/"),
  );
});

it("keeps the fixed ratio rows and marks the unavailable case without dropping the other bars", () => {
  render(<DownsideLead {...leadProps(proof())} />);
  const tile = screen.getByRole("region", { name: "Downside scenarios" });
  const figure = within(tile).getByRole("img");
  expect(figure).toHaveAccessibleName(
    /All-in cover \(x\): Control \(Unstressed\) 3\.10x, Cost Shock 2\.00x, Cost and Rate Shock 1\.40x/,
  );
  expect(within(figure).getByText("–$5m")).toBeInTheDocument();
  expect(figure).toHaveAccessibleName(
    /Net leverage \(x\):.*1\.25x.*1\.30x.*Cost and Rate Shock missing/,
  );
  const table = within(tile).getByRole("table");
  expect(
    within(table)
      .getAllByRole("rowheader")
      .map((cell) => cell.textContent),
  ).toEqual([
    "Assumptions",
    "Basis · confidence",
    "Net leverage",
    "CoverAll-in cover",
    "FCF / debt",
  ]);
  const net = within(table).getByRole("row", { name: /Net leverage/ });
  expect(within(net).getByText("–")).toBeVisible();
  expect(within(net).getByRole("link", { name: "Source for Net leverage" })).toHaveAttribute(
    "href",
    expect.stringContaining("#evidence/"),
  );
  expect(tile).not.toHaveTextContent(/Filing p\.1|net debt is missing/);
});

it("draws the gaps truthfully on the retained real T2DS.1 tables, where the readers bind nothing", () => {
  // Outdated evidence: TransDigm as of 2024-09-30, runs sol-high-001-resume and sol-001-resume.
  for (const file of ["CP-2A-T2DS.1.md", "CP-2A-T2DS.1-sol-001.md"]) {
    const real = fixtureEntry("CP-2A", retained("tdg_sol_high_2026_11_13", file));
    render(<DownsideLead {...leadProps(real)} />);
    const ladder = screen.getByRole("region", { name: "EBITDA break points" });
    expect(within(ladder).getByText("This page could not read the break points.")).toBeVisible();
    expect(ladder.textContent).not.toMatch(/methodology|Needs/);
    const scenarios = screen.getByRole("region", { name: "Downside scenarios" });
    expect(
      within(scenarios).getByText("This page could not read the stressed metrics by scenario."),
    ).toBeVisible();
    expect(screen.queryByRole("img")).toBeNull();
    expect(screen.queryByText("0")).toBeNull();
    expect(screen.queryByText("0%")).toBeNull();
    // Review 4, Q5: a first tile that is only a gap spans the row; the scenarios take the next.
    expect(ladder.className).toMatch(/lg:col-span-12/);
    expect(scenarios.className).toMatch(/lg:col-span-12/);
    cleanup();
  }
});

it("draws nothing for a blocked module", () => {
  const stopped = entry(
    "CP-2A",
    [],
    bottomLine("Not assessable: no financial base was supplied. Rest of the line."),
  );
  const { container } = render(<DownsideLead {...leadProps(stopped)} />);
  expect(container).toBeEmptyDOMElement();
});

it("says it could not read the tables the real headings carry, and traces each one", () => {
  // The real titles (sol medium run, outdated) with a header these readers do not bind.
  const made = entry(
    "CP-2A",
    [],
    [
      tableSection(
        "T2DS.6 — Breakpoints with unchanged cash interest",
        table(30, ["Break", "EBITDA decline at break", "Source"], [["FCF zero", "45.05%", "C1"]]),
      ),
      tableSection(
        "T2DS.4 — Stressed metrics",
        table(40, ["Scenario", "Net leverage", "Source"], [["s01", "7.07x", "C2"]]),
      ),
    ],
  );
  render(<DownsideLead {...leadProps(made)} />);
  const ladder = screen.getByRole("region", { name: "EBITDA break points" });
  // Review 4, Q8: the reader's words, never "table".
  expect(within(ladder).getByText("This page could not read the break points.")).toBeVisible();
  expect(
    within(ladder).getByRole("link", { name: "Source for EBITDA break points" }),
  ).toHaveAttribute("href", expect.stringMatching(/#evidence\/.*30/));
  const scenarios = screen.getByRole("region", { name: "Downside scenarios" });
  expect(
    within(scenarios).getByText("This page could not read the stressed metrics by scenario."),
  ).toBeVisible();
  expect(document.body.textContent).not.toMatch(/prose|one column per scenario|table\./);
});

it("draws the ladder from the real T2DS.6 heading when its header is the reader's", () => {
  const made = proof();
  const section = made.sections.find((item) => item.heading === "T2DS.6 Break points");
  if (!section) throw new Error("proof break points missing");
  section.heading = "T2DS.6 — Breakpoints with unchanged cash interest";
  render(<DownsideLead {...leadProps(made)} />);
  const ladder = screen.getByRole("region", { name: "EBITDA break points" });
  expect(within(ladder).getByRole("img")).toHaveAccessibleName(/FCF reaches zero 10%/);
});

// Review 3, P3: the frame states an unreadable handoff once; the lead draws nothing.
it("draws nothing for a handoff the store could not read, and words a wrong module's handoff", () => {
  const broken = proof();
  broken.output.parseError = "the handoff ended inside a table";
  const { container } = render(<DownsideLead {...leadProps(broken)} />);
  expect(container).toBeEmptyDOMElement();
  cleanup();
  const other = entry("CP-2D", [], []);
  render(<DownsideLead {...leadProps(other)} />);
  expect(screen.getByText("This page could not read the break points.")).toBeVisible();
});

it("keeps the break-point basis and view switch together and shows the scenario table by default", () => {
  render(<DownsideLead {...leadProps(proof())} />);
  const scenarios = screen.getByRole("region", { name: "Downside scenarios" });
  expect(within(scenarios).getByRole("table")).toBeVisible();
  expect(within(scenarios).getByRole("img")).toBeVisible();
  expect(within(scenarios).queryByRole("button", { name: "Table" })).toBeNull();
  const ladder = screen.getByRole("region", { name: "EBITDA break points" });
  const basis = within(ladder).getByRole("group", { name: "Cash-interest basis" });
  const switch_ = within(ladder).getByRole("group", {
    name: "EBITDA break points: figure or table",
  });
  expect(basis.parentElement).toBe(switch_.parentElement);
  expect(within(ladder).getAllByRole("group")).toHaveLength(2);
});
