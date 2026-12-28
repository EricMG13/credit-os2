// The credit screening lead (ruling C7): CP-L10 in a `credit_screening` run draws the five reader
// tables of the synthetic handoff tests/fixtures/credit-screening/CP-L10.md, read from its published
// form (fixtures/credit_screening_cpl10.json, built by fixtures/build_fixtures.py), cells verbatim.
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { OutputEntry, PublishedRun } from "../../publishedReport";
import { traceDetails } from "../../ReportContent";
import { creditScreeningEntry, leadProps } from "./fixtures/load";
import { readScreens, SCREEN_HEADERS, SCREEN_TITLES } from "./shortSnapshotData";
import { CreditScreeningLead } from "./shortSnapshot";
import { renderSnapshotPage } from "./shortSnapshot.fixture";

afterEach(cleanup);

const props = (entry: OutputEntry, pathway: string | null = "credit_screening") => ({
  ...leadProps(entry),
  run: { folder: "run", pathway } as PublishedRun,
});

function without(heading: string): OutputEntry {
  const entry = creditScreeningEntry();
  return { ...entry, sections: entry.sections.filter((item) => item.heading !== heading) };
}

function withHeaders(heading: string, headers: string[]): OutputEntry {
  const entry = creditScreeningEntry();
  return {
    ...entry,
    sections: entry.sections.map((item) =>
      item.heading === heading
        ? {
            ...item,
            blocks: item.blocks.map((block) =>
              block.type === "table" ? { ...block, headers } : block,
            ),
          }
        : item,
    ),
  };
}

/** The fixture's own table under a heading, as the library published it. */
function fixtureRows(heading: string) {
  const section = creditScreeningEntry().sections.find((item) => item.heading === heading);
  const block = section?.blocks.find((item) => item.type === "table");
  if (block?.type !== "table") throw new Error(`no table under ${heading}`);
  return block.rows.map((row) => row.cells);
}

describe("readScreens", () => {
  it("reads the five screens under their titles, each with the exact header", () => {
    const read = readScreens(creditScreeningEntry());
    expect(read.map((item) => item.title)).toEqual([...SCREEN_TITLES]);
    for (const item of read) {
      expect(item.state).toBe("ready");
      if (item.state === "ready") {
        expect(item.headers).toEqual([...SCREEN_HEADERS]);
        expect(item.rows).toEqual(fixtureRows(item.title));
        expect(item.rows).toHaveLength(6);
      }
    }
  });

  it("is a gap for a screen that is missing, or whose header is not the permitted one", () => {
    expect(readScreens(without("Credit screen"))[1]).toMatchObject({ state: "gap" });
    const wrong = readScreens(
      withHeaders("Credit screen", ["Topic", "Finding", "Materiality", "Evidence", "Action"]),
    );
    expect(wrong[1]).toMatchObject({ state: "gap" });
    expect(wrong[0]).toMatchObject({ state: "ready" });
  });
});

describe("readScreens reader text", () => {
  function withCell(heading: string, row: number, column: number, value: string): OutputEntry {
    const entry = creditScreeningEntry();
    return {
      ...entry,
      sections: entry.sections.map((item) =>
        item.heading === heading
          ? {
              ...item,
              blocks: item.blocks.map((block) =>
                block.type === "table"
                  ? {
                      ...block,
                      rows: block.rows.map((r, at) =>
                        at === row
                          ? { ...r, cells: r.cells.map((c, k) => (k === column ? value : c)) }
                          : r,
                      ),
                    }
                  : block,
              ),
            }
          : item,
      ),
    };
  }
  const cell = (entry: OutputEntry, pathway?: string) => {
    const read = readScreens(entry, pathway)[1];
    if (read?.state !== "ready") throw new Error("not ready");
    return read.rows[0] ?? [];
  };

  it("names a module code in a Next step cell by the run's pathway", () => {
    const row = cell(withCell("Credit screen", 0, 4, "Upgrade to CP-L10"), "credit_screening");
    expect(row[4]).toBe("Upgrade to Credit screening");
  });

  it("answers a cell that names a source with the Evidence line, and drops a register id", () => {
    const row = cell(
      withCell("Credit screen", 0, 3, "harbourline_annual_report.txt, page 12"),
      "credit_screening",
    );
    expect(row[3]).toBe("Detail is in Evidence.");
    expect(
      cell(withCell("Credit screen", 0, 1, "Leverage rose (TL10.2)."), "credit_screening")[1],
    ).not.toMatch(/TL\d/);
  });

  it("draws the credit-screen finding and sends the filing locator to Evidence", () => {
    const entry = withCell("Credit screen", 0, 3, "Annual Form 10-K subsequent-events note");
    render(<CreditScreeningLead {...props(entry)} />);

    const tile = screen.getByRole("region", { name: "Credit screen" }); // G-6
    const [row] = within(tile).getAllByRole("listitem");
    expect(row?.textContent).toContain("Medium · Detail is in Evidence.");
    expect(row?.textContent).toContain("Demand is stable and the customer base is broad.");
    expect(row?.textContent).toContain("No further work now");
    expect(tile.textContent).not.toContain("Annual Form 10-K subsequent-events note");

    const section = entry.sections.find((item) => item.heading === "Credit screen");
    const table = section?.blocks.find((item) => item.type === "table");
    if (!section || table?.type !== "table") throw new Error("Credit screen table missing");
    const { basis } = traceDetails(
      { ...props(entry).snapshot, chips: {} },
      entry,
      section,
      table,
      table.line,
    );
    expect(basis?.split("\n")).toContain("Annual Form 10-K subsequent-events note");
  });

  it("draws bracketed periods, metrics and units in the finding after removing its marker", () => {
    const entry = withCell(
      "Credit screen",
      0,
      1,
      "Ratio [CET1] is 12.4% [H1, E3]; cash [USDm] is 0 [FY26E] [E3–E5/T4.4].",
    );
    render(<CreditScreeningLead {...props(entry)} />);

    const tile = screen.getByRole("region", { name: "Credit screen" }); // G-6
    const [row] = within(tile).getAllByRole("listitem");
    expect(row?.textContent).toContain("Ratio [CET1] is 12.4% [H1]; cash [USDm] is 0 [FY26E].");
    expect(tile.textContent).not.toContain("E3–E5/T4.4");
  });

  it("leaves all 150 fixture cells unchanged", () => {
    for (const item of readScreens(creditScreeningEntry(), "credit_screening")) {
      if (item.state !== "ready") throw new Error("not ready");
      expect(item.rows).toEqual(fixtureRows(item.title));
    }
  });

  it("gives a materiality such as constructor no class", () => {
    const entry = withCell("Credit screen", 0, 2, "constructor");
    render(<CreditScreeningLead {...props(entry)} />);
    const tile = screen.getByRole("region", { name: "Credit screen" }); // G-6
    const marks = within(tile)
      .getAllByText("constructor")
      .filter((node) => node.tagName === "SPAN");
    expect(marks).toHaveLength(1);
    expect(marks[0]).not.toHaveClass("text-warning-text");
    expect(marks[0]?.className).not.toMatch(/function|native code/);
  });

  it.each([
    { column: 3, omitted: "Evidence", present: "High", retained: "Materiality — High" },
    { column: 2, omitted: "Materiality", present: "Partial", retained: "Evidence — Partial" },
  ])(
    "U16-14 omits the dot when $omitted is absent and preserves written facts",
    ({ column, omitted, present, retained }) => {
      const title = "Creditor-document screen";
      const entry = withCell(title, 0, column, "");
      renderSnapshotPage(entry, "credit_screening");
      const tile = within(screen.getByRole("region", { name: title }));
      const [first, second] = tile.getAllByRole("listitem");
      if (!first || !second) throw new Error("Missing published creditor-document rows");
      const finding = "The bond terms are available but the credit agreement is not.";
      expect(within(first).getByText(finding, { exact: true })).toBeVisible();
      expect(first).toHaveTextContent(new RegExp(`\\b${present}\\b`, "u"));
      expect(second).toHaveTextContent("High · Direct");
      expect.soft(first).not.toHaveTextContent("·");

      const section = entry.sections.find(({ heading }) => heading === title);
      const table = section?.blocks.find(({ type }) => type === "table");
      if (!section || !table) throw new Error("Missing written creditor-document table");
      const { statement } = traceDetails(
        { ...props(entry).snapshot, chips: {} },
        entry,
        section,
        table,
        80,
      );
      expect(statement.split("\n")).toContain(retained);
      expect(statement).not.toContain(`${omitted} —`);
      expect(statement).toContain(finding);
      for (const screenTitle of SCREEN_TITLES) {
        expect(screen.getByRole("region", { name: screenTitle })).toBeVisible();
      }
    },
  );
});

describe("the credit screening lead", () => {
  it("draws the five screens and every cell of the fixture, verbatim", () => {
    render(<CreditScreeningLead {...props(creditScreeningEntry())} />);
    for (const title of SCREEN_TITLES) {
      const table = screen.getByRole("table", { name: title, hidden: true });
      const header = within(table)
        .getAllByRole("columnheader", { hidden: true })
        .map((item) => item.textContent);
      expect(header).toEqual([...SCREEN_HEADERS]);
      const cells = within(table)
        .getAllByRole("row", { hidden: true })
        .slice(1)
        .map((row) =>
          within(row)
            .getAllByRole("cell", { hidden: true })
            .map((cell) => cell.textContent),
        );
      expect(cells).toEqual(fixtureRows(title));
    }
    // Nothing of the short snapshot's own gap tiles, and no module code, source or register column.
    expect(screen.queryByText(/key figures/i)).toBeNull();
    expect(screen.queryByText(/could not read/i)).toBeNull();
    const text = document.body.textContent;
    expect(text).not.toMatch(/CP-/);
    expect(text).not.toMatch(/source_ref|_module_id|TL\d\d?\.\d/);
  });

  it("keeps the five screen tiles on the Credit Screening Modules route", () => {
    const entry = without("Liquidity and forward-risk screen");
    entry.sections = entry.sections.map((section) =>
      SCREEN_TITLES.some((title) => section.heading === title)
        ? { ...section, screen: true }
        : section,
    );
    renderSnapshotPage(entry, "credit_screening");
    expect(screen.getByRole("heading", { name: "Credit screening" })).toBeVisible();
    expect(screen.queryByRole("region", { name: "Key figures" })).toBeNull();
    expect(screen.queryByRole("region", { name: "Change screen" })).toBeNull();
    for (const title of SCREEN_TITLES)
      expect(screen.getByRole("region", { name: title })).toBeVisible(); // G-6
    const gap = within(screen.getByRole("region", { name: "Liquidity and forward-risk screen" })); // G-6
    fireEvent.click(gap.getByRole("button", { name: /sources.*gap/i }));
    expect(screen.getByRole("dialog")).toHaveTextContent(
      "its table is missing or appears more than once",
    );
  });

  it("draws the gap tile, and only for that screen, when a screen is missing or its header differs", () => {
    const { unmount } = render(
      <CreditScreeningLead {...props(without("Liquidity and forward-risk screen"))} />,
    );
    expect(screen.getAllByRole("table", { hidden: true })).toHaveLength(4);
    // The gap tile names its screen as its title (main's GapTile: a heading, not a chip span).
    expect(
      screen.getByRole("heading", { name: /Liquidity and forward-risk screen/ }),
    ).toBeInTheDocument();
    expect(screen.getByText(/could not read/i)).toBeInTheDocument();
    unmount();
    render(
      <CreditScreeningLead
        {...props(withHeaders("Credit screen", ["Topic", "Finding", "Materiality", "Evidence"]))}
      />,
    );
    expect(screen.getAllByRole("table", { hidden: true })).toHaveLength(4);
    expect(screen.getAllByText(/could not read/i)).toHaveLength(1);
  });

  it("leaves the short snapshot's own reading for any other pathway", () => {
    renderSnapshotPage(creditScreeningEntry(), "short_snapshot");
    // G-6: the slot read nothing, so no card is drawn.
    expect(screen.queryByRole("region", { name: "Key figures" })).toBeNull(); // G-6
    expect(screen.queryByRole("region", { name: "Credit screen" })).toBeNull();
  });

  it("draws the next step at secondary strength with a visible label, and the materiality mark without regard to case", () => {
    const entry = creditScreeningEntry();
    const sections = entry.sections.map((item) =>
      item.heading === "Credit screen"
        ? {
            ...item,
            blocks: item.blocks.map((block) =>
              block.type === "table"
                ? {
                    ...block,
                    rows: block.rows.map((row, at) => ({
                      ...row,
                      cells: row.cells.map((cell, column) =>
                        column === 2
                          ? (["HIGH", "high", "High", "Medium", "Low", "Low"][at] ?? cell)
                          : cell,
                      ),
                    })),
                  }
                : block,
            ),
          }
        : item,
    );
    render(<CreditScreeningLead {...props({ ...entry, sections })} />);
    const tile = screen.getByRole("region", { name: "Credit screen" }); // G-6
    const items = within(tile).getAllByRole("listitem");
    const marks = items.map((item) => item.querySelector("span.font-medium"));
    expect(marks.slice(0, 3).map((mark) => mark?.textContent)).toEqual(["HIGH", "high", "High"]);
    for (const mark of marks.slice(0, 3)) expect(mark).toHaveClass("text-warning-text");
    for (const mark of marks.slice(3)) expect(mark).not.toHaveClass("text-warning-text");
    const next = within(items[1] as HTMLElement).getByText("Full assessment of resilience");
    expect(next).toHaveClass("text-text-secondary");
    expect(next.textContent).toBe("Full assessment of resilience");
    expect(within(items[1] as HTMLElement).getByText("Next step")).toBeInTheDocument();
  });
});

it("U16-10 drops the repeated topic banner and preserves the financial-change findings", () => {
  renderSnapshotPage(creditScreeningEntry(), "credit_screening");
  const tile = within(screen.getByRole("region", { name: "Financial change screen" }));
  const rows = tile.getAllByRole("listitem");
  expect(rows[0]).toHaveTextContent(
    "The annual report and one interim statement cover the same perimeter.",
  );
  expect(rows[1]).toHaveTextContent("Operating margin fell by about one point on input costs.");
  expect(rows[2]).toHaveTextContent("Cash conversion held broadly steady against the prior year.");
  expect(tile.queryByText("Topic by topic", { exact: true })).toBeNull();
});

// U-16-SCREENING answer key (U16-11, U16-12): the published CP-L10 fixture, cells verbatim.
function withScreenCell(heading: string, row: number, column: number, value: string): OutputEntry {
  const entry = creditScreeningEntry();
  return {
    ...entry,
    sections: entry.sections.map((item) =>
      item.heading === heading
        ? {
            ...item,
            blocks: item.blocks.map((block) =>
              block.type === "table"
                ? {
                    ...block,
                    rows: block.rows.map((r, at) =>
                      at === row
                        ? { ...r, cells: r.cells.map((c, k) => (k === column ? value : c)) }
                        : r,
                    ),
                  }
                : block,
            ),
          }
        : item,
    ),
  };
}

const rowOf = (title: string, topic: string): HTMLElement => {
  const tile = within(screen.getByRole("region", { name: title }));
  const row = tile
    .getAllByRole("listitem")
    .find((item) => within(item).queryByText(topic, { exact: true }));
  if (!row) throw new Error(`Missing published row ${topic}`);
  return row;
};

describe("U16-11 Credit screen: finding and materiality", () => {
  const title = "Credit screen";
  const rows = [
    {
      topic: "Business durability",
      finding: "Demand is stable and the customer base is broad.",
      word: "Medium",
    },
    {
      topic: "Margin and free cash flow resilience",
      finding: "Free cash flow stays positive under a modest cost shock.",
      word: "High",
    },
    {
      topic: "Governance and sponsor behaviour",
      finding: "The owner has paid small dividends and no large distributions.",
      word: "Low",
    },
  ] as const;

  it("U16-11 leads each row with the written finding, not its field label", () => {
    renderSnapshotPage(creditScreeningEntry(), "credit_screening");
    for (const { topic, finding } of rows) {
      const row = within(rowOf(title, topic));
      const written = row.getByText(finding, { exact: true });
      expect(written).toHaveClass("text-text-primary");
      expect(row.getByText(topic, { exact: true })).not.toHaveClass("text-text-primary");
    }
  });

  it("U16-11 names the materiality field beside every supplied word, not by colour alone", () => {
    renderSnapshotPage(creditScreeningEntry(), "credit_screening");
    for (const { topic, word } of rows) {
      const row = rowOf(title, topic);
      expect(row.textContent).toMatch(new RegExp(`Materiality[\\s:\\u2014-]*${word}\\b`, "u"));
      expect(within(row).getByText(word, { exact: true })).toBeVisible();
    }
  });

  it("U16-11 keeps an unlisted materiality label verbatim, neutral and ungraded (control)", () => {
    const entry = withScreenCell(title, 0, 2, "Severe");
    renderSnapshotPage(entry, "credit_screening");
    const row = within(rowOf(title, "Business durability"));
    const mark = row.getByText("Severe", { exact: true });
    expect(mark).toBeVisible();
    expect(mark).not.toHaveClass("text-warning-text");
    expect(row.queryByText(/^(High|Medium|Low)$/u)).toBeNull();
  });
});

describe("U16-12 Liquidity and forward-risk screen: finding paired with its action", () => {
  const title = "Liquidity and forward-risk screen";
  const topic = "Accessible liquidity and uses";
  const finding = "Accessible cash exceeds planned uses over the next year.";
  const action = "Full assessment of liquidity";

  it("U16-12 shows the written action in the finding's own row as readable body text with its label", () => {
    renderSnapshotPage(creditScreeningEntry(), "credit_screening");
    const row = within(rowOf(title, topic));
    expect(row.getByText(finding, { exact: true })).toBeVisible();
    const label = row.getByText("Next step", { exact: true });
    expect(label).toBeVisible();
    const written = row.getByText(action, { exact: true });
    expect(written).toBeVisible();
    expect(written.closest("p")).not.toHaveClass("text-caption");
    expect(label.closest("p")).not.toHaveClass("text-caption");
  });

  it("U16-12 keeps a long, multiline action exact and unclipped", () => {
    const long =
      "Full assessment of liquidity\nthen review the undrawn facility terms and the covenant headroom before the next report";
    renderSnapshotPage(withScreenCell(title, 0, 4, long), "credit_screening");
    const row = within(rowOf(title, topic));
    const written = row.getByText(
      (_, node) => node?.tagName === "SPAN" && node.textContent === long,
    );
    expect(written.className).toMatch(/whitespace-pre/u);
    expect(written.closest("p")?.className ?? "").not.toMatch(/truncate|line-clamp/u);
    expect(within(rowOf(title, topic)).getByText("Next step", { exact: true })).toBeVisible();
  });

  it("U16-12 names a module code in the action by the run's pathway (control)", () => {
    renderSnapshotPage(withScreenCell(title, 0, 4, "Upgrade to CP-L10"), "credit_screening");
    const row = within(rowOf(title, topic));
    expect(row.getByText("Upgrade to Credit screening", { exact: true })).toBeVisible();
    expect(screen.getByRole("region", { name: title }).textContent).not.toMatch(/CP-L10/u);
  });

  it("U16-12 keeps the row's own source control on the finding (line 58)", () => {
    renderSnapshotPage(creditScreeningEntry(), "credit_screening");
    const row = within(rowOf(title, topic));
    const source = row.getByRole("button", { name: `Show sources for ${topic}` });
    fireEvent.click(source);
    const dialog = screen.getByRole("dialog");
    expect(dialog).toHaveTextContent(finding);
    expect(within(dialog).getByRole("link", { name: "Open in Evidence" })).toHaveAttribute(
      "href",
      expect.stringMatching(/-58$/u),
    );
  });
});
