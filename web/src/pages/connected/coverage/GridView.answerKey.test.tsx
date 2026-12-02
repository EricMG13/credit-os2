// S6 Phase B, key K1 (B1): Coverage's grid on the S2 `DataTable`. Written by hand from
// phase-b-s2-plan.md section 6 K1 and the appended rulings (M1-M3, C-D5-1, S6-Q12, S6-Q28, S6-Q29,
// T5-L2). The implementer does not edit, rename, skip or weaken it. Every expected string is copied
// from the file named beside it. "Re-keyed at T4b / L-S4b1": the default column list (K1-1); re-keyed at T4b / L-S4b1 (K1-2/K1-3 headings from R16's catalogue).
// S6-C1b (phase-c-plan.md section 6.1): K1-1 and K1-3 re-keyed at T4b for the credit columns
// (headings "Composite rating", "Int cover", "Δ Int cover YoY"; thirteen defaults) with the
// Northbridge cases (gross, secured, stated gaps). Column ids F_GROSS and F_SECURED are
// model.ts:722 and the new export of section 3.1; they are written out here as the C-S6 key reads them.
import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { GridView, type Sort } from "./GridView";
import {
  allColumns,
  DEFAULT_COLUMNS,
  groupOf,
  LIQUIDITY,
  rowsOf,
  type Column,
  type Reply,
} from "./model";
import type { Coverage, Fact } from "../coverageData";
import { build, CASH, fact, NET, REVENUE, UNDRAWN } from "./replyFixture";

// replyFixture.ts:5 (not exported)
const COVER = "cp-1/coverage-data/interest-cover";
// model.ts:722 (today unexported) and the new field of phase-c-plan.md 3.1.
const GROSS = "cp-1/coverage-data/gross-leverage";
const SECURED = "cp-1/coverage-data/secured-leverage";
// The two fields a reply sends beside build()'s six (coverage-fixture.cjs change 5; CP-1.md:190-193).
const CREDIT_FIELDS: Coverage["fields"] = [
  {
    id: GROSS,
    module: "CP-1",
    group: "Coverage data",
    label: "gross leverage",
    kind: "number",
    series: "period",
  },
  {
    id: SECURED,
    module: "CP-1",
    group: "Coverage data",
    label: "secured leverage",
    kind: "number",
    series: "period",
  },
];
// A stated gap in the shape of coverage_typed.py:146-166 (text "Not supplied: <reason>", at null, gap true).
const GAP_REASON = "debt stack gives cumulative leverage by instrument"; // proof/handoffs/CP-1.md:192, :210
const gapFact = (issuer: string, period = "FY2024", group: string | null = "FY/2024-Q3"): Fact => ({
  ...fact(issuer, SECURED, `Not supplied: ${GAP_REASON}`, "x", period, group),
  at: null,
  gap: true,
  reason: GAP_REASON,
});

afterEach(cleanup);

// The never-drawn words (plan, standing lines; spec 6.5) and the temperature words (G-3, G-24).
const NEVER = /\b(score|weight|cheap|rich|attractive|improving|deteriorating|recommendation)s?\b/i;
const TEMPERATURE_WORD = /\b(warm|hot)\b/i;

function draw(
  data: Reply,
  ids: readonly string[],
  over: { sort?: Sort; selected?: string | null } = {},
) {
  const group = groupOf(data.periodGroups, null);
  if (!group) throw new Error("the fixture holds no period group");
  const catalogue = allColumns(data);
  const columns = ids.map((id): Column => {
    const found = catalogue.find((column) => column.id === id);
    if (!found) throw new Error(`no column ${id}`);
    return found;
  });
  const onSort = vi.fn<(id: string) => void>();
  const onSelect = vi.fn<(issuer: string) => void>();
  const view = render(
    <GridView
      data={data}
      rows={rowsOf(data, group)}
      columns={columns}
      sort={over.sort ?? null}
      onSort={onSort}
      selected={over.selected ?? null}
      onSelect={onSelect}
    />,
  );
  return { ...view, onSort, onSelect };
}

// Heading label with every [hidden] descendant (the help span) excluded.
const headingName = (head: Element): string => {
  const copy = head.cloneNode(true) as Element;
  copy.querySelectorAll("[hidden]").forEach((node) => {
    node.remove();
  });
  return copy.textContent;
};
// names, not textContent: L-S2b puts help text in the heading (B1h-1)
const headings = () => screen.getAllByRole("columnheader").map((head) => headingName(head));

/** A row is the `tr` holding the issuer's link. */
const rowOf = (name: string) => screen.getByRole("link", { name }).closest("tr") as HTMLElement;

/** A cell is found by heading: the index of the `columnheader`, then that child of the row. */
function cellOf(name: string, heading: string): HTMLElement {
  const at = headings().indexOf(heading);
  if (at < 0) throw new Error(`no column heading ${heading}`);
  const cell = rowOf(name).children[at];
  if (!(cell instanceof HTMLElement)) throw new Error(`${name} has no cell ${heading}`);
  return cell;
}

/** Coverage.tsx:163-166 drops a default column whose field the reply does not carry: so does the key. */
const defaultsOf = (data: Reply): string[] => {
  const present = new Set(allColumns(data).map((column) => column.id));
  return DEFAULT_COLUMNS.filter((id) => present.has(id));
};

const dotsIn = (cell: HTMLElement) => [...cell.querySelectorAll<HTMLElement>("[data-temperature]")];

const withBands = (data: Reply, bands: Record<string, readonly number[]>): Reply => {
  if (!data.market) throw new Error("the fixture holds no market");
  return { ...data, market: { ...data.market, bands } };
};

describe("K1-1: structure on DataTable", () => {
  const data = () =>
    build(
      ["a", "b", "c", "d"],
      [fact("a", NET, "2.25", "x"), fact("b", NET, "3.00", "x"), fact("c", NET, "4.00", "x")],
    );

  it("draws one named, focusable, pinned region holding the named table", () => {
    draw(data(), defaultsOf(data()), { sort: { field: "issuer", dir: "asc" } });
    // DataTable draws no region of its own under stickyHeader (data-table.tsx:241).
    const regions = screen.getAllByRole("region");
    expect(regions).toHaveLength(1);
    const [region] = regions;
    expect(region).toHaveAccessibleName("Coverage grid");
    expect(region?.getAttribute("tabindex")).toBe("0");
    expect(region?.getAttribute("data-pin")).toBe("first-column");
    const table =
      screen.queryByRole("grid", { name: "Issuer table" }) ??
      screen.getByRole("table", { name: "Issuer table" });
    expect(region?.contains(table)).toBe(true);
  });

  // Re-keyed at T4b (phase-c-plan.md 3.1, 6.1): the defaults are the thirteen of 3.1; a default whose
  // field the reply does not carry is dropped (fact 3), so build()'s six fields draw nine.
  it("re-keyed at T4b: with the six fields, nine default headings in order, and the sort on Issuer", () => {
    draw(data(), defaultsOf(data()), { sort: { field: "issuer", dir: "asc" } });
    expect(headings()).toEqual([
      "Issuer",
      "Sector",
      "Composite rating",
      "3Y DM",
      "Net lev",
      "Δ Net lev YoY",
      "Int cover",
      "Δ Int cover YoY",
      "News",
    ]);
    expect(screen.getByRole("columnheader", { name: "Issuer" })).toHaveAttribute(
      "aria-sort",
      "ascending",
    );
  });

  it("re-keyed at T4b: with gross and secured leverage in the reply, the thirteen defaults of 3.1 in order", () => {
    const withCredit = build(
      ["a", "b", "c", "d"],
      [fact("a", NET, "2.25", "x"), fact("a", GROSS, "2.80", "x"), fact("a", SECURED, "1.50", "x")],
      { extraFields: CREDIT_FIELDS },
    );
    draw(withCredit, defaultsOf(withCredit));
    expect(headings()).toEqual([
      "Issuer",
      "Sector",
      "Composite rating",
      "3Y DM",
      "Net lev",
      "Δ Net lev YoY",
      "Total lev",
      "Δ Total lev YoY",
      "Secured lev",
      "Δ Secured lev YoY",
      "Int cover",
      "Δ Int cover YoY",
      "News",
    ]);
  });

  it("draws the four rows in the order given, each issuer a link to its report", () => {
    draw(data(), defaultsOf(data()));
    const names = screen
      .getAllByRole("link")
      .map((link) => link.textContent)
      .filter((text) => text.startsWith("Issuer"));
    expect(names).toEqual(["Issuer A", "Issuer B", "Issuer C", "Issuer D"]);
    // replyFixture.ts:53 folder `<key>-folder`
    expect(screen.getByRole("link", { name: "Issuer A" })).toHaveAttribute(
      "href",
      "/report/a-folder",
    );
  });

  it("pressing a heading asks the page to sort that column, once", () => {
    const { onSort } = draw(data(), defaultsOf(data()));
    fireEvent.click(screen.getByText("Net lev"));
    expect(onSort).toHaveBeenCalledTimes(1);
    expect(onSort).toHaveBeenCalledWith(`fact:${NET}`);
  });

  it("M3: the first heading and each row's first cell carry the kit's pinned classes", () => {
    // data-table.tsx:73 PINNED and :191-195 (sticky left-0)
    draw(data(), defaultsOf(data()));
    const [first] = screen.getAllByRole("columnheader");
    expect(first?.classList.contains("sticky")).toBe(true);
    expect(first?.classList.contains("left-0")).toBe(true);
    for (const name of ["Issuer A", "Issuer B", "Issuer C", "Issuer D"]) {
      const cell = rowOf(name).children[0];
      expect(cell?.classList.contains("sticky")).toBe(true);
      expect(cell?.classList.contains("left-0")).toBe(true);
    }
    // No other column is pinned.
    expect(screen.getAllByRole("columnheader")[1]?.classList.contains("left-0")).toBe(false);
    expect(rowOf("Issuer A").children[1]?.classList.contains("left-0")).toBe(false);
  });

  it("holds the open-panel button in the Issuer cell: one call with the key", () => {
    const { onSelect } = draw(data(), defaultsOf(data()));
    const button = within(rowOf("Issuer A")).getByRole("button", { name: "Open Issuer A panel" });
    expect(button).toHaveAttribute("data-open-panel", "a");
    expect(rowOf("Issuer A").children[0]?.contains(button)).toBe(true);
    fireEvent.click(button);
    expect(onSelect).toHaveBeenCalledTimes(1);
    expect(onSelect).toHaveBeenCalledWith("a");
  });

  it("S6-Q12: the selected issuer's button is pressed, every other is not", () => {
    draw(data(), defaultsOf(data()), { selected: "a" });
    expect(screen.getByRole("button", { name: "Open Issuer A panel" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    for (const name of ["Issuer B", "Issuer C", "Issuer D"]) {
      expect(screen.getByRole("button", { name: `Open ${name} panel` })).toHaveAttribute(
        "aria-pressed",
        "false",
      );
    }
  });

  it("S6-Q12: with no selection no button is pressed", () => {
    draw(data(), defaultsOf(data()));
    for (const button of screen.getAllByRole("button", { name: /^Open .* panel$/ })) {
      expect(button).toHaveAttribute("aria-pressed", "false");
    }
  });

  it("draws no never-drawn word and no temperature word", () => {
    const { container } = draw(data(), defaultsOf(data()));
    expect(container.textContent).not.toMatch(NEVER);
    expect(container.textContent).not.toMatch(TEMPERATURE_WORD);
  });
});

describe("K1-2: G-3, a dot and its band where a band is crossed, no tint and no word", () => {
  // Facts as Coverage.page.test.tsx:245-248: net 6.53 / 7.00 / 5.49 / none; cover 2.00 / 1.99 / 2.50.
  const facts = () => [
    fact("a", NET, "6.53", "x"),
    fact("a", COVER, "2.00", "x"),
    fact("b", NET, "7.00", "x"),
    fact("b", COVER, "1.99", "x"),
    fact("c", NET, "5.49", "x"),
    fact("c", COVER, "2.50", "x"),
  ];
  const IDS = ["issuer", `fact:${NET}`, `fact:${COVER}`];
  const keys = ["a", "b", "c", "d"];

  type Expected = { text: string; level: "warm" | "hot"; band: string; name: string } | null;
  // Band strings in G-3's form (01-ruling-design-grill.md:109), the kit's words
  // (creditColour.ts:70, :73-74; creditColour.temperatureMark.test.ts:5-8) and the dot's accessible
  // name (MetricTile.tsx:28-34 `temperatureName`).
  const NET_A: Expected = {
    text: "6.53x",
    level: "warm",
    band: "5.5x–7.0x warm band",
    name: "warm: 5.5x to 7.0x band",
  };
  const NET_B: Expected = {
    text: "7.00x",
    level: "hot",
    band: "7.0x and above: hot band",
    name: "hot: 7.0x and above: hot band",
  };
  const COVER_A: Expected = {
    text: "2.00x",
    level: "warm",
    band: "2.0x–2.5x warm band",
    name: "warm: 2.0x to 2.5x band",
  };
  const COVER_B: Expected = {
    text: "1.99x",
    level: "hot",
    band: "below 2.0x: hot band",
    name: "hot: below 2.0x: hot band",
  };

  const cases: [string, string, string, Expected][] = [
    ["A net", "Issuer A", "Net lev", NET_A],
    ["B net", "Issuer B", "Net lev", NET_B],
    ["C net", "Issuer C", "Net lev", null],
    ["A cover", "Issuer A", "Int cover", COVER_A],
    ["B cover", "Issuer B", "Int cover", COVER_B],
    ["C cover", "Issuer C", "Int cover", null],
  ];

  describe.each([
    ["the kit's defaults (market.bands = {})", (data: Reply) => withBands(data, {})],
    [
      "M2: bands the reply sends ({ leverage: [5.5, 7], cover: [2.5, 2] })",
      (data: Reply) => withBands(data, { leverage: [5.5, 7], cover: [2.5, 2] }),
    ],
  ])("with %s", (_name, bands) => {
    it.each(cases)("%s", (_label, issuer, heading, expected) => {
      draw(bands(build(keys, facts())), IDS);
      const cell = cellOf(issuer, heading);
      const dots = dotsIn(cell);
      if (expected === null) {
        expect(dots).toHaveLength(0);
        expect(cell.textContent).toMatch(heading === "Net lev" ? /5\.49x|2\.50x/ : /2\.50x/);
        return;
      }
      expect(cell.textContent).toContain(expected.text);
      expect(dots).toHaveLength(1);
      expect(dots[0]).toHaveAttribute("data-temperature", expected.level);
      expect(dots[0]).toHaveAttribute("data-band", expected.band);
      expect(dots[0]).toHaveAttribute("aria-label", expected.name);
    });

    it("D has no figure: a dash and no dot", () => {
      draw(bands(build(keys, facts())), IDS);
      const cell = cellOf("Issuer D", "Net lev");
      expect(cell.textContent).toContain("–");
      expect(dotsIn(cell)).toHaveLength(0);
    });
  });

  it("draws no tint class, no dot text and no temperature word anywhere", () => {
    const { container } = draw(build(keys, facts()), IDS);
    for (const gone of [".cs-cov-warm", ".cs-cov-hot", ".cs-cov-temp"]) {
      expect(container.querySelector(gone)).toBeNull();
    }
    expect(container.textContent).not.toMatch(TEMPERATURE_WORD);
    expect(container.textContent).not.toMatch(NEVER);
    for (const dot of container.querySelectorAll("[data-temperature]")) {
      expect(dot.textContent).toBe("");
    }
  });

  it("a keyboard focus on A's net-leverage dot draws the band as a tooltip", async () => {
    draw(build(keys, facts()), IDS);
    const [dot] = dotsIn(cellOf("Issuer A", "Net lev"));
    if (!dot) throw new Error("no dot");
    // tooltip.focusScroll.test.tsx:22-27
    fireEvent.keyDown(document.body, { key: "Tab" });
    // focus the row first: react-aria moves focus to the first row when nothing is focused (B1b finding; controller key correction)
    act(() => {
      rowOf("Issuer A").focus();
    });
    act(() => {
      dot.focus();
    });
    expect(await screen.findByRole("tooltip")).toHaveTextContent("5.5x–7.0x warm band");
  });

  it("admin bands are drawn as the one-decimal band (M2): leverage [4, 6], net 4.5", () => {
    // M2 (the /advisor critique) overrides the plan text's "4x–6x warm band": bounds are written in
    // G-3's form, one decimal, formatted in model.ts.
    const data = withBands(build(["a"], [fact("a", NET, "4.5", "x")]), { leverage: [4, 6] });
    draw(data, ["issuer", `fact:${NET}`]);
    const [dot] = dotsIn(cellOf("Issuer A", "Net lev"));
    expect(dot).toHaveAttribute("data-temperature", "warm");
    expect(dot).toHaveAttribute("data-band", "4.0x–6.0x warm band");
    expect(dot).toHaveAttribute("aria-label", "warm: 4.0x to 6.0x band");
  });

  it("a figure in another unit than its band draws no dot", () => {
    const data = withBands(build(["a"], [fact("a", NET, "9.00", "%")]), {});
    draw(data, ["issuer", `fact:${NET}`]);
    expect(dotsIn(cellOf("Issuer A", "Net lev"))).toHaveLength(0);
  });
});

describe("K1-3: G-7, C-D5-1, S6-Q28 and S6-Q29: a change is its own column, drawn as the kit's badge", () => {
  // The brief's Northbridge row: net 2.25x with -0.75x; cover 4.00x with +0.80x; 01 G-4 "rose from
  // 3.20x to 4.00x"; cash 100 -> 120 US$m (Coverage.panel.test.tsx:926: +20.0%).
  const northbridge = () =>
    build(
      ["a"],
      [
        fact("a", NET, "3.00", "x", "FY2023", null),
        fact("a", NET, "2.25", "x"),
        fact("a", COVER, "3.20", "x", "FY2023", null),
        fact("a", COVER, "4.00", "x"),
        fact("a", CASH, "100", "US$m", "FY2023", null),
        fact("a", CASH, "120", "US$m"),
        fact("a", REVENUE, "100", "US$m", "FY2023", null),
        fact("a", REVENUE, "120", "US$m"),
      ],
    );
  const IDS = ["issuer", `delta:${NET}`, `delta:${COVER}`, `delta:${CASH}`, `delta:${REVENUE}`];

  // heading, img name (deltaBadgeProps.ts:14-22), data-tone, arrow, visible text (U+2013 dash form).
  const rows: [string, string, string, "up" | "down", string][] = [
    ["Δ Net lev YoY", "fell 0.75x year on year, better", "better", "down", "–0.75x YoY"],
    ["Δ Int cover YoY", "rose 0.80x year on year, better", "better", "up", "+0.80x YoY"],
    // Cash has no ruled direction (direction.ts:16-33): no tone.
    ["Δ cash YoY", "rose 20.0% year on year", "none", "up", "+20.0% YoY"],
    // C-D5-2: revenue maps to the tone() key "revenue" (higher is better), so a rise is "better";
    // the name is deltaBadgeProps.ts:14-22 (lead "rose ", words, WORD.better ", better").
    ["Δ revenue YoY", "rose 20.0% year on year, better", "better", "up", "+20.0% YoY"],
  ];

  it.each(rows)("%s draws one badge", (heading, name, tone, arrow, text) => {
    draw(northbridge(), IDS);
    const cell = cellOf("Issuer A", heading);
    const badges = within(cell).getAllByRole("img");
    expect(badges).toHaveLength(1);
    const [badge] = badges;
    expect(badge).toHaveAccessibleName(name);
    expect(badge).toHaveAttribute("data-tone", tone);
    expect(badge?.querySelector(`[data-arrow="${arrow}"]`)).not.toBeNull();
    expect(badge?.querySelectorAll("[data-arrow]")).toHaveLength(1);
    expect(badge?.textContent).toBe(text);
    // The computed mark: a `sup` reading `c`.
    expect(within(cell).getByText(/^c$/, { selector: "sup" })).toBeTruthy();
    // No filled glyph of R16.
    expect(cell.textContent).not.toMatch(/[▲▼●]/);
  });

  it("each cell says how it was computed, in words (form of Coverage.panel.test.tsx:912)", () => {
    draw(northbridge(), IDS);
    const cell = cellOf("Issuer A", "Δ Net lev YoY");
    expect(cell.textContent).toContain("computed from FY24 2.25x and FY23 3.00x");
    expect(cell.querySelector("[title]")?.getAttribute("title")).toContain(
      "computed from FY24 2.25x and FY23 3.00x",
    );
  });

  it("S6-Q29: the figure's own cell holds the figure and nothing of the change", () => {
    draw(northbridge(), ["issuer", `fact:${NET}`, `delta:${NET}`]);
    const figure = cellOf("Issuer A", "Net lev");
    expect(figure.textContent).toContain("2.25x");
    expect(within(figure).queryAllByRole("img")).toHaveLength(0);
    expect(figure.textContent).not.toContain("YoY");
    expect(figure.textContent).not.toContain("0.75x");
  });

  it("a change of nothing is flat and draws no arrow", () => {
    draw(build(["a"], [fact("a", NET, "3.00", "x", "FY2023", null), fact("a", NET, "3.00", "x")]), [
      "issuer",
      `delta:${NET}`,
    ]);
    const [badge] = within(cellOf("Issuer A", "Δ Net lev YoY")).getAllByRole("img");
    expect(badge).toHaveAttribute("data-tone", "flat");
    expect(badge?.querySelector("[data-arrow]")).toBeNull();
  });

  it("a rise in net leverage is worse (tone() through the net_leverage key)", () => {
    draw(build(["a"], [fact("a", NET, "2.00", "x", "FY2023", null), fact("a", NET, "3.00", "x")]), [
      "issuer",
      `delta:${NET}`,
    ]);
    const [badge] = within(cellOf("Issuer A", "Δ Net lev YoY")).getAllByRole("img");
    expect(badge).toHaveAttribute("data-tone", "worse");
    expect(badge).toHaveAccessibleName("rose 1.00x year on year, worse");
    expect(badge?.textContent).toBe("+1.00x YoY");
  });

  it("a fall in interest cover is worse (tone() through the interestCover key)", () => {
    draw(
      build(["a"], [fact("a", COVER, "4.00", "x", "FY2023", null), fact("a", COVER, "3.00", "x")]),
      ["issuer", `delta:${COVER}`],
    );
    const [badge] = within(cellOf("Issuer A", "Δ Int cover YoY")).getAllByRole("img");
    expect(badge).toHaveAttribute("data-tone", "worse");
    expect(badge).toHaveAccessibleName("fell 1.00x year on year, worse");
    expect(badge?.textContent).toBe("–1.00x YoY");
  });

  it("net leverage -0.50 to -1.00 is `none`: tone() reads a negative multiple as no verdict (signal.ts:157-162)", () => {
    draw(
      build(["a"], [fact("a", NET, "-0.50", "x", "FY2023", null), fact("a", NET, "-1.00", "x")]),
      ["issuer", `fact:${NET}`, `delta:${NET}`],
    );
    const [badge] = within(cellOf("Issuer A", "Δ Net lev YoY")).getAllByRole("img");
    expect(badge).toHaveAttribute("data-tone", "none");
    expect(badge?.querySelector('[data-arrow="down"]')).not.toBeNull();
    expect(badge?.textContent).toBe("–0.50x YoY");
    expect(badge).toHaveAccessibleName("fell 0.50x year on year");
  });

  it("S6-Q28: a negative figure in the grid is in parentheses; the badge keeps the dash form", () => {
    // displayNumber "grid" context (displayNumber.ts:29-31): "(0.40x)".
    draw(build(["a"], [fact("a", NET, "-0.40", "x")]), ["issuer", `fact:${NET}`]);
    const cell = cellOf("Issuer A", "Net lev");
    expect(cell.textContent).toContain("(0.40x)");
    expect(cell.textContent).not.toContain("–0.40x");
  });

  it("with no earlier figure the cell reads a dash and holds no badge", () => {
    draw(build(["a"], [fact("a", NET, "2.25", "x")]), ["issuer", `delta:${NET}`]);
    const cell = cellOf("Issuer A", "Δ Net lev YoY");
    expect(cell.textContent).toContain("–");
    expect(within(cell).queryAllByRole("img")).toHaveLength(0);
    expect(cell.querySelector("sup")).toBeNull();
  });

  // S6-C1b (phase-c-plan.md 6.1, K1-3 new cases). Northbridge's gross leverage 3.75 -> 2.80
  // (proof/handoffs/CP-1.md:190, :208); secured leverage is a stated gap in both years (:192, :210).
  describe("the credit columns: Total lev and Secured lev", () => {
    const gross = () =>
      build(["a"], [fact("a", GROSS, "3.75", "x", "FY2023", null), fact("a", GROSS, "2.80", "x")], {
        extraFields: CREDIT_FIELDS,
      });

    it("gross 3.75 -> 2.80: one badge, down, better, named in words, and the figure cell reads 2.80x alone", () => {
      draw(gross(), ["issuer", `fact:${GROSS}`, `delta:${GROSS}`]);
      const cell = cellOf("Issuer A", "Δ Total lev YoY");
      const badges = within(cell).getAllByRole("img");
      expect(badges).toHaveLength(1);
      const [badge] = badges;
      expect(badge).toHaveAccessibleName("fell 0.95x year on year, better");
      expect(badge).toHaveAttribute("data-tone", "better");
      expect(badge?.querySelector('[data-arrow="down"]')).not.toBeNull();
      expect(badge?.textContent).toBe("–0.95x YoY");
      // S6-Q29: the figure's own cell holds the figure and nothing of the change.
      const figure = cellOf("Issuer A", "Total lev");
      expect(figure.textContent).toBe("2.80x");
      expect(within(figure).queryAllByRole("img")).toHaveLength(0);
    });

    it("secured 2.00 -> 1.50 (hand-written): `–0.50x YoY`, tone none (C-D5-1: no row in the direction table)", () => {
      const data = build(
        ["a"],
        [fact("a", SECURED, "2.00", "x", "FY2023", null), fact("a", SECURED, "1.50", "x")],
        { extraFields: CREDIT_FIELDS },
      );
      draw(data, ["issuer", `fact:${SECURED}`, `delta:${SECURED}`]);
      const [badge] = within(cellOf("Issuer A", "Δ Secured lev YoY")).getAllByRole("img");
      expect(badge).toHaveAttribute("data-tone", "none");
      expect(badge?.querySelector('[data-arrow="down"]')).not.toBeNull();
      expect(badge?.textContent).toBe("–0.50x YoY");
      expect(badge).toHaveAccessibleName("fell 0.50x year on year");
      expect(cellOf("Issuer A", "Secured lev").textContent).toBe("1.50x");
    });

    it("secured as a stated gap in both years: Secured lev is a dash carrying the reason, the change cell a dash with no img", () => {
      const data = build(["a"], [gapFact("a", "FY2023", null), gapFact("a")], {
        extraFields: CREDIT_FIELDS,
      });
      draw(data, ["issuer", `fact:${SECURED}`, `delta:${SECURED}`]);
      const figure = cellOf("Issuer A", "Secured lev");
      expect(figure.textContent.startsWith("–")).toBe(true);
      expect(figure.textContent).toContain(GAP_REASON);
      expect(figure.querySelector(`[title="${GAP_REASON}"]`)).not.toBeNull();
      expect(figure.textContent).not.toMatch(/\d/);
      expect(within(figure).queryAllByRole("img")).toHaveLength(0);
      const change = cellOf("Issuer A", "Δ Secured lev YoY");
      expect(change.textContent).toBe("–");
      expect(within(change).queryAllByRole("img")).toHaveLength(0);
    });
  });

  it("draws no never-drawn word and no temperature word", () => {
    const { container } = draw(northbridge(), IDS);
    expect(container.textContent).not.toMatch(NEVER);
    expect(container.textContent).not.toMatch(TEMPERATURE_WORD);
  });
});

describe("K1-4: kept from R16, a hollow mark against the group median", () => {
  it("net 4.00, 5.00, 6.00 draw ▽, ○, △ (Coverage.critique.test.tsx:55-66)", () => {
    draw(
      build(
        ["a", "b", "c"],
        [fact("a", NET, "4.00", "x"), fact("b", NET, "5.00", "x"), fact("c", NET, "6.00", "x")],
      ),
      ["issuer", `fact:${NET}`],
    );
    const marks = (name: string) =>
      [...cellOf(name, "Net lev").querySelectorAll(".cs-cov-position [aria-hidden]")].map(
        (node) => node.textContent,
      );
    expect(marks("Issuer A")).toEqual(["▽"]);
    expect(marks("Issuer B")).toEqual(["○"]);
    expect(marks("Issuer C")).toEqual(["△"]);
  });
});

describe("K1-5: T5-L2, a liquidity gap is a dash and a source control with its reason", () => {
  // Facts as Coverage.page.test.tsx:437-439: a cash 300 + undrawn 450 US$m; b undrawn only;
  // c cash 300 GBPm + undrawn 450 US$m.
  const data = () =>
    build(
      ["a", "b", "c"],
      [
        fact("a", CASH, "300", "US$m"),
        fact("a", UNDRAWN, "450", "US$m"),
        fact("b", UNDRAWN, "450", "US$m"),
        fact("c", CASH, "300", "GBPm"),
        fact("c", UNDRAWN, "450", "US$m"),
      ],
    );
  const IDS = ["issuer", LIQUIDITY];

  it("A has a figure: $750m, no source control", () => {
    draw(data(), IDS);
    const cell = cellOf("Issuer A", "Liquidity");
    expect(cell.textContent).toContain("$750m");
    expect(cell.querySelector("[data-trace-state]")).toBeNull();
  });

  it.each([["Issuer B"], ["Issuer C"]])("%s has none: a dash and one gap button", (name) => {
    draw(data(), IDS);
    const cell = cellOf(name, "Liquidity");
    expect(cell.textContent).toContain("–");
    expect(cell.textContent).not.toContain("$");
    const buttons = within(cell).getAllByRole("button");
    expect(buttons).toHaveLength(1);
    expect(buttons[0]).toHaveAttribute("data-trace-state", "gap");
    // TraceControl.tsx:128-131: "Sources · 1 gap"
    expect(buttons[0]).toHaveAccessibleName("Sources · 1 gap");
  });

  it("pressing B's opens the dialog of its reason, in the panel's own sentence (SidePanel.tsx:56, :59, :94)", async () => {
    draw(data(), IDS);
    fireEvent.click(
      within(cellOf("Issuer B", "Liquidity")).getByRole("button", { name: "Sources · 1 gap" }),
    );
    const dialog = await screen.findByRole("dialog", { name: "Sources for Issuer B · Liquidity" });
    expect(dialog).toHaveTextContent("No figure in this period group.");
  });

  it("draws no never-drawn word", () => {
    const { container } = draw(data(), IDS);
    expect(container.textContent).not.toMatch(NEVER);
  });
});
