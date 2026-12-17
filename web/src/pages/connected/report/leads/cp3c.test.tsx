import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { OutputEntry } from "../../publishedReport";
import { markdownHandoff, tableLineOf } from "./lead.fixture";
import { refinancingPage } from "./refinancing.fixture";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const handoff = (markdown: string, output: Partial<OutputEntry["output"]> = {}) =>
  markdownHandoff("CP-3C", markdown, output);
const lineOf = tableLineOf;

// The synthetic proof handoff (proof/handoffs/CP-3C.md), rows copied; no real CP-3C has run.
const NEED = `### Chart data: refinancing need

| Period | Debt maturing | Committed resources | Reporting unit | Basis and limitation |
| --- | --- | --- | --- | --- |
| FY2026 | 500 | 300 | US$m | Synthetic. |
| FY2027 | 1,250 | Not supplied: no commitment is stated | US$m | Synthetic. |
`;

const EVENTS = `### Events: Refinancing

| Event date | Date precision | Published | Event | Status | Source | Credit relevance |
| --- | --- | --- | --- | --- | --- | --- |
| 2025-03-31 | day | 2024-11-07 | Synthetic note | Scheduled — matures | Filing p.1 | Wall |
| 2026 | year | 2024-11-07 | Synthetic maturity | Scheduled — maturity | Filing p.2 | Wall |
`;

// Built from the CP-3C method's T3D.6 header (docs/reuse/selected-methods/skills/CP-3C).
const PATHS = `### T3D.6 — Liability-management paths

| Path Type | Feasibility | Likelihood Direction | Evidence Supporting | Evidence Against | Legal Capacity Required | Creditor Impact | Source Trace |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Amend and extend | Feasible with consent | Rising | Lenders engaged | None | Majority lenders | Neutral | Filing p.4 |
| Drop-down financing | Insufficient Information | Unclear | None | Documents absent | Unrestricted subsidiary capacity | Priming risk | Filing p.5 |
`;

const MARKDOWN = `## Findings\n\n### Bottom line\n\nThe synthetic issuer shows one observed item.\n\n${NEED}\n${EVENTS}\n${PATHS}`;

function made(markdown = MARKDOWN) {
  return handoff(markdown, {
    charts: [
      {
        title: "Refinancing need",
        table: lineOf(markdown, "Chart data: refinancing need"),
        unit: "US$m",
        columns: [1, 2],
      },
    ],
    events: [{ lane: "Refinancing", table: lineOf(markdown, "Events: Refinancing"), gap: null }],
  });
}

/** The year slots of the need figure, each with its label and its bars' heights. */
function slots(figure: HTMLElement) {
  return [...figure.querySelectorAll<HTMLElement>("[data-slot]")].map((slot) => [
    slot.dataset.slot,
    [...slot.querySelectorAll<HTMLElement>("[data-bar]")].map((bar) => [
      bar.dataset.bar,
      bar.style.height,
    ]),
  ]);
}

it("draws debt maturing and committed resources as two marks per year, as written, on one scale", () => {
  render(refinancingPage(made()));
  expect(document.getElementById("module-slot-need")?.parentElement).toHaveClass("col-span-12");
  const tile = screen.getByRole("region", { name: "Refinancing need" }); // G-6
  expect(within(tile).getByRole("heading", { level: 3 })).toHaveTextContent(/^Refinancing need$/);
  const figure = within(tile).getByRole("img");
  expect(figure).toHaveAccessibleName(
    "Debt maturing against committed resources in $m. FY2026: debt maturing 500, committed resources 300. FY2027: debt maturing 1,250, committed resources not supplied (no commitment is stated).",
  );
  // Each amount labelled as written under its year.
  expect([...figure.querySelectorAll("[data-figure]")].map((label) => label.textContent)).toEqual([
    "$500m",
    "$300m",
    "$1,250m",
  ]);
  // One scale from zero for both series, its top 1,250: 500 is 40%, 300 is 24%.
  expect(slots(figure)).toEqual([
    [
      "FY2026",
      [
        ["500", "40%"],
        ["300", "24%"],
      ],
    ],
    ["FY2027", [["1,250", "100%"]]],
  ]);
  expect(within(tile).getByText("$m")).toBeVisible();
  expect(within(tile).queryByText("Synthetic.")).toBeNull();
});

it("keeps a slot for a year with no row and lists a row not labelled by a year as written", () => {
  const spaced = MARKDOWN.replace("| FY2027 | 1,250 |", "| FY2029 | 1,250 |").replace(
    "| Synthetic. |\n\n### Events",
    "| Synthetic. |\n| Thereafter | 900 | Not supplied: no facility beyond 2029 | US$m | Synthetic. |\n\n### Events",
  );
  render(refinancingPage(made(spaced)));
  const figure = within(screen.getByRole("region", { name: "Refinancing need" })).getByRole("img"); // G-6
  expect(slots(figure).map(([year]) => year)).toEqual(["FY2026", "FY2027", "FY2028", "FY2029"]);
  expect(slots(figure)[1]).toEqual(["FY2027", []]);
  const unplaced = screen.getByRole("list", { name: "Rows not placed by year" });
  expect(within(unplaced).getByText("Thereafter")).toBeInTheDocument();
  expect(within(unplaced).getByText("$900m")).toBeInTheDocument();
  expect(within(unplaced).getByRole("link", { name: "Source for Thereafter" })).toHaveAttribute(
    "href",
    expect.stringContaining("#evidence/"),
  );
  expect(figure.querySelector('[data-slot="Thereafter"]')).toBeNull();
});

// Review of 2026-11-25: a row's year is the whole year the one period rule reads.
it("places a row by the year the period rule reads, and lists a period that is not one year", () => {
  const written = MARKDOWN.replace("| FY2026 | 500 |", "| FY26 | 500 |")
    .replace("| FY2027 | 1,250 |", "| FY2028E | 1,250 |")
    .replace(
      "| Synthetic. |\n\n### Events",
      "| Synthetic. |\n| LTM 2027 | 900 | 100 | US$m | Synthetic. |\n\n### Events",
    );
  render(refinancingPage(made(written)));
  const figure = within(screen.getByRole("region", { name: "Refinancing need" })).getByRole("img"); // G-6
  expect(slots(figure).map(([year]) => year)).toEqual(["FY26", "2027", "FY2028E"]);
  expect(slots(figure)[1]).toEqual(["2027", []]);
  const unplaced = screen.getByRole("list", { name: "Rows not placed by year" });
  expect(within(unplaced).getByText("LTM 2027")).toBeInTheDocument();
  expect(within(unplaced).getByText("$900m")).toBeInTheDocument();
});

it("draws a stated gap in the figure's place with its reason, never zero, and no shortfall", () => {
  render(refinancingPage(made()));
  const figure = within(screen.getByRole("region", { name: "Refinancing need" })).getByRole("img"); // G-6
  expect(figure.querySelectorAll("[data-gap]")).toHaveLength(1);
  const gaps = within(screen.getByRole("list", { name: "Amounts without bars" }));
  expect(gaps.getByText("FY27")).toBeInTheDocument();
  expect(gaps.getByText("–")).toBeInTheDocument();
  expect(gaps.getByRole("link", { name: "Source for FY2027" })).toHaveAttribute(
    "href",
    expect.stringContaining("#evidence/"),
  );
  expect(gaps.queryByText(/no commitment is stated/i)).toBeNull();
  expect(figure.querySelector(".gap-hatch")).toBeNull();
  expect(
    [...figure.querySelectorAll("[data-figure]")].map((label) => label.textContent),
  ).not.toContain("0");
  expect(within(figure).queryByText(/950|200|shortfall/i)).toBeNull();
});

it("has a table view with each cell as written, its unit and basis per row, one trace per row", () => {
  render(refinancingPage(made()));
  const tile = screen.getByRole("region", { name: "Refinancing need" }); // G-6
  fireEvent.click(within(tile).getByRole("button", { name: "Table" }));
  expect(within(tile).getByRole("cell", { name: "1,250" })).toBeVisible();
  expect(
    within(tile).getByRole("cell", { name: "Not supplied: no commitment is stated" }),
  ).toBeVisible();
  // F15: the per-row unit and basis stay with their rows.
  expect(within(tile).getByRole("columnheader", { name: "Reporting unit" })).toBeVisible();
  expect(within(tile).getByRole("columnheader", { name: "Basis and limitation" })).toBeVisible();
  expect(within(tile).getAllByRole("cell", { name: "$m" })).toHaveLength(2);
  const links = within(tile).getAllByRole("link", { name: /Source for/ });
  expect(links.at(-1)).toHaveAttribute("href", expect.stringContaining("#evidence/"));
});

it("lists the liability-management paths as written and the refinancing dates", () => {
  render(refinancingPage(made()));
  const paths = screen.getByRole("list", { name: "Paths without both assessed levels" });
  const [extend, drop] = within(paths).getAllByRole("listitem");
  if (!extend || !drop) throw new Error("two paths");
  expect(within(extend).getByText("Amend and extend")).toBeVisible();
  expect(within(extend).getByText(/Feasible with consent/)).toBeVisible();
  expect(within(extend).getByText(/Rising/)).toBeVisible();
  expect(within(drop).getByText(/Insufficient Information/)).toBeVisible();
  expect(within(paths).queryByText("Filing p.4")).toBeNull();
  const dates = screen.getByRole("list", { name: "Refinancing dates" });
  expect(
    within(dates)
      .getAllByRole("listitem")
      .map((item) => item.textContent),
  ).toEqual([expect.stringContaining("2025-03-31"), expect.stringContaining("2026")]);
});

it("draws no slot card on empty and blocked reports", () => {
  for (const bottom of ["Thin.", "Not assessable: no debt schedule was supplied."]) {
    render(refinancingPage(handoff(`## Findings\n\n### Bottom line\n\n${bottom}\n`)));
    // G-6: slots that read nothing draw no card.
    for (const name of ["Refinancing need", "Liability-management paths", "Refinancing dates"])
      expect(screen.queryByRole("region", { name })).toBeNull(); // G-6
    expect(screen.queryByRole("list", { name: "Refinancing dates" })).toBeNull();
    cleanup();
  }
});

it("draws the module's stated reason when the whole table is a gap", () => {
  const gap = handoff("## Findings\n\n### Bottom line\n\nThin.\n", {
    chartGaps: [{ title: "Refinancing need", table: 9, gap: "no maturity schedule in the files" }],
  });
  render(refinancingPage(gap));
  expect(
    within(screen.getByRole("region", { name: "Refinancing need" })).getByText(
      // G-6
      "No maturity schedule in the files",
    ),
  ).toBeVisible();
});

it("says the store withheld the need table, traces it and opens the table as written", () => {
  const withheld = handoff(MARKDOWN, {
    events: [{ lane: "Refinancing", table: lineOf(MARKDOWN, "Events: Refinancing"), gap: null }],
  });
  render(refinancingPage(withheld));
  const tile = screen.getByRole("region", { name: "Refinancing need" }); // G-6
  expect(within(tile).getByText("This page could not draw this table.")).toBeVisible();
  expect(within(tile).getByRole("link", { name: "Source for Refinancing need" })).toHaveAttribute(
    "href",
    expect.stringContaining("#evidence/"),
  );
  const toggle = within(tile).getByRole("button", { name: "The table as written" });
  expect(toggle).toHaveAttribute("aria-expanded", "false");
  expect(within(tile).queryByRole("region", { name: "Refinancing need table" })).toBeNull();
  fireEvent.click(toggle);
  expect(toggle).toHaveAttribute("aria-expanded", "true");
  const table = within(tile).getByRole("region", { name: "Refinancing need table" });
  expect(within(table).getByRole("cell", { name: "1,250" })).toBeInTheDocument();
});

it("puts amounts in more than one unit in the table view with the reason, not on one scale", () => {
  render(
    refinancingPage(
      made(MARKDOWN.replace("| FY2026 | 500 | 300 | US$m |", "| FY2026 | 500 | 300 | EUR m |")),
    ),
  );
  const tile = screen.getByRole("region", { name: "Refinancing need" }); // G-6
  expect(tile.querySelectorAll("[data-bar]")).toHaveLength(0);
  expect(within(tile).getByText("The amounts are stated in more than one unit.")).toBeVisible();
  fireEvent.click(within(tile).getByRole("button", { name: "Table" }));
  expect(within(tile).getByRole("cell", { name: "500" })).toBeVisible();
});

it("draws no source reference in a period or a cell of the need table", () => {
  render(
    refinancingPage(
      made(
        MARKDOWN.replace("| FY2026 | 500 |", "| FY2026 (CP-3C) | 500 |").replace(
          "Not supplied: no commitment is stated",
          "Not supplied: see facility_agreement.pdf p. 9",
        ),
      ),
    ),
  );
  const tile = screen.getByRole("region", { name: "Refinancing need" }); // G-6
  expect(tile.textContent).not.toMatch(/facility_agreement|CP-3C/);
  fireEvent.click(within(tile).getByRole("button", { name: "Table" }));
  expect(tile.textContent).not.toMatch(/facility_agreement|CP-3C/);
});

// Review 4, Q6, superseded by U16-02 (coordinator ruling U-34): years with no row share one
// visible explanation; the per-year meaning is in the figure's reading.
it("says No row stated once for the years that have no row", () => {
  const spaced = MARKDOWN.replace("| FY2027 | 1,250 |", "| FY2029 | 1,250 |");
  render(refinancingPage(made(spaced)));
  const tile = screen.getByRole("region", { name: "Refinancing need" }); // G-6
  const empty = within(tile).getAllByText(/No row stated/);
  expect(empty).toHaveLength(1);
  expect(empty[0]).toHaveTextContent("No row stated for FY27, FY28");
  expect(within(tile).getByRole("img")).toHaveAccessibleName(/FY2027: no row stated/i);
});

const lanes = (count: number) => {
  const rows = ["2025-03-31", "2025-09-30", "2026-03-31"]
    .slice(0, count)
    .map(
      (date, at) =>
        `| ${date} | day | 2024-11-07 | Event ${String(at + 1)} | Scheduled — matures | Filing p.1 | Wall |`,
    )
    .join("\n");
  return MARKDOWN.replace(
    /### Events: Refinancing[\s\S]*?\n\n/,
    `### Events: Refinancing\n\n| Event date | Date precision | Published | Event | Status | Source | Credit relevance |\n| --- | --- | --- | --- | --- | --- | --- |\n${rows}\n\n`,
  );
};

it("keeps the cards in the same order with and without typed data", () => {
  for (const entry of [made(), handoff("## Findings\n\n### Bottom line\n\nThin.\n")]) {
    render(refinancingPage(entry));
    const names = [
      "Refinancing need",
      "Liability-management paths",
      "Refinancing dates",
      "Statements and records",
    ].filter((name) => screen.queryAllByRole("region", { name }).length > 0); // G-6
    const slots = names.map((name) => screen.getByRole("region", { name: name })); // G-6
    for (const [at, section] of slots.entries()) {
      const next = slots[at + 1];
      if (next)
        expect(
          section.compareDocumentPosition(next) & Node.DOCUMENT_POSITION_FOLLOWING,
        ).toBeTruthy();
    }
    // G-6: a slot's width is its card's size now (Modules.bento.test.tsx), not its tile's span.
    cleanup();
  }
});

it("gives a lane of three dated rows the full row, its axis drawn with the run's as-of date", () => {
  vi.stubGlobal(
    "ResizeObserver",
    class {
      constructor(private readonly callback: ResizeObserverCallback) {}
      observe(target: Element) {
        this.callback(
          [{ target, contentRect: { width: 1100 } } as unknown as ResizeObserverEntry],
          this,
        );
      }
      unobserve() {}
      disconnect() {}
    },
  );
  const three = lanes(3);
  const { container } = render(refinancingPage(made(three), "2025-06-30"));
  const dates = screen.getByRole("region", { name: "Refinancing dates" }); // G-6
  expect(dates).toHaveClass("lg:col-span-12");
  expect(dates.parentElement).not.toBe(
    screen.getByRole("region", { name: "Liability-management paths" }).parentElement, // G-6
  );
  expect(within(dates).getByTestId("event-axis")).toBeInTheDocument();
  expect(container.querySelector("[data-as-of-rule='2025-06-30']")).not.toBeNull();
});

it("places the typed axes independently and keeps unrated and partial paths below", () => {
  const typed = `### Refinancing paths

| Path | Feasibility | Likelihood |
| --- | --- | --- |
| Consensual refinancing | High | Medium |
| Amend and extend | High | Medium |
| Uptier | Low | High |
| Exchange offer | High | Stable |
| No path assessed | Not assessed | Not assessed |
`;
  render(refinancingPage(made(MARKDOWN.replace(PATHS, typed))));
  const region = within(screen.getByRole("region", { name: "Liability-management paths" })); // G-6
  const grid = region.getByRole("table");
  const same = grid.querySelector('[data-feasibility="High"][data-likelihood="Medium"]');
  expect(same).toHaveTextContent("Consensual refinancing");
  expect(same).toHaveTextContent("Amend and extend");
  expect(same?.querySelectorAll("a")).toHaveLength(2);
  const uptake = grid.querySelector('[data-feasibility="Low"][data-likelihood="High"]');
  expect(uptake).toHaveTextContent("Uptier");
  expect(uptake?.querySelector('[class*="bg-error-mark"]')).not.toBeNull();
  expect(
    region.getByRole("list", { name: "Paths without both assessed levels" }),
  ).toHaveTextContent("Exchange offer");
  expect(grid).not.toHaveTextContent("Stable");
  expect(grid).not.toHaveTextContent("No path assessed");
});

it("keeps an explicitly stated zero distinct from a missing commitment", () => {
  render(refinancingPage(made(MARKDOWN.replace("500 | 300", "500 | 0"))));
  const tile = screen.getByRole("region", { name: "Refinancing need" }); // G-6
  expect(tile.querySelector('[data-bar="0"]')).not.toBeNull();
  expect(within(tile).getByText("$0m")).toBeInTheDocument();
  expect(tile.querySelectorAll("[data-gap]")).toHaveLength(1);
});

// The stated gap tile traces to the gap's table line when it names one, and has no trace without.
it.each([
  ["with a gap table line", 9, true],
  ["without a gap table line", undefined, false],
])("draws the refinancing need as a stated gap %s", (_name, line, traced) => {
  const gap = handoff("## Findings\n\n### Bottom line\n\nThin.\n", {
    chartGaps: [
      {
        title: "Refinancing need",
        table: line as number,
        gap: "no maturity schedule in the files",
      },
    ],
  });
  render(refinancingPage(gap));
  const tile = screen.getByRole("region", { name: "Refinancing need" });
  expect(within(tile).getByText("No maturity schedule in the files")).toBeVisible();
  const trace = within(tile).queryByRole("link", { name: "Source for Refinancing need" });
  if (traced) expect(trace).toHaveAttribute("href", expect.stringContaining("#evidence/"));
  else expect(trace).toBeNull();
});

it("gives a 5-year 2029-2033 refinancing span a readable minWidth inside its scroll region and keeps amounts nowrap", () => {
  const alsnNeed = `### Chart data: refinancing need

| Period | Debt maturing | Committed resources | Reporting unit | Basis and limitation |
| --- | --- | --- | --- | --- |
| 2026-10 to 2027-09 | 20 | 1493 | US$m | Current maturities. |
| 2029 | 500 | Not supplied: counted once | US$m | 2029 notes. |
| 2031 | 1505 | Not supplied: counted once | US$m | 2031 cluster. |
| 2033 | 1694 | Not supplied: no resource extends to 2033 | US$m | 2033 cluster. |
`;
  const markdown = MARKDOWN.replace(NEED, alsnNeed);
  render(refinancingPage(made(markdown)));
  const tile = screen.getByRole("region", { name: "Refinancing need" });
  const figure = within(tile).getByRole("img");
  expect(slots(figure).map(([year]) => year)).toEqual(["2029", "2030", "2031", "2032", "2033"]);
  const axis = figure.firstElementChild as HTMLElement;
  expect(Number.parseInt(axis.style.minWidth, 10)).toBeGreaterThanOrEqual(320);
  expect(axis.style.minWidth).toBe("364px");
  for (const fig of figure.querySelectorAll("[data-figure]")) {
    expect(fig.className).toContain("whitespace-nowrap");
  }
  const otherAmount = within(tile).getByText("$1,493m");
  expect(otherAmount.className).toContain("whitespace-nowrap");
});

// U16-02: years the module states no row for share one compact explanation on screen; each year
// still holds its place on the axis and keeps its "No row stated" meaning in the figure's reading.
it("U16-02 gives missing years one shared No row stated explanation and keeps each year's meaning in the reading", () => {
  const spaced = MARKDOWN.replace("| FY2027 | 1,250 |", "| FY2029 | 1,250 |");
  render(refinancingPage(made(spaced)));
  const tile = screen.getByRole("region", { name: "Refinancing need" });
  const figure = within(tile).getByRole("img");
  // The empty years keep their places on the real time axis, with no bars and no gap marks.
  expect(slots(figure).map(([year]) => year)).toEqual(["FY2026", "FY2027", "FY2028", "FY2029"]);
  expect(slots(figure)[1]).toEqual(["FY2027", []]);
  expect(slots(figure)[2]).toEqual(["FY2028", []]);
  // On screen the explanation is stated once, not once per missing year.
  expect(tile.textContent?.match(/No row stated/gi) ?? []).toHaveLength(1);
  // Each missing year's meaning stays available to assistive technology and trace.
  expect(figure).toHaveAccessibleName(/FY2027: no row stated/i);
  expect(figure).toHaveAccessibleName(/FY2028: no row stated/i);
  // The stated rows and their amounts are unchanged.
  expect(figure).toHaveAccessibleName(/FY2026: debt maturing 500, committed resources 300/);
  expect(figure).toHaveAccessibleName(/FY2029: debt maturing 1,250/);
});

// Review probe for U16-02: a repeated interior year is read from its rows, not as unstated.
it("U16-02 does not read a repeated year as no row stated", () => {
  const md = MARKDOWN.replace(
    "| FY2027 | 1,250 |",
    "| FY2027 | 100 | 50 | US$m | Synthetic. |\n| FY2027 | 200 | 60 | US$m | Synthetic. |\n| FY2028 | 1,250 |",
  );
  render(refinancingPage(made(md)));
  const tile = screen.getByRole("region", { name: "Refinancing need" });
  const name = within(tile).getByRole("img").getAttribute("aria-label") ?? "";
  expect(name.match(/FY2027: debt maturing/g) ?? []).toHaveLength(2);
  expect(name).not.toMatch(/FY2027: no row stated/i);
});
