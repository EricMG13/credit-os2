// The first cases read retained TransDigm CP-1 handoffs (outdated evidence: shape and scope only);
// expected values are written out by hand from each `Chart data: debt maturities`. The adversarial
// cases are synthetic, built from the module contract (the CP-1 debt maturities chart table); not a
// real handoff. jsdom measures every figure at 600 px (src/setup.ts); the layouts at the real
// widths (412 px at 1128, 318 px at 390) are tested on `wallLayout` directly.
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { entry, section, table } from "../../overview/rows.fixture";
import { expectNote, sourcesText } from "../fixtures/sourceNote";
import { edited, setCell } from "../fixtures/mutations";
import { cp1Entry, distressedCp1Entry, leadProps, relativeValueCp1Entry } from "../fixtures/load";
import { citesSource } from "../kit/reader";
import { MaturityTile } from "./Maturity";
import { SIZE, textWidth } from "../kit/marks";
import { GAP_WORDS, wallLayout, type WallSlot } from "./maturityGeometry";

afterEach(cleanup);

const HEADERS = ["Period", "Debt maturing", "Reporting unit", "Basis and limitation"];

function wall(
  rows: string[][],
  charts = [{ title: "Debt maturities", table: 10, unit: "US$m", columns: [1] }],
  basis = "Unaudited.",
) {
  return entry("CP-1", charts, [
    section(
      "Chart data: debt maturities",
      9,
      table(
        10,
        HEADERS,
        rows.map((row) => [...row, "US$m", basis]),
      ),
    ),
  ]);
}

const draw = (data: ReturnType<typeof wall>) => {
  render(<MaturityTile lead={leadProps(data)} />);
  return screen.getByRole("region", { name: "Debt maturities" });
};
const num = (element: Element | null | undefined, name: string) =>
  Number(element?.getAttribute(name));
const bar = (tile: HTMLElement, label: string) => tile.querySelector(`[data-bar="${label}"]`);
const gap = (tile: HTMLElement, reason: string) =>
  [...tile.querySelectorAll("[data-gap]")].find((el) => el.getAttribute("data-gap") === reason);

describe("MaturityTile on the accepted handoff", () => {
  it("is titled plainly and names the unit in the kicker", () => {
    const tile = draw(cp1Entry());
    expect(within(tile).getByRole("heading", { name: "Debt maturities" })).toBeVisible();
    expect(within(tile).getByText("Debt maturities · $m")).toBeVisible();
  });
  it("draws at the measured width: a viewBox of real pixels", () => {
    const tile = draw(cp1Entry());
    const svg = within(tile).getByRole("img");
    expect(svg).toHaveAttribute("width", "100%");
    expect(svg.getAttribute("viewBox")).toMatch(/^0 0 600 \d+$/);
    expect(svg.getAttribute("data-layout")).toBe("columns");
  });
  it("draws each dated bar in proportion on a year axis and the undated bucket after a break", () => {
    const tile = draw(cp1Entry());
    expect(num(bar(tile, "FY2028"), "height") / num(bar(tile, "FY2029"), "height")).toBeCloseTo(
      6637 / 4768,
      6,
    );
    expect(num(bar(tile, "FY2025"), "height") / num(bar(tile, "FY2028"), "height")).toBeCloseTo(
      580 / 6637,
      6,
    );
    // The undated bar is inset by 0.75 on each side for its stroke.
    expect(
      (num(bar(tile, "Thereafter"), "height") + 1.5) / num(bar(tile, "FY2028"), "height"),
    ).toBeCloseTo(12637 / 6637, 6);
    const slot = num(bar(tile, "FY2026"), "x") - num(bar(tile, "FY2025"), "x");
    expect(num(bar(tile, "FY2029"), "x") - num(bar(tile, "FY2028"), "x")).toBeCloseTo(slot, 6);
    expect(num(bar(tile, "Thereafter"), "x") - num(bar(tile, "FY2029"), "x")).toBeGreaterThan(
      slot + 10,
    );
    expect(tile.querySelector("[data-axis-break]")).not.toBeNull();
  });
  it("tints each bar by its amount against the largest (ruling C4), legend in words", () => {
    const tile = draw(cp1Entry());
    // Largest |amount| 12,637 (Thereafter). Shares by hand: 580/12637 = 0.0459, 92/12637 = 0.0073
    // (both amount-1); 6637/12637 = 0.5252 (amount-3); 4768/12637 = 0.3773 (amount-2); 1 (amount-5).
    const expected: [string, string][] = [
      ["FY2025", "amount-1"],
      ["FY2026", "amount-1"],
      ["FY2027", "amount-1"],
      ["FY2028", "amount-3"],
      ["FY2029", "amount-2"],
      ["Thereafter", "amount-5"],
    ];
    for (const [label, tone] of expected) {
      const mark = bar(tile, label);
      expect(mark).toHaveClass(`fill-scale-${tone}`);
      expect(mark).toHaveClass("stroke-scale-amount-edge");
    }
    // The undated bar keeps its inset and 1.5 stroke; dated bars have a 1 px stroke.
    expect(bar(tile, "Thereafter")?.getAttribute("stroke-width")).toBe("1.5");
    expect(bar(tile, "FY2028")?.getAttribute("stroke-width")).toBe("1");
    const legend = [...tile.querySelectorAll("[data-legend]")].map((item) => item.textContent);
    expect(legend).toEqual([
      "Shade by size against the biggest bar: smallest",
      "smaller",
      "middle",
      "bigger",
      "biggest",
    ]);
    expect(tile.textContent).not.toMatch(/Dated period|After the axis break/);
  });
  it("draws the two small years at the 2 px minimum, with no note about it", () => {
    const tile = draw(cp1Entry());
    expect(num(bar(tile, "FY2026"), "height")).toBe(2);
    expect(num(bar(tile, "FY2027"), "height")).toBe(2);
    expect(num(bar(tile, "FY2025"), "height")).toBeGreaterThan(2);
    expect(tile.textContent).not.toMatch(/2 px minimum/);
  });
  it("prints no bracket, no sum and no ranking (ruling i)", () => {
    const tile = draw(cp1Entry());
    expect(tile.querySelector("[data-bracket]")).toBeNull();
    expect(tile.textContent).not.toMatch(/764|deriv|largest|before FY2028|only|wall of/i);
  });
  it("says every amount in the aria-label, and nothing else", () => {
    const tile = draw(cp1Entry());
    expect(within(tile).getByRole("img").getAttribute("aria-label")).toBe(
      "Debt maturities, $m: FY25 580, FY26 92, FY27 92, FY28 6,637, FY29 4,768, Thereafter 12,637.",
    );
  });
  it("draws all SVG text at 11 px or more", () => {
    const tile = draw(cp1Entry());
    for (const text of tile.querySelectorAll("svg text"))
      expect(Number(text.getAttribute("font-size"))).toBeGreaterThanOrEqual(11);
  });
  it("has one trace control, the full-wall link at a 32 px target, a table view, and no citation", () => {
    const tile = draw(cp1Entry());
    expect(within(tile).getAllByRole("link", { name: /^Source for / })).toHaveLength(1);
    const full = within(tile).getByRole("link", { name: "Full wall on Overview" });
    expect(full).toHaveAttribute("href", "#overview");
    expect(full.className).toMatch(/min-h-8/);
    expect(full.className).toMatch(/max-\[480px\]:min-h-11/);
    fireEvent.click(within(tile).getByRole("button", { name: /Table view/ }));
    const rows = within(within(tile).getByRole("table"))
      .getAllByRole("row")
      .map((row) => [...row.querySelectorAll("th, td")].map((cell) => cell.textContent));
    expect(rows).toEqual([
      ["Period", "Amount"],
      ["FY25", "580"],
      ["FY26", "92"],
      ["FY27", "92"],
      ["FY28", "6,637"],
      ["FY29", "4,768"],
      ["Thereafter", "12,637"],
    ]);
    // Every basis note of this table cites a page ("Annual p153"): none is drawn.
    expect(tile.textContent).not.toMatch(/p153|p144|Annual p/);
  });
});

describe("MaturityTile on the other retained handoffs", () => {
  it("does not draw the relative value note that cites the annual Form 10-K", () => {
    const tile = draw(relativeValueCp1Entry());
    expect(tile.textContent).not.toMatch(/10-K|debt note|Source long-term/);
    // G-8: the module's note is read from the source control, not under the figure.
    expectNote(tile, "subordinated November 2027 maturity falls in FY2028.");
    expect(tile.textContent).not.toMatch(/2 px minimum/);
    expect(within(tile).getByRole("img").getAttribute("aria-label")).toBe(
      "Debt maturities, $m: FY25 93, FY26 92, FY27 92, FY28 6,637, FY29 4,768, Thereafter 12,637.",
    );
  });
  it("draws no distressed note that cites a calculation or filing page", () => {
    const tile = draw(distressedCp1Entry());
    expect(tile.textContent).not.toMatch(/C10|page|filing/i);
    expect(num(bar(tile, "FY2025"), "height") / num(bar(tile, "FY2028"), "height")).toBeCloseTo(
      580 / 6637,
      6,
    );
  });
});

describe("citesSource", () => {
  it("treats a named filing as a source reference, beside the library's own", () => {
    expect(citesSource("excludes finance leases; annual Form 10-K debt note.")).toBe(true);
    expect(citesSource("from the 10-Q")).toBe(true);
    expect(citesSource("per the annual report")).toBe(true);
    expect(citesSource("as the prospectus states")).toBe(true);
    expect(citesSource("Annual p153; excludes finance leases.")).toBe(true);
    expect(citesSource("Calculated at debt-table precision, C10.")).toBe(true);
    expect(citesSource("Same schedule and exclusions.")).toBe(false);
    expect(citesSource("Fiscal, not calendar year.")).toBe(false);
  });
});

describe("MaturityTile states (synthetic, from the module contract)", () => {
  it("draws a stated gap as a hatched slot with its reason", () => {
    const tile = draw(
      wall([
        ["FY2025", "100"],
        ["FY2026", "Not supplied: refinancing terms pending"],
        ["FY2027", "300"],
      ]),
    );
    expect(bar(tile, "FY2026")).toBeNull();
    expect(gap(tile, "FY2026: Not supplied: refinancing terms pending")).toBeDefined();
    // G-8: the reason is read from the source control, not under the figure.
    expectNote(tile, "FY2026: refinancing terms pending.");
    expect(within(tile).getByText("Not supplied", { selector: "span" })).toBeVisible();
  });
  it("keeps a year with no row on the axis as a gap slot, never zero", () => {
    const tile = draw(
      wall([
        ["FY2025", "100"],
        ["FY2027", "300"],
      ]),
    );
    expect(gap(tile, "FY2026: No row read")).toBeDefined();
    // G-8: the reason is read from the source control, not under the figure.
    expectNote(tile, "FY2026: this page could not read a row for this year.");
    const slot = num(bar(tile, "FY2027"), "x") - num(bar(tile, "FY2025"), "x");
    expect(slot).toBeGreaterThan(0);
  });
  it("keeps a stated zero as a value: no height, labelled 0", () => {
    const tile = draw(
      wall([
        ["FY2025", "0"],
        ["FY2026", "300"],
      ]),
    );
    expect(num(bar(tile, "FY2025"), "height")).toBe(0);
    expect(within(tile).getByRole("img").getAttribute("aria-label")).toContain("FY25 0,");
    expect(tile.textContent).not.toMatch(/2 px minimum/);
  });
  it("keeps a reason that names a source in Evidence", () => {
    const tile = draw(
      wall([
        ["FY2025", "100"],
        ["FY2026", "Not supplied: see the annual report"],
      ]),
    );
    // G-8: the reason is read from the source control, not under the figure.
    expectNote(tile, "FY2026: Detail is in Evidence.");
    expect(tile.textContent).not.toMatch(/annual report/);
  });
  it("draws the one gap pattern for a period stated twice, no amount, or no table", () => {
    let tile = draw(
      wall([
        ["FY2026", "100"],
        ["2026", "200"],
      ]),
    );
    expect(tile.textContent).toBe(
      "Debt maturities · $mThis page could not read the maturity wall because 2026 appears more than once.",
    );
    cleanup();
    // One year written two ways the period rule reads as the same year.
    tile = draw(
      wall([
        ["FY2026/27", "100"],
        ["FY27", "200"],
      ]),
    );
    expect(tile.textContent).toBe(
      "Debt maturities · $mThis page could not read the maturity wall because FY27 appears more than once.",
    );
    cleanup();
    // No amount and no reason stated: the page's own words.
    tile = draw(wall([["FY2026", "n/a"]]));
    expect(tile.textContent).toBe(
      "Debt maturities · $mThis page could not read an amount for any period of the maturity wall.",
    );
    cleanup();
    tile = draw(wall([["FY2026", "1"]], []));
    expect(tile.textContent).toBe("Debt maturitiesThis page could not read the debt maturities.");
    expect(tile.className).not.toMatch(/gap-hatch/);
  });
});

describe("MaturityTile: every amount is a stated gap", () => {
  const REASON = "Not supplied: maturity note not in the filing read";
  it("prints the module's own reason once when every period states the same one", () => {
    const tile = draw(
      wall([
        ["FY2025", REASON],
        ["FY2026", REASON],
        ["FY2027", REASON],
      ]),
    );
    expect(tile.textContent).toBe(`Debt maturities · $m${REASON}.`);
    expect(tile.textContent).not.toMatch(/could not read an amount/);
    expect(tile.querySelector("svg")).toBeNull();
  });
  it("prints each distinct reason once with its periods when they differ", () => {
    const tile = draw(
      wall([
        ["FY2025", REASON],
        ["FY2026", "Not supplied: refinancing terms pending"],
        ["FY2027", REASON],
      ]),
    );
    expect(tile.textContent).toBe(
      `Debt maturities · $mFY2025, FY2027: ${REASON}. FY2026: Not supplied: refinancing terms pending.`,
    );
  });
  it("uses the page's wording when one period states no reason", () => {
    const tile = draw(
      wall([
        ["FY2025", REASON],
        ["FY2026", "n/a"],
      ]),
    );
    expect(tile.textContent).toBe(
      "Debt maturities · $mThis page could not read an amount for any period of the maturity wall.",
    );
  });
  it("draws a source dash as the dash", () => {
    const tile = draw(wall([["FY2025", "Not supplied: source dash"]]));
    expect(tile.textContent).toBe("Debt maturities · $m—");
  });
});

describe("MaturityTile: repeated notes", () => {
  it("prints a note that repeats across rows once, and only what each further row adds", () => {
    const tile = draw(relativeValueCp1Entry());
    // G-8: the notes are read from the source control, not under the figure.
    const text = sourcesText(tile);
    expect(text.split("Same schedule and exclusions").length - 1).toBe(1);
    expect(text).toContain("subordinated November 2027 maturity falls in FY2028.");
    expect(text).toContain("not allocated to individual later years.");
  });
  it("prints identical notes once", () => {
    const tile = draw(
      wall(
        [
          ["FY2025", "10"],
          ["FY2026", "20"],
        ],
        undefined,
        "Same basis.",
      ),
    );
    // G-8: the note is read from the source control, not under the figure.
    expect(sourcesText(tile).split("Same basis.").length - 1).toBe(1);
  });
});

describe("wallLayout at the real widths", () => {
  const cell = (text: string) => ({ text, value: Number(text), reason: null });
  const dated: WallSlot[] = [
    ["FY2025", "580"],
    ["FY2026", "92"],
    ["FY2027", "92"],
    ["FY2028", "6637"],
    ["FY2029", "4768"],
  ].map(([label = "", text = ""]) => ({ label, cell: cell(text) }));
  const undated: WallSlot[] = [{ label: "Thereafter", cell: cell("12637") }];
  it("draws columns at 508 px (span 6 at 1128) with every label inside its slot", () => {
    const layout = wallLayout(dated, undated, 508);
    expect(layout.layout).toBe("columns");
    const centres = layout.marks.map((mark) => mark.centre);
    const slot = (centres[1] ?? 0) - (centres[0] ?? 0);
    // "FY2025" and "6,637" at 12 px are under 46 px wide; the slot holds them.
    expect(slot).toBeGreaterThanOrEqual(46);
    expect(layout.marks.at(-1)?.centre ?? 0).toBeLessThan(508 - 30);
  });
  it("keeps columns at 412 px and 318 px by expanding layout width for horizontal scroll", () => {
    for (const narrow of [412, 318]) {
      const layout = wallLayout(dated, undated, narrow);
      expect(layout.layout).toBe("columns");
      expect(layout.width).toBeGreaterThan(narrow);
      const [first, , , fourth] = layout.marks;
      expect((fourth?.height ?? 0) / (first?.height ?? 1)).toBeCloseTo(6637 / 580, 6);
      expect(layout.breakAt).not.toBeNull();
      for (const mark of layout.marks) {
        expect(mark.x).toBeGreaterThanOrEqual(layout.from);
        expect(mark.x + mark.width).toBeLessThanOrEqual(layout.to);
      }
      for (let i = 1; i < layout.marks.length; i += 1) {
        expect(layout.marks[i]?.centre ?? 0).toBeGreaterThan(layout.marks[i - 1]?.centre ?? 0);
      }
    }
  });
  it("drops negative bars downward from zero with value below bar and clear of X-axis labels", () => {
    const tile = draw(
      wall([
        ["FY2025", "-100"],
        ["FY2026", "300"],
      ]),
    );
    const negBar = bar(tile, "FY2025");
    const posBar = bar(tile, "FY2026");
    const zeroY = num(posBar, "y") + num(posBar, "height");
    expect(num(negBar, "y")).toBeCloseTo(zeroY, 6);
    expect(num(negBar, "height")).toBeGreaterThan(0);
    const negValue = [...tile.querySelectorAll('[data-part="value"]')].find(
      (el) => el.textContent === "-100" || el.textContent === "−100",
    );
    const negLabel = [...tile.querySelectorAll('[data-part="label"]')].find(
      (el) => el.textContent === "FY25",
    );
    expect(negValue).toBeDefined();
    expect(negLabel).toBeDefined();
    expect(num(negValue, "y")).toBeGreaterThan(num(negBar, "y") + num(negBar, "height"));
    expect(num(negLabel, "y")).toBeGreaterThan(num(negValue, "y"));
  });
  it("sizes bar width to the narrowest slot so undated bars never overflow or overlap when datedSlot > undatedSlot", () => {
    const layout = wallLayout(
      [{ label: "Nine months ended 2024-06-29", cell: { text: "100", value: 100, reason: null } }],
      [
        { label: "TBD", cell: { text: "5", value: 5, reason: null } },
        { label: "N/A", cell: { text: "10", value: 10, reason: null } },
      ],
      200,
    );
    for (const mark of layout.marks) {
      expect(mark.x).toBeGreaterThanOrEqual(layout.from);
      expect(mark.x + mark.width).toBeLessThanOrEqual(layout.to);
    }
    for (let i = 1; i < layout.marks.length; i += 1) {
      const prev = layout.marks[i - 1];
      const curr = layout.marks[i];
      if (!prev || !curr) continue;
      expect(prev.x + prev.width).toBeLessThanOrEqual(curr.x);
    }
  });
  it("adds headroom above zero when negative maturities appear with gap or none marks so mark.y and gap text never clip above y = 0", () => {
    const cases: WallSlot[][] = [
      [
        { label: "FY2025", cell: { text: "-500", value: -500, reason: null } },
        {
          label: "FY2026",
          cell: { text: "Not supplied: missing", value: null, reason: "missing" },
        },
      ],
      [
        { label: "FY2025", cell: { text: "-1000", value: -1000, reason: null } },
        {
          label: "FY2026",
          cell: { text: "Not supplied: missing", value: null, reason: "missing" },
        },
        { label: "FY2027", cell: { text: "100", value: 100, reason: null } },
      ],
      [
        { label: "FY2025", cell: { text: "-500", value: -500, reason: null } },
        { label: "FY2026", cell: null },
      ],
    ];
    for (const slots of cases) {
      const layout = wallLayout(slots, [], 508);
      for (const mark of layout.marks) {
        if (mark.kind === "bar") continue;
        expect(mark.y).toBeGreaterThanOrEqual(0);
        const lines = GAP_WORDS[mark.kind].length;
        expect(mark.y - 5 - (lines - 1) * 13 - 10).toBeGreaterThanOrEqual(2);
      }
    }
  });
});

describe("MaturityTile: a source clause after a sentence in a Basis cell (S15-3-2)", () => {
  const withBasis = (basis: string) =>
    draw(
      edited(cp1Entry(), (tbl, heading) =>
        heading !== "Chart data: debt maturities"
          ? tbl
          : {
              ...tbl,
              rows: tbl.rows.map((row) => {
                const cells = [...row.cells];
                cells[tbl.headers.indexOf("Basis and limitation")] = basis;
                return { ...row, cells };
              }),
            },
      ),
    );
  it("leaves out a 'Source:' clause that follows a sentence", () => {
    const tile = withBasis("Face amounts as stated. Source: lender presentation, slide 4.");
    expect(tile.textContent).not.toMatch(/lender presentation/);
  });
  it("still leaves out a 'Source:' clause at the start", () => {
    const tile = withBasis("Source: lender presentation.");
    expect(tile.textContent).not.toMatch(/lender presentation/);
  });
});

describe("MaturityTile: a source dash in a partly stated wall (S15-5-3)", () => {
  it("reads the dash in the note and the table, never the words 'source dash'", () => {
    // Mutation of the retained TransDigm CP-1 (not a real handoff): FY2026 Debt maturing.
    // Answer key: the kit's source-dash rule (the all-gap case above): it reads "—".
    const tile = draw(
      setCell(
        cp1Entry(),
        "Chart data: debt maturities",
        1,
        "Debt maturing",
        "Not supplied: source dash",
      ),
    );
    expect(tile.textContent).not.toMatch(/source dash/i);
    // G-8: the gap reason is read from the source control, not under the figure.
    expect(sourcesText(tile)).toMatch(/FY2026: —/);
  });
});

describe("wallLayout right-edge label fit (C-06)", () => {
  const cell = (text: string) => ({ text, value: Number(text.replace(/,/g, "")), reason: null });

  it("wraps 'Maturity not stated' cleanly inside 508px without horizontal scroll chopping the right edge", () => {
    const dated: WallSlot[] = [
      ["2026", "500"],
      ["2027", "300"],
      ["2028", "0"],
      ["2029", "500"],
      ["2030", "1,194"],
      ["2031", "1,000"],
      ["2032", "0"],
      ["2033", "500"],
    ].map(([label = "", text = ""]) => ({ label, cell: cell(text) }));
    const undated: WallSlot[] = [{ label: "Maturity not stated", cell: cell("50") }];
    const layout = wallLayout(dated, undated, 508);
    expect(layout.width).toBeLessThanOrEqual(508);
    const last = layout.marks.at(-1);
    expect(last).toBeDefined();
    const maxLine = Math.max(...(last?.labelLines ?? []).map((line) => textWidth(line, SIZE.tick)));
    expect((last?.centre ?? 0) + maxLine / 2).toBeLessThanOrEqual(layout.width - 8);
    expect(last?.labelLines).toEqual(["Maturity", "not", "stated"]);
  });

  it("keeps any long single-word right-edge undated label inside the SVG viewBox with >= 8px margin", () => {
    const dated: WallSlot[] = [
      ["2026", "500"],
      ["2027", "300"],
      ["2028", "400"],
    ].map(([label = "", text = ""]) => ({ label, cell: cell(text) }));
    const undated: WallSlot[] = [{ label: "Undetermined", cell: cell("100") }];
    for (const width of [412, 508]) {
      const layout = wallLayout(dated, undated, width);
      const last = layout.marks.at(-1);
      expect(last).toBeDefined();
      const maxLine = Math.max(
        ...(last?.labelLines ?? []).map((line) => textWidth(line, SIZE.tick)),
      );
      expect((last?.centre ?? 0) + maxLine / 2).toBeLessThanOrEqual(layout.width - 8);
    }
  });

  it("fits a 7-year wall with No row gaps and 'Maturity not stated' inside 412px without horizontal overflow or label overlap", () => {
    const dated: WallSlot[] = [
      { label: "2027", cell: cell("300") },
      { label: "2028", cell: null },
      { label: "2029", cell: cell("500") },
      { label: "2030", cell: null },
      { label: "2031", cell: cell("1505") },
      { label: "2032", cell: null },
      { label: "2033", cell: cell("1694") },
    ];
    const undated: WallSlot[] = [{ label: "Maturity not stated", cell: cell("38") }];
    const layout = wallLayout(dated, undated, 412);
    expect(layout.width).toBeLessThanOrEqual(412);
    const maxLineWidth = (mark: (typeof layout.marks)[number]) =>
      Math.max(
        textWidth(mark.text ?? "", SIZE.value),
        ...mark.labelLines.map((line) => textWidth(line, SIZE.tick)),
        ...(mark.kind === "bar" ? [] : GAP_WORDS[mark.kind].map((w) => textWidth(w, SIZE.tick))),
      );
    for (const mark of layout.marks) {
      expect(mark.x).toBeGreaterThanOrEqual(0);
      expect(mark.x + mark.width).toBeLessThanOrEqual(layout.width);
      const half = maxLineWidth(mark) / 2;
      expect(mark.centre - half).toBeGreaterThanOrEqual(0);
      expect(mark.centre + half).toBeLessThanOrEqual(layout.width);
    }
    for (let i = 1; i < layout.marks.length; i += 1) {
      const prev = layout.marks[i - 1];
      const curr = layout.marks[i];
      if (!prev || !curr) continue;
      expect(prev.centre + maxLineWidth(prev) / 2).toBeLessThanOrEqual(
        curr.centre - maxLineWidth(curr) / 2,
      );
    }
    const last = layout.marks.at(-1);
    expect(last?.labelLines).toEqual(["Maturity", "not", "stated"]);
  });
});
