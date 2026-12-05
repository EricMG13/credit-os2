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
import { allColumns, groupOf, LIQUIDITY, rowsOf, type Column, type Reply } from "./model";
import type { Coverage, Fact } from "../coverageData";
import {
  build,
  CASH,
  CORTAAR_RV,
  fact,
  instrument,
  NET,
  READ_AT,
  REVENUE,
  RV_HEADERS,
  sectorEntry,
  UNDRAWN,
  type RvSector,
  type RvTab,
} from "./replyFixture";

// replyFixture.ts:5 (not exported)
const COVER = "cp-1/coverage-data/interest-cover";
// S6-C5b (phase-c-plan.md 6.2): K1-1 re-keyed again to the fifteen defaults of 3.5 ("re-keyed at
// C6"); new K1-6 (the RV-book cells, with the stale items answered by C3-Q6); K-CUR items 5-9.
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

// The fifteen defaults, in order: phase-c-plan.md 3.5 ("Defaults, in order (G-24, C-O18, C-O30, S6-Q29)")
// with the eight credit ids of 3.1. Written out here so the key does not read the list it keys.
const DEFAULT_IDS = [
  "issuer",
  "rv:bics",
  "rating",
  "mkt:dm",
  "rv:delta-1m",
  "mkt:yield",
  `fact:${NET}`,
  `delta:${NET}`,
  `fact:${GROSS}`,
  `delta:${GROSS}`,
  `fact:${SECURED}`,
  `delta:${SECURED}`,
  `fact:${COVER}`,
  `delta:${COVER}`,
  "news",
];
/** Coverage.tsx:163-166 drops a default column whose field the reply does not carry: so does the key. */
const defaultsOf = (data: Reply): string[] => {
  const present = new Set(allColumns(data).map((column) => column.id));
  return DEFAULT_IDS.filter((id) => present.has(id));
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

  // Re-keyed again at C6 (phase-c-plan.md 3.5, 6.2): the fifteen defaults; a default whose field the
  // reply does not carry is dropped (fact 3), so build()'s six fields draw eleven.
  it("re-keyed at C6: with the six fields, eleven default headings in order, and the sort on Issuer", () => {
    draw(data(), defaultsOf(data()), { sort: { field: "issuer", dir: "asc" } });
    expect(headings()).toEqual([
      "Issuer",
      "L1/L2",
      "Composite rating",
      "3Y DM",
      "Δ 1M",
      "YTM",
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

  it("re-keyed at C6: with gross and secured leverage in the reply, the fifteen headings of 3.5 in order", () => {
    const withCredit = build(
      ["a", "b", "c", "d"],
      [fact("a", NET, "2.25", "x"), fact("a", GROSS, "2.80", "x"), fact("a", SECURED, "1.50", "x")],
      { extraFields: CREDIT_FIELDS },
    );
    draw(withCredit, defaultsOf(withCredit));
    expect(headings()).toEqual([
      "Issuer",
      "L1/L2",
      "Composite rating",
      "3Y DM",
      "Δ 1M",
      "YTM",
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
      expect(figure.textContent).toBe(`–${GAP_REASON}`);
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
    const cell = cellOf("Issuer A", "Liquidity (cash + undrawn)");
    expect(cell.textContent).toContain("$750m");
    expect(cell.querySelector("[data-trace-state]")).toBeNull();
  });

  it.each([["Issuer B"], ["Issuer C"]])("%s has none: a dash and one gap button", (name) => {
    draw(data(), IDS);
    const cell = cellOf(name, "Liquidity (cash + undrawn)");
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
      within(cellOf("Issuer B", "Liquidity (cash + undrawn)")).getByRole("button", {
        name: "Sources · 1 gap",
      }),
    );
    const dialog = await screen.findByRole("dialog", {
      name: "Sources for Issuer B · Liquidity (cash + undrawn)",
    });
    expect(dialog).toHaveTextContent("No figure in this period group.");
  });

  it("draws no never-drawn word", () => {
    const { container } = draw(data(), IDS);
    expect(container.textContent).not.toMatch(NEVER);
  });
});

// ---------------------------------------------------------------------------------------------
// K1-6 (S6-C5b; phase-c-plan.md 6.2, 3.3-3.5, C3-Q6, L3). The RV-book cells of the grid.
// ---------------------------------------------------------------------------------------------
const STALE_TITLE = "Last good read of the RV book"; // phase-c-plan.md 3.8 rule 2
const marksIn = (root: Element) => [...root.querySelectorAll(`[title="${STALE_TITLE}"]`)];
/** A cell's own words: the visually hidden text (`.sr-only`) and any stale mark taken out. */
function wordsOf(cell: Element): string {
  const copy = cell.cloneNode(true) as Element;
  copy.querySelectorAll(`.sr-only, [title="${STALE_TITLE}"]`).forEach((node) => {
    node.remove();
  });
  return copy.textContent;
}
const NOT_SUPPLIED = "Not supplied in the RV book."; // phase-c-plan.md 3.5 (L3)
const BOOK_TAB = (stale: boolean): RvTab => ({
  tab: "book",
  readAt: READ_AT,
  stale,
  headers: RV_HEADERS,
  sector: { l1: "Communications", l2: "Telecommunications" },
});
// Cortaar's DM and Mid YTM as the reply sends them: tests/fixtures/market-data/telecoms.csv:8 (418, 7.8);
// phase-c-plan.md fact 25 (`dm` {text, unit "bps"}, `yield` {text, unit "%"}).
const cortaar = (issuer: string, over: Parameters<typeof instrument>[2] = {}) =>
  instrument(issuer, 1, {
    rv: CORTAAR_RV,
    dm: { text: "418", unit: "bps" },
    yield: { text: "7.8", unit: "%" },
    size: { text: "5225", unit: "$Mn" },
    ...over,
  });

describe("K1-6: L1/L2 and the RV-book cells (3.5)", () => {
  const sectors = (): Record<string, RvSector> => ({
    // a: a mapped tab's sector (the fixture default); b: Unclassified, held (its rows are on an unmapped tab);
    // c: Unclassified, not held (reason "no RV book row"); d has no `sectors` entry at all.
    a: sectorEntry(),
    b: sectorEntry({ l1: "Unclassified", l2: null, l3: "Cable", source: "none" }),
    c: sectorEntry({
      l1: "Unclassified",
      l2: null,
      source: "none",
      reason: "no RV book row",
      tab: null,
    }),
  });
  const drawn = () =>
    build(["a", "b", "c", "d"], [], {
      rv: { sectors: sectors(), matched: ["a", "b"] },
      sectors: { a: "Aerospace", b: "Aerospace", c: "Aerospace", d: "Aerospace" },
    });

  it("the L1/L2 column is one fact per cell: 'L1 · L2', 'Unclassified', 'Sector not known'", () => {
    draw(drawn(), ["issuer", "rv:bics"]);
    expect(cellOf("Issuer A", "L1/L2").textContent).toBe("Communications · Telecommunications");
    expect(cellOf("Issuer B", "L1/L2").textContent).toBe("Unclassified");
    expect(cellOf("Issuer C", "L1/L2").textContent).toBe("Unclassified");
    // d: the desk is read and has no entry for d: "not known" for d alone (3.3, last rule).
    expect(cellOf("Issuer D", "L1/L2").textContent).toBe("Sector not known");
  });

  it("with the desk not known, every issuer reads 'Sector not known' (3.3 deskState: readAt null)", () => {
    draw(build(["a", "b"], [], { rv: { readAt: null } }), ["issuer", "rv:bics"]);
    for (const name of ["Issuer A", "Issuer B"]) {
      expect(cellOf(name, "L1/L2").textContent).toBe("Sector not known");
    }
  });

  it("with the store unreadable (market null, marketError set), every issuer reads 'Sector not known' (C3-Q4)", () => {
    const base = build(["a", "b"], []);
    draw({ ...base, market: null, marketError: "market data unavailable" }, ["issuer", "rv:bics"]);
    for (const name of ["Issuer A", "Issuer B"]) {
      expect(cellOf(name, "L1/L2").textContent).toBe("Sector not known");
    }
  });

  it("L3: the book's sub-sector where held; 'Run sector: <sector>' where not held (3.5, 3.4)", () => {
    draw(drawn(), ["issuer", "rv:l3"]);
    expect(cellOf("Issuer B", "L3").textContent).toBe("Cable");
    expect(cellOf("Issuer C", "L3").textContent).toBe("Run sector: Aerospace");
  });

  describe("a missing token (L3, C-D3-3)", () => {
    const withCortaar = () =>
      build(["a"], [], {
        instruments: [cortaar("a")],
        rv: { sectors: { a: sectorEntry() } },
      });

    it("Cortaar's Δ 1M, written #N/A N/A, is a dash with the reason and never zero", () => {
      const { container } = draw(withCortaar(), ["issuer", "rv:delta-1m"]);
      const cell = cellOf("Issuer A", "Δ 1M");
      expect(cell.textContent).toContain("–");
      expect(cell.textContent).not.toMatch(/\d/);
      const buttons = within(cell).getAllByRole("button");
      expect(buttons).toHaveLength(1);
      expect(buttons[0]).toHaveAccessibleName("Sources · 1 gap");
      expect(container.textContent).not.toContain("#N/A");
      expect(document.body.textContent).not.toContain("#N/A");
    });

    it("pressing it opens the reason, and the token is still in no part of the document", async () => {
      draw(withCortaar(), ["issuer", "rv:delta-1m"]);
      fireEvent.click(
        within(cellOf("Issuer A", "Δ 1M")).getByRole("button", { name: "Sources · 1 gap" }),
      );
      // The subject of the K1-5 pattern: `<issuer name> · <column heading>`.
      const dialog = await screen.findByRole("dialog", { name: "Sources for Issuer A · Δ 1M" });
      expect(dialog).toHaveTextContent(NOT_SUPPLIED);
      expect(document.body.textContent).not.toContain("#N/A");
    });
  });

  describe("supplied tokens (3.5 token rules)", () => {
    const withCortaar = () =>
      build(["a"], [], {
        instruments: [cortaar("a")],
        rv: { sectors: { a: sectorEntry() } },
      });
    const IDS = ["issuer", "mkt:dm", "mkt:yield", "rv:delta-1w", "rv:maturity", "rv:rating"];

    it("Cortaar's 3Y DM reads 418bps and its YTM 7.8%", () => {
      draw(withCortaar(), IDS);
      // The DM cell also carries its hidden reason (one instrument is no group of three): the words are the figure.
      expect(wordsOf(cellOf("Issuer A", "3Y DM"))).toBe("418bps");
      expect(cellOf("Issuer A", "YTM").textContent).toBe("7.8%");
    });

    it("a negative number token is in parentheses (S6-Q28), a date is '15 Nov 2030', a text as written", () => {
      draw(withCortaar(), IDS);
      // Δ1W "-0.0625": displayNumber keeps four places, grid context parenthesises (displayNumber.ts:29-31).
      expect(cellOf("Issuer A", "Δ 1W").textContent).toBe("(0.0625)");
      // Maturity "2030-11-15" through dateText (model.ts:294-303).
      expect(cellOf("Issuer A", "Maturity").textContent).toBe("15 Nov 2030");
      // Ratings "B2 / B" as the book wrote it (telecoms.csv:8).
      expect(cellOf("Issuer A", "Index rtg").textContent).toBe("B2 / B");
    });

    it("a supplied zero is a number, not a gap", () => {
      draw(withCortaar(), ["issuer", "rv:delta-1d"]);
      const cell = cellOf("Issuer A", "Δ 1D");
      expect(cell.textContent).toBe("0");
      expect(within(cell).queryAllByRole("button")).toHaveLength(0);
    });
  });

  describe("the OpenFIGI control (3.5, PC-Q12)", () => {
    const withFigi = (figi: NonNullable<ReturnType<typeof instrument>["figi"]> | null) =>
      build(["a"], [], {
        instruments: [cortaar("a", { figi })],
        rv: { sectors: { a: sectorEntry() } },
      });
    const dmButtons = () => within(cellOf("Issuer A", "3Y DM")).queryAllByRole("button");

    it("one flag: one button named by H2's pattern, a limitation, described by the issuer's name", () => {
      draw(withFigi({ flags: ["name differs"], failure: null }), ["issuer", "mkt:dm"]);
      const buttons = dmButtons();
      expect(buttons).toHaveLength(1);
      expect(buttons[0]).toHaveAccessibleName("Sources · 1 limitation");
      expect(buttons[0]).toHaveAttribute("data-trace-state", "limitation");
      expect(buttons[0]?.getAttribute("aria-description")).toBe("Issuer A");
    });

    it("the count is the number of flags: two flags read '2 limitations'; a failure beside one flag adds no count", () => {
      const { unmount } = draw(withFigi({ flags: ["not found", "two issuers"], failure: null }), [
        "issuer",
        "mkt:dm",
      ]);
      expect(dmButtons()[0]).toHaveAccessibleName("Sources · 2 limitations");
      unmount();
      draw(withFigi({ flags: ["name differs"], failure: "timed out" }), ["issuer", "mkt:dm"]);
      expect(dmButtons()[0]).toHaveAccessibleName("Sources · 1 limitation");
    });

    it("it opens the drawer on 'OpenFIGI check' with the flag as written", async () => {
      draw(withFigi({ flags: ["name differs"], failure: null }), ["issuer", "mkt:dm"]);
      fireEvent.click(dmButtons()[0] as HTMLElement);
      const dialog = await screen.findByRole("dialog");
      expect(dialog).toHaveTextContent("OpenFIGI check");
      expect(dialog).toHaveTextContent("name differs");
    });

    it("the flag is never drawn in the cell, and the figure and control share the cell's one line", () => {
      draw(withFigi({ flags: ["name differs"], failure: null }), ["issuer", "mkt:dm"]);
      const cell = cellOf("Issuer A", "3Y DM");
      expect(wordsOf(cell)).toBe("418bps");
      expect(cell.textContent).not.toContain("name differs");
      // One nowrap wrapper holds both (GridView.tsx tableColumns `cell`), and no line break is drawn.
      const line = cell.querySelector("span.whitespace-nowrap");
      expect(line?.contains(within(cell).getByRole("button"))).toBe(true);
      expect(cell.querySelector("br")).toBeNull();
    });

    it.each([
      ["figi null (not checked)", null],
      ["no flag, no failure", { flags: [], failure: null }],
      ["no flag, a failure (the admin's to see)", { flags: [], failure: "timed out" }],
    ])("(pin: passes today) %s: no control", (_label, figi) => {
      draw(withFigi(figi), ["issuer", "mkt:dm"]);
      expect(dmButtons()).toHaveLength(0);
    });
  });

  // C3-Q6 (controller ruling): file stale -> one mark on the strip, one per card, one caption per
  // figure, and none beside a grid value; only a tab kept -> one mark per affected grid row,
  // beside its L1/L2 cell.
  describe("stale (C3-Q6)", () => {
    const IDS = ["issuer", "rv:bics", "mkt:dm", "mkt:yield", "rv:delta-1w"];
    const kept = () =>
      build(["a", "b", "c"], [], {
        instruments: [cortaar("a", { tab: "book" }), cortaar("b", { tab: "fresh" })],
        rv: {
          // a's sector came from the kept tab "book"; b's from the fresh tab; c's has no one tab (tab null).
          sectors: {
            a: sectorEntry({ tab: "book" }),
            b: sectorEntry({ tab: "fresh" }),
            c: sectorEntry({ tab: null }),
          },
          tabs: [BOOK_TAB(true), { ...BOOK_TAB(false), tab: "fresh" }],
        },
      });

    it("only a tab kept: the affected row carries exactly one mark, beside its L1/L2 cell", () => {
      draw(kept(), IDS);
      const row = rowOf("Issuer A");
      expect(marksIn(row)).toHaveLength(1);
      expect(cellOf("Issuer A", "L1/L2").contains(marksIn(row)[0] as Element)).toBe(true);
      expect(wordsOf(cellOf("Issuer A", "L1/L2"))).toBe("Communications · Telecommunications");
      expect(cellOf("Issuer A", "L1/L2").textContent).toContain("stale");
      // its values are still drawn, unmarked
      expect(wordsOf(cellOf("Issuer A", "3Y DM"))).toBe("418bps");
      expect(cellOf("Issuer A", "YTM").textContent).toBe("7.8%");
    });

    it("only a tab kept: a fresh tab's row, and a row whose sector names no one tab, carry none", () => {
      draw(kept(), IDS);
      expect(marksIn(rowOf("Issuer B"))).toHaveLength(0);
      expect(marksIn(rowOf("Issuer C"))).toHaveLength(0);
      expect(rowOf("Issuer B").textContent).not.toContain("stale");
    });

    it("the file stale (a failed read keeps the last good values): no mark beside any grid value, every value drawn", () => {
      const base = kept();
      if (!base.market) throw new Error("no market");
      const stale: Reply = {
        ...base,
        market: {
          ...base.market,
          stale: true,
          lastError: "the workbook could not be read",
          tabs: base.market.tabs.map((tab) => ({ ...tab, stale: true })),
        },
      };
      const { container } = draw(stale, IDS);
      expect(marksIn(container)).toHaveLength(0);
      expect(container.textContent).not.toContain("stale");
      expect(cellOf("Issuer A", "L1/L2").textContent).toBe("Communications · Telecommunications");
      expect(wordsOf(cellOf("Issuer A", "3Y DM"))).toBe("418bps");
      expect(cellOf("Issuer B", "YTM").textContent).toBe("7.8%");
      // The words of the failure are the admin's, never drawn here (3.8 rule 2; 3.2 lastError row).
      expect(container.textContent).not.toContain("could not be read");
    });
  });
});

// ---------------------------------------------------------------------------------------------
// K-CUR items 5-9 (S6-C5b; phase-c-plan.md 3.10 and 6.2). Worked by hand from the points below.
// ---------------------------------------------------------------------------------------------
describe("K-CUR 5-9: the market group in the grid", () => {
  // phase-c-plan.md 3.10 point 3's words (proposed, O-19; confirmed by the lead at C3-Q2).
  const NO_CURRENCY =
    "The RV book states no currency for this instrument, so it joins no market group.";
  const NO_GROUP = "No market group of three to compare with."; // model.ts dmReason today
  // Every point: seniority "1L", tenor "3 to 5 years", bucket "B" (the fixture instrument's defaults), dm in bps.
  const dm = (text: string) => ({ text, unit: "bps" });
  const keys = ["a", "b", "c", "d"];
  const dmDrawn = (
    currencies: (string | null)[],
    values: string[] = ["400", "410", "430", "500"],
  ) =>
    build(keys, [], {
      instruments: keys.map((key, at) =>
        instrument(key, 1, { currency: currencies[at] ?? null, dm: dm(values[at] ?? "") }),
      ),
    });
  const positions = (cell: HTMLElement) => [...cell.querySelectorAll(".cs-cov-position")];
  const reasonOf = (cell: HTMLElement) => cell.querySelector("[title]")?.getAttribute("title");

  it("5. (fails first on d's reason) c: 430bps and the mark over three USD; d (null currency): its own 500bps, no mark, the reason", () => {
    draw(dmDrawn(["USD", "USD", "USD", null]), ["issuer", "mkt:dm"]);
    const c = cellOf("Issuer C", "3Y DM");
    expect(wordsOf(c)).toBe("430bps△"); // the hollow mark above the median (GridView.tsx:44, 170)
    const [mark] = positions(c);
    expect(positions(c)).toHaveLength(1);
    // median of 400, 410, 430 is 410; c is +20; N is 3, not 4 (3.10 point 5).
    expect(mark?.getAttribute("title")).toBe("+20bps vs median of 3 (1L · 3–5y · B), computed");
    expect(mark?.textContent).toContain("+20bps vs median of 3 (1L · 3–5y · B), computed");
    const d = cellOf("Issuer D", "3Y DM");
    expect(wordsOf(d)).toBe("500bps");
    expect(positions(d)).toHaveLength(0);
    expect(d.textContent).not.toMatch(/[△▽○]/);
    expect(reasonOf(d)).toBe(NO_CURRENCY);
    expect(d.querySelector(".sr-only")?.textContent).toBe(NO_CURRENCY);
    expect(d.textContent).not.toContain(NO_GROUP);
  });

  it("6. (fails first) the landed desk: currency null on every instrument, no cell holds a mark, each its own figure and the reason", () => {
    draw(dmDrawn([null, null, null, null]), ["issuer", "mkt:dm"]);
    const expected: [string, string][] = [
      ["Issuer A", "400bps"],
      ["Issuer B", "410bps"],
      ["Issuer C", "430bps"],
      ["Issuer D", "500bps"],
    ];
    for (const [name, figure] of expected) {
      const cell = cellOf(name, "3Y DM");
      expect(positions(cell)).toHaveLength(0);
      expect(wordsOf(cell)).toBe(figure);
      expect(reasonOf(cell)).toBe(NO_CURRENCY);
      expect(cell.textContent).not.toContain(NO_GROUP);
    }
  });

  it("7. the same with currency '' on every instrument", () => {
    draw(dmDrawn(["", "", "", ""]), ["issuer", "mkt:dm"]);
    for (const [name, figure] of [
      ["Issuer A", "400bps"],
      ["Issuer B", "410bps"],
      ["Issuer C", "430bps"],
      ["Issuer D", "500bps"],
    ] as const) {
      const cell = cellOf(name, "3Y DM");
      expect(positions(cell)).toHaveLength(0);
      expect(wordsOf(cell)).toBe(figure);
      expect(reasonOf(cell)).toBe(NO_CURRENCY);
    }
  });

  it("8. (pin: passes today) order of reasons: no currency and no DM reads the no-DM reason, not the currency one (3.10 point 4)", () => {
    const data = build(["a"], [], {
      instruments: [instrument("a", 1, { currency: null, dm: { missing: true, unit: "bps" } })],
    });
    draw(data, ["issuer", "mkt:dm"]);
    const cell = cellOf("Issuer A", "3Y DM");
    const reason = reasonOf(cell);
    // The wording of dmReason's no-DM sentence follows G-21 ("The RV book gives no DM ..."); the key
    // fixes what it is not and its subject, not the rename.
    expect(reason).toMatch(/gives no DM for this instrument\.$/);
    expect(reason).not.toBe(NO_CURRENCY);
    expect(cell.textContent).not.toContain(NO_GROUP);
    expect(positions(cell)).toHaveLength(0);
  });

  describe("9. Size", () => {
    const sized = (currency: string | null, size: { text: string; unit?: string }) =>
      build(["a"], [], { instruments: [instrument("a", 1, { currency, size })] });
    const IDS = ["issuer", "mkt:size"];

    it("(pin: passes today) {5225, $Mn} with no currency: the figure and the header's unit, no currency and never 'null'", () => {
      draw(sized(null, { text: "5225", unit: "$Mn" }), IDS);
      // displayNumber("5225", "$Mn", "grid"): "$Mn" is no money unit (moneyNotation.ts:1), no precision rule,
      // so the written places (0) are kept, grouped, and the unit follows after a space (displayNumber.ts:23-30, 54).
      const cell = screen.getAllByRole("row")[1]?.children[1];
      expect(cell?.textContent).toBe("5,225 $Mn");
      expect(cell?.textContent).not.toContain("null");
    });

    it("(pin) {500} with USD: the currency is named as today", () => {
      draw(sized("USD", { text: "500" }), IDS);
      expect(screen.getAllByRole("row")[1]?.children[1]?.textContent).toBe("500 USD");
    });

    it("(pin: passes today) {500} with no currency: the figure alone", () => {
      draw(sized(null, { text: "500" }), IDS);
      expect(screen.getAllByRole("row")[1]?.children[1]?.textContent).toBe("500");
    });
  });
});
