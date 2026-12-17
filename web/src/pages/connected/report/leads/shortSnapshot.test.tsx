// Synthetic, built from the module contract (src/deploy_vii/methods/cpl10.md, the Key figures table
// `Measure | Value | Period | Source`; src/deploy_vii/bindings/cpl10.py); not a real handoff —
// unproven on a real run. CP-L10 has never run on a real case.
import { cleanup, fireEvent, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { entry, section, table } from "../overview/rows.fixture";
import { sectionsOf } from "./markdown.fixture";
import { renderSnapshotPage, SNAPSHOT_SHA } from "./shortSnapshot.fixture";
import { readChangeScreen, readKeyFigures } from "./shortSnapshotData";
import { ShortSnapshotLead } from "./shortSnapshot";
import { regionNamed } from "../regionQueries";

afterEach(cleanup);

const HEAD = ["Measure", "Value", "Period", "Source"];
const SOURCE = "Canonical data foundation (CP-1)";
const FIGURES = [
  ["Total leverage", "6.1x", "FY2024", SOURCE],
  ["Total leverage", "5.6x", "FY2023", SOURCE],
  ["Net leverage", "5.0x", "FY2024", SOURCE],
  ["Interest coverage", "2.30x", "FY2024", SOURCE],
  ["Liquidity", "USD 1,200m", "FY2024", SOURCE],
  ["Liquidity", "USD 1,050m", "FY2023", SOURCE],
  ["Revenue", "Not supplied: not stated in the filing", "FY2024", SOURCE],
  ["Cash", "0", "FY2024", SOURCE],
  ["Gross debt", "USD 9,000m", "FY2024", SOURCE],
];

function snapshot(figures: string[][] | null = FIGURES, extra: unknown[] = []) {
  return entry(
    "CP-L10",
    [],
    [
      { heading: "Findings", level: 2, line: 3, blocks: [] },
      ...(figures ? [section("Key figures", 10, table(11, HEAD, figures))] : []),
      ...(extra as never[]),
    ],
  );
}

const screenOf = (headers: string[], rows: string[][]) =>
  section("Change screen", 40, table(41, headers, rows));

function figuresOf(rows: string[][]) {
  const read = readKeyFigures(snapshot(rows));
  if (read.state !== "ready") throw new Error(read.reason);
  return read.figures;
}

describe("shortSnapshotData: one rule for a change", () => {
  it("prints the exact change for FY2023 to FY2024 on one unit, with the owner's tone word", () => {
    const [leverage, , , liquidity] = figuresOf(FIGURES);
    expect(leverage).toMatchObject({
      current: { text: "6.1x", period: "FY2024" },
      prior: { text: "5.6x", period: "FY2023" },
      change: { text: "0.5", size: "0.5x", sign: 1, tone: "worse" },
      marks: { prior: 5.6, current: 6.1 },
    });
    expect(liquidity?.change).toMatchObject({ text: "150", size: "USD 150m", tone: "better" });
  });

  it("prints no change between a quarter and a year, a year and an LTM end, or two years apart", () => {
    const figures = figuresOf([
      ["Revenue", "1920", "Q1 2024", SOURCE],
      ["Revenue", "7940", "FY2025", SOURCE],
      ["Net leverage", "4.88x", "FY2024", SOURCE],
      ["Net leverage", "5.10x", "LTM Mar-2025", SOURCE],
      ["Gross debt", "100", "FY2022", SOURCE],
      ["Gross debt", "130", "FY2024", SOURCE],
    ]);
    // Six figures, each with its own period, none paired and none with a change or a tone word.
    expect(figures.map((item) => [item.measure, item.current.period])).toEqual([
      ["Revenue", "Q1 2024"],
      ["Revenue", "FY2025"],
      ["Net leverage", "FY2024"],
      ["Net leverage", "LTM Mar-2025"],
      ["Gross debt", "FY2022"],
      ["Gross debt", "FY2024"],
    ]);
    for (const item of figures) {
      expect(item.prior).toBeNull();
      expect(item.change).toBeNull();
    }
  });

  it("pairs the same quarter or LTM end a year apart, and not different units", () => {
    const figures = figuresOf([
      ["Revenue", "1800", "Q1 2024", SOURCE],
      ["Revenue", "1920", "Q1 2025", SOURCE],
      ["Net leverage", "4.88x", "LTM Mar-2024", SOURCE],
      ["Net leverage", "5.10x", "LTM Mar-2025", SOURCE],
      ["Cash", "10", "FY2023", SOURCE],
      ["Cash", "12x", "FY2024", SOURCE],
    ]);
    expect(figures[0]?.change).toMatchObject({ text: "120", size: "120" });
    expect(figures[1]?.change).toMatchObject({ text: "0.22", size: "0.22x" });
    // Cash: paired as periods a year apart, but "10" and "12x" are not one unit: no change.
    expect(figures[2]).toMatchObject({ prior: { text: "10" }, change: null });
  });

  it("draws no change for a figure not stated, and reads a stated zero as a value with no change", () => {
    const figures = figuresOf([
      ["Cash", "Not supplied: not stated", "FY2024", SOURCE],
      ["Cash", "10", "FY2023", SOURCE],
      ["Debt", "0", "FY2024", SOURCE],
      ["Debt", "0", "FY2023", SOURCE],
    ]);
    expect(figures[0]).toMatchObject({ prior: { text: "10" }, change: null });
    expect(figures[1]).toMatchObject({
      current: { kind: "value", text: "0" },
      change: { sign: 0 },
    });
  });

  it("says the true condition, without naming any column, when the table is absent, repeated or empty", () => {
    const gap = readKeyFigures(snapshot(null));
    expect(gap.state === "gap" && gap.reason).toBe("This page could not read the key figures.");
    const twice = readKeyFigures(
      snapshot(FIGURES, [section("Key figures again", 30, table(31, HEAD, FIGURES))]),
    );
    expect(twice.state === "gap" && twice.reason).toContain("more than once");
    const empty = readKeyFigures(snapshot([]));
    for (const result of [gap, twice, empty])
      expect(JSON.stringify(result)).not.toMatch(/Measure|Value|Period|Source|column|handoff/);
  });

  it("reads a change screen only from Topic, Prior and Current, and strips an inline [E3] marker", () => {
    expect(readChangeScreen(snapshot())).toBeNull();
    const ok = readChangeScreen(
      snapshot(FIGURES, [
        screenOf(
          ["Topic", "Prior", "Current", "Direction", "Change"],
          [
            [
              "Liquidity",
              "1,050",
              "1,200",
              "Up",
              "Liquidity rose [E3] and stayed there [E12, E14].",
            ],
          ],
        ),
      ]),
    );
    expect(ok).toMatchObject({
      state: "ready",
      items: [
        {
          topic: "Liquidity",
          prior: "1,050",
          current: "1,200",
          direction: "Up",
          text: "Liquidity rose and stayed there.",
        },
      ],
    });
    const odd = readChangeScreen(
      snapshot(FIGURES, [section("Screen", 40, table(41, ["Topic", "Notes"], [["A", "b"]]))]),
    );
    expect(odd).toMatchObject({ state: "gap" });
    const none = readChangeScreen(
      snapshot(FIGURES, [
        section("Screen", 40, table(41, ["Topic", "Prior", "Current"], [["A", "1", "2"]])),
      ]),
    );
    expect(none).toMatchObject({ state: "ready", items: [{ direction: null, text: null }] });
  });
});

describe("shortSnapshotData: accounting negatives", () => {
  it("reads (3.3x) as -3.3 with its x: the change is -0.4x with no better or worse word, the marks sit at -2.9 and -3.3", () => {
    const [cover] = figuresOf([
      ["Interest cover", "(2.9x)", "FY2023", SOURCE],
      ["Interest cover", "(3.3x)", "FY2024", SOURCE],
    ]);
    expect(cover).toMatchObject({
      current: { text: "(3.3x)", period: "FY2024" },
      prior: { text: "(2.9x)", period: "FY2023" },
      change: { text: "-0.4", size: "0.4x", sign: -1, tone: "none" },
      marks: { prior: -2.9, current: -3.3, suffix: "x" },
    });
  });

  it("gives a multiple no better or worse word when either figure is negative; a zero endpoint is judged", () => {
    // C-D5-2 (c)
    const tones = (rows: string[][]) => figuresOf(rows)[0]?.change?.tone;
    const pair = (name: string, a: string, b: string) => [
      [name, a, "FY2023", SOURCE],
      [name, b, "FY2024", SOURCE],
    ];
    expect(tones(pair("Interest cover", "(2.9x)", "(3.3x)"))).toBe("none");
    expect(tones(pair("Total leverage", "4.88x", "(0.5x)"))).toBe("none");
    expect(tones(pair("Net leverage", "(0.5x)", "4.88x"))).toBe("none");
    expect(tones(pair("Total leverage", "0.0x", "0.5x"))).toBe("worse"); // C-D5-2 (c): zero endpoint judged
    expect(tones(pair("Interest cover", "2.9x", "3.3x"))).toBe("better");
    // A measure that is not a multiple keeps its own rule: free cash flow across zero is still read.
    expect(tones(pair("Free cash flow", "(1,158)", "(1,160)"))).toBe("worse");
  });

  it("reads (1,158) to (1,160) as a change of -2, worse for free cash flow", () => {
    const [fcf] = figuresOf([
      ["Free cash flow", "(1,158)", "FY2023", SOURCE],
      ["Free cash flow", "(1,160)", "FY2024", SOURCE],
    ]);
    expect(fcf).toMatchObject({
      current: { text: "(1,160)" },
      prior: { text: "(1,158)" },
      change: { text: "-2", size: "2", sign: -1, tone: "worse" },
      marks: { prior: -1158, current: -1160 },
    });
  });

  // Spec 1.2 changeText: a percentage changes in bps, a multiple in x; "pp" only where a module
  // wrote one and it is quoted.
  it("prints a percent measure's change in bps, a multiple or money in its own unit", () => {
    const [margin, bracket, money] = figuresOf([
      ["Operating margin", "18.4%", "FY2023", SOURCE],
      ["Operating margin", "17.2%", "FY2024", SOURCE],
      ["Net margin", "(2.9%)", "FY2023", SOURCE],
      ["Net margin", "(3.3%)", "FY2024", SOURCE],
      ["Liquidity", "USD 1,050m", "FY2023", SOURCE],
      ["Liquidity", "USD 1,200m", "FY2024", SOURCE],
    ]);
    expect(margin?.change).toMatchObject({
      text: "-1.2",
      growth: { inline: "–120bps YoY", grid: "(120bps) YoY" },
      sign: -1,
    });
    expect(bracket?.change).toMatchObject({ growth: { inline: "–40bps YoY" }, sign: -1 });
    expect(money?.change).toMatchObject({ size: "USD 150m", tone: "better" });
  });

  // Spec 1.2 changeText: `51.6% → 52.6%` is drawn `+100bps YoY`; a table has parentheses (A-1).
  it("writes the percent change in bps in the strip and the table view, never as a bare %", () => {
    renderSnapshotPage(
      snapshot([
        ["Operating margin", "18.4%", "FY2023", SOURCE],
        ["Operating margin", "17.2%", "FY2024", SOURCE],
      ]),
    );
    const margin = cell("Operating margin, FY24");
    expect(margin?.querySelector('[data-part="change"]')).toHaveTextContent(/^–120bps YoY$/);
    // G-7: the ruler is gone; the change is a badge whose name says the same in words
    expect(margin?.querySelector('[data-part="change"] [role=img]')).toHaveAccessibleName(
      "fell 120bps year on year",
    );
    fireEvent.click(
      within(regionNamed("Key figures")).getByRole("button", {
        // G-6
        name: "Table",
      }),
    );
    expect(document.body.textContent).toContain("(120bps) YoY");
    expect(document.body.textContent).not.toMatch(/[−–]1\.2%|percentage points/);
  });

  it("keeps the positive control: 2.9x to 3.3x is +0.4x, better", () => {
    const [cover] = figuresOf([
      ["Interest cover", "2.9x", "FY2023", SOURCE],
      ["Interest cover", "3.3x", "FY2024", SOURCE],
    ]);
    expect(cover?.change).toMatchObject({ text: "0.4", size: "0.4x", sign: 1, tone: "better" });
  });

  it("reads the suffix variants (3.3)x and (3.3%) the same way, and gives an unknown measure a direction only", () => {
    const [x, pct, other] = figuresOf([
      ["Interest cover", "(2.9)x", "FY2023", SOURCE],
      ["Interest cover", "(3.3)x", "FY2024", SOURCE],
      ["Net margin", "(2.9%)", "FY2023", SOURCE],
      ["Net margin", "(3.3%)", "FY2024", SOURCE],
      ["Other measure", "(5)", "FY2023", SOURCE],
      ["Other measure", "(9)", "FY2024", SOURCE],
    ]);
    expect(x).toMatchObject({
      change: { text: "-0.4", size: "0.4x", sign: -1, tone: "none" },
      marks: { prior: -2.9, current: -3.3, suffix: "x" },
      current: { text: "(3.3)x" },
    });
    expect(pct).toMatchObject({
      // Spec 1.2 changeText: a percentage changes in bps.
      change: { text: "-0.4", growth: { inline: "–40bps YoY" }, sign: -1, tone: "none" },
      marks: { suffix: "%" },
      current: { text: "(3.3%)" },
    });
    expect(other?.change).toMatchObject({ text: "-4", sign: -1, tone: "none" });
  });

  it("draws the ruler without brackets in its ticks, the change as -0.40x with no word, the figures as written", () => {
    renderSnapshotPage(
      snapshot([
        ["Interest cover", "(2.9x)", "FY2023", SOURCE],
        ["Interest cover", "(3.3x)", "FY2024", SOURCE],
        ["Free cash flow", "(1,158)", "FY2023", SOURCE],
        ["Free cash flow", "(1,160)", "FY2024", SOURCE],
      ]),
    );
    const cover = document.querySelector('li[data-figure="Interest cover, FY24"]');
    expect(cover).toHaveTextContent("(3.30x)");
    // Spec 1.2 changeText: a multiple changes at two places with its period word (`+0.26x YoY`).
    expect(cover?.querySelector('[data-part="change"]')).toHaveTextContent(/^–0\.40x YoY$/);
    expect(cover).toHaveTextContent("from (2.90x) in FY23");
    expect(cover?.querySelector("polygon, circle, polyline")).toBeNull(); // G-7: no ruler
    // C-P3 notation holds for any tick still drawn; G-7 removed the ruler, so none is required
    // (C-S3-8).
    const ticks = [...(cover?.querySelectorAll("svg[role=img] text") ?? [])].map(
      (t) => t.textContent,
    );
    for (const tick of ticks) expect(tick).not.toMatch(/[()]/); // C-P3
    expect(ticks.every((tick) => /^–/.test(tick))).toBe(true); // C-P3
    const fcf = document.querySelector('li[data-figure="Free cash flow, FY24"]');
    expect(fcf?.querySelector('[data-part="change"]')).toHaveTextContent(/^−2$/); // G-7: the word is the badge's name
    expect(fcf?.querySelector('[data-part="change"] [role=img]')).toHaveAccessibleName(
      "fell 2, worse",
    );
    expect(fcf).toHaveTextContent("(1,160)");
  });
});

const cell = (label: string) => document.querySelector(`li[data-figure="${label}"]`);

describe("no source reference in what is drawn", () => {
  it("screens a gap value, its reason and a change-screen cell that name a source", () => {
    const cited = "Not supplied: not in TDG_10-K.htm page 45";
    const read = readKeyFigures(snapshot([["Revenue", cited, "FY2024", SOURCE]]));
    if (read.state !== "ready") throw new Error(read.reason);
    expect(JSON.stringify(read)).not.toMatch(/TDG|10-K|page 45/);
    renderSnapshotPage(
      snapshot(
        [["Revenue", cited, "FY2024", SOURCE]],
        [screenOf(["Topic", "Prior", "Current"], [["Cash", "see C07 in T4.4", "1"]])],
      ),
    );
    fireEvent.click(
      within(regionNamed("Key figures")).getByRole("button", {
        // G-6
        name: "Table",
      }),
    );
    expect(document.body.textContent).not.toMatch(/TDG|10-K|page 45|C07|T4\.4/);
    expect(regionNamed("Change screen")).toHaveTextContent(
      // G-6
      "Detail is in Evidence.",
    );
  });
});

describe("ShortSnapshotLead", () => {
  it("draws every figure, nothing hidden behind a count, prior to current where a year apart", () => {
    renderSnapshotPage(snapshot());
    const tile = regionNamed("Key figures"); // G-6
    // Nine rows, two of them pairs: seven figures, all drawn.
    expect(tile.querySelectorAll("li[data-figure]")).toHaveLength(7);
    expect(within(tile).queryByText(/more figures? (is|are)/)).toBeNull();
    const leverage = cell("Total leverage, FY24");
    expect(leverage).toHaveTextContent("6.10x");
    // Spec 1.2 changeText: `6.27x → 6.53x` is drawn `+0.26x YoY`.
    expect(leverage?.querySelector('[data-part="change"]')).toHaveTextContent(/^\+0\.50x YoY$/); // G-7
    const badge = leverage?.querySelector('[data-part="change"] [role=img]');
    expect(badge).toHaveAccessibleName("rose 0.50x year on year, worse");
    expect(badge).toHaveAttribute("data-tone", "worse");
    expect(leverage).toHaveTextContent("from 5.60x in FY23");
    // Reason (spec 1.2): a money change is drawn as growth, 150 on 1,050 = 14.2857...% = +14.3%, YoY; the amount stays in the pane.
    expect(cell("Liquidity, FY24")?.querySelector('[data-part="change"]')).toHaveTextContent(
      /^\+14\.3% YoY$/, // G-7
    );
    expect(
      cell("Liquidity, FY24")?.querySelector('[data-part="change"] [role=img]'),
    ).toHaveAccessibleName("rose 14.3% year on year, better"); // G-7, C-S3-5
    expect(within(tile).getByRole("heading", { level: 3 })).toHaveTextContent(/^Key figures$/);
  });

  it("draws a pair as prior then current with one change badge, no ruler and no sparkline (G-7)", () => {
    renderSnapshotPage(snapshot());
    const leverage = cell("Total leverage, FY24");
    expect(leverage?.querySelectorAll("polyline, polygon, circle")).toHaveLength(0);
    expect(leverage?.querySelectorAll("[data-part=change] [role=img]")).toHaveLength(1);
  });

  it("puts every figure's value on its own line, in the same row of its band, however long its label", () => {
    renderSnapshotPage(
      snapshot([
        ["Interest coverage", "2.30x", "FY2024", SOURCE],
        ["Cash", "1", "FY2024", SOURCE],
        ["Net debt", "Not supplied: not stated", "FY2024", SOURCE],
      ]),
    );
    for (const item of document.querySelectorAll("li[data-figure]")) {
      // Three rows in a fixed order: label, value, change line; the subgrid aligns the bands. // G-7
      expect(item.children).toHaveLength(3);
      expect(item.className).toContain("grid-rows-subgrid");
      expect(item.children[0]?.tagName).toBe("P");
      expect(item.children[1]?.tagName).toBe("DIV");
    }
    expect(cell("Interest coverage, FY24")?.children[1]).toHaveTextContent("2.30x");
  });

  it("a single-period figure shows its period and no prior, no ruler and no change", () => {
    renderSnapshotPage(snapshot());
    const net = cell("Net leverage, FY24");
    expect(net).toHaveTextContent("5.00x");
    expect(net).not.toHaveTextContent("from");
    expect(net?.querySelector("svg[role=img]")).toBeNull();
  });

  it("moves both written missing causes to their row drawers and preserves zero", () => {
    renderSnapshotPage(
      snapshot([
        ["Revenue", "Not supplied: not stated in the filing", "FY2024", SOURCE],
        ["Debt", "Not supplied: source dash", "FY2024", SOURCE],
        ["Cash", "0", "FY2024", SOURCE],
      ]),
    );
    const revenue = screen.getByRole("button", { name: "Show sources for Revenue, FY24" });
    expect(cell("Revenue, FY24")).toHaveTextContent("Value not available");
    fireEvent.click(revenue);
    expect(screen.getByRole("dialog")).toHaveTextContent("Not supplied: not stated in the filing");
    fireEvent.keyDown(screen.getByRole("dialog"), { key: "Escape" });
    fireEvent.click(screen.getByRole("button", { name: "Show sources for Debt, FY24" }));
    expect(screen.getByRole("dialog")).toHaveTextContent("Not supplied: source dash");
    expect(cell("Cash, FY24")).toHaveTextContent("0");
    expect(cell("Cash, FY24")).not.toHaveTextContent("Value not available");
  });

  it("puts no better or worse word on a measure the owner's table does not know, or where no change is printed", () => {
    renderSnapshotPage(
      snapshot([
        ["Cash", "5", "FY2024", SOURCE],
        ["Cash", "9", "FY2023", SOURCE],
        ["Net leverage", "5.10x", "LTM Mar-2025", SOURCE],
        ["Net leverage", "4.88x", "FY2024", SOURCE],
      ]),
    );
    const cash = cell("Cash, FY24");
    expect(cash?.querySelector('[data-part="change"]')).toHaveTextContent("−4");
    expect(cash?.querySelector("[data-part=change] [role=img]")).toHaveAttribute(
      "data-tone",
      "none",
    ); // G-7
    expect(cash).not.toHaveTextContent(/better|worse/);
    expect(cell("Net leverage, LTM Mar-25")).not.toHaveTextContent(/better|worse/);
    expect(cell("Net leverage, FY24")).not.toHaveTextContent(/better|worse/);
    expect(cell("Net leverage, FY24")?.querySelector('[data-part="change"]')).toBeNull();
  });

  it("gives a value one trace in each view without exposing source references on the page", () => {
    renderSnapshotPage(snapshot());
    expect(
      screen.getAllByRole("button", { name: "Show sources for Total leverage, FY24" }),
    ).toHaveLength(1);
    fireEvent.click(
      within(regionNamed("Key figures")).getByRole("button", {
        // G-6
        name: "Table",
      }),
    );
    expect(screen.getByRole("table")).toBeVisible();
    expect(document.body.textContent).not.toMatch(/Canonical data foundation|CP-1|CP-L10/);
  });

  it("draws no key figures card when there is no key figures table", () => {
    renderSnapshotPage(snapshot(null));
    // G-6: the slot read nothing; the header's source icon counts it.
    expect(screen.queryByRole("region", { name: "Key figures" })).toBeNull(); // G-6
    expect(screen.queryByRole("img")).toBeNull();
  });

  it("draws one figure from a one-row table", () => {
    renderSnapshotPage(snapshot([["Cash", "5", "FY2024", SOURCE]]));
    const tile = regionNamed("Key figures"); // G-6
    expect(tile.querySelectorAll("li[data-figure]")).toHaveLength(1);
  });

  it("lists the change screen with a direction word only where the table states one, markers stripped", () => {
    renderSnapshotPage(
      snapshot(FIGURES, [
        screenOf(
          ["Topic", "Prior", "Current", "Direction", "Change"],
          [
            ["Liquidity", "1,050", "1,200", "Up", "Liquidity rose [E3]."],
            ["Maturities", "2026", "2027", "", ""],
          ],
        ),
      ]),
    );
    const tile = regionNamed("Change screen"); // G-6
    const items = within(tile).getAllByRole("listitem");
    expect(items).toHaveLength(2);
    expect(items[0]).toHaveTextContent("1,050");
    expect(items[0]).toHaveTextContent("Up");
    expect(items[0]).toHaveTextContent("Liquidity rose.");
    expect(tile.textContent).not.toMatch(/\[E\d+\]/);
    expect(items[1]).toHaveTextContent("2026");
    expect(items[1]).not.toHaveTextContent(/Up|Down/);
  });

  it("shows a distinct gap for a malformed change screen and keeps an absent change slot", () => {
    const { unmount } = renderSnapshotPage(
      snapshot(FIGURES, [section("Screen", 40, table(41, ["Topic", "Notes"], [["A", "b"]]))]),
    );
    const change = within(regionNamed("Change screen")); // G-6
    fireEvent.click(change.getByRole("button", { name: /sources.*gap/i }));
    expect(screen.getByRole("dialog")).toHaveTextContent("could not read the change screen");
    unmount();
    renderSnapshotPage(snapshot());
    // G-6: an absent change screen draws no card.
    expect(screen.queryByRole("region", { name: "Change screen" })).toBeNull(); // G-6
  });

  it("draws no slot card for a blocked module and no blocked figures", () => {
    const blocked = entry(
      "CP-L10",
      [],
      [
        { heading: "Findings", level: 2, line: 3, blocks: [] },
        {
          heading: "Bottom line",
          level: 3,
          line: 4,
          blocks: [
            {
              type: "text",
              line: 5,
              end: 5,
              text: "Not assessable: the financial foundation states no figure.",
            },
          ],
        },
      ],
    );
    renderSnapshotPage(blocked);
    // G-6: a blocked module's slots read nothing, so no card is drawn.
    for (const name of ["Key figures", "Change screen", "Findings"])
      expect(screen.queryByRole("region", { name })).toBeNull(); // G-6
  });

  it("says nothing derived, never names the module in a kicker, and draws none of the typed figures", () => {
    renderSnapshotPage(snapshot());
    expect(document.body.textContent).not.toMatch(/derived|the module|from the handoff/i);
    expect(ShortSnapshotLead.draws).toEqual([]);
  });

  it("never doubles a full stop in a reason, a label or the change screen text", () => {
    renderSnapshotPage(
      snapshot(
        [
          ["Revenue", "Not supplied: not stated.", "FY2024", SOURCE],
          ["Cash", "5", "FY2023", SOURCE],
          ["Cash", "9", "FY2024", SOURCE],
        ],
        [screenOf(["Topic", "Prior", "Current", "Change"], [["Cash", "5", "9", "Cash rose."]])],
      ),
    );
    expect(document.body.textContent).not.toContain("..");
    for (const el of document.querySelectorAll("[aria-label]"))
      expect(el.getAttribute("aria-label"), el.getAttribute("aria-label") ?? "").not.toContain(
        "..",
      );
  });
});

describe("ordinary Short snapshot through Modules with synthetic handoffs", () => {
  const extra = sectionsOf(
    "\n".repeat(60) +
      `## Findings
### Bottom line
Synthetic fixture only. No issuer conclusion is made.

### Key findings
The synthetic figures test leverage and liquidity.

### Contrary evidence and what would change the view
A real handoff with sourced values would be required.

### Limitations
Invented figures supply no issuer evidence.

### Supplemental note
This additional passage belongs in Records.
`,
  ).slice(1);

  it.each([
    ["positive", FIGURES],
    ["missing", null],
  ] as const)("keeps the same slots and written passages in the %s fixture", (_scope, figures) => {
    const handoff = snapshot(figures);
    handoff.sections.splice(1, 0, ...extra);
    renderSnapshotPage(handoff);

    expect(
      within(screen.getByRole("list", { name: "On this page" }))
        .getAllByRole("button")
        .map((button) => button.textContent.trim()),
    ).toEqual(
      figures
        ? ["Bottom line", "Key findings", "Counter-case", "Key figures", "Commentary", "Records"]
        : ["Bottom line", "Key findings", "Counter-case", "Commentary", "Records"],
    );
    expect(document.getElementById("module-slot-findings")).toBeNull();
    expect(ShortSnapshotLead.slots?.some(({ id }) => id === "findings")).toBe(false);
    expect(screen.getByText("Synthetic fixture only.")).toBeVisible();
    expect(screen.getByText("No issuer conclusion is made.")).toBeVisible();
    const findings = within(regionNamed("Findings")); // G-6
    // O-20: Key findings (lead-less) is drawn in full, so it has no summary to open.
    expect(findings.queryByText("Key findings", { selector: "summary" })).toBeNull();
    expect(findings.getByText("The synthetic figures test leverage and liquidity.")).toBeVisible();
    // C-S2-I (O-20 extended): a lead-less Contrary evidence paragraph is drawn in full.
    expect(
      findings.queryByText("Contrary evidence and what would change the view", {
        selector: "summary",
      }),
    ).toBeNull();
    expect(
      findings.getByText("A real handoff with sourced values would be required."),
    ).toBeVisible();
    const commentary = within(regionNamed("Analytical commentary"));
    expect(commentary.getByText("Supplemental note")).toBeVisible();
    expect(commentary.getByText("This additional passage belongs in Records.")).toBeVisible();
  });

  it("keeps downstream-only tables out of the snapshot", () => {
    renderSnapshotPage(
      snapshot(FIGURES, [
        {
          heading: "Next module",
          level: 2,
          line: 60,
          blocks: [
            table(61, HEAD, [["Unpublished leverage", "99x", "FY2024", SOURCE]]),
            table(67, ["Topic", "Prior", "Current"], [["Unpublished change", "1", "2"]]),
          ],
        },
      ]),
    );
    expect(cell("Total leverage, FY24")).toHaveTextContent("6.10x");
    expect(screen.queryByRole("region", { name: "Change screen" })).toBeNull(); // G-6
    expect(document.body).not.toHaveTextContent(/Unpublished leverage|Unpublished change/);
  });

  it("opens each raw prior and current value against its exact row from Figure and Table", () => {
    renderSnapshotPage(snapshot());
    const figures = within(regionNamed("Key figures")); // G-6
    expect(cell("Total leverage, FY24")).toHaveTextContent("6.10x");
    expect(cell("Total leverage, FY24")).toHaveTextContent("from 5.60x in FY23");
    expect(cell("Interest coverage, FY24")).toHaveTextContent("2.30x");
    expect(cell("Liquidity, FY24")).toHaveTextContent("$1,200m");
    expect(cell("Liquidity, FY24")).toHaveTextContent("from $1,050m in FY23");
    expect(cell("Cash, FY24")).toHaveTextContent("0");

    for (const view of ["Figure", "Table"]) {
      fireEvent.click(figures.getByRole("button", { name: view }));
      for (const [label, period, value, line] of [
        ["Total leverage, FY24", "FY2024", "6.1x", 13],
        ["Total leverage, FY23", "FY2023", "5.6x", 14],
        ["Interest coverage, FY24", "FY2024", "2.30x", 16],
        ["Liquidity, FY24", "FY2024", "USD 1,200m", 17],
        ["Liquidity, FY23", "FY2023", "USD 1,050m", 18],
        ["Cash, FY24", "FY2024", "0", 20],
      ] as const) {
        fireEvent.click(figures.getByRole("button", { name: `Show sources for ${label}` }));
        const drawer = screen.getByRole("dialog");
        expect(within(drawer).getByText(period)).toBeVisible();
        expect(within(drawer).getByText(value)).toBeVisible();
        expect(drawer).toHaveTextContent("Canonical data foundation");
        expect(within(drawer).getByRole("link", { name: "Open in Evidence" })).toHaveAttribute(
          "href",
          `/report/run#evidence/run%2FCP-L10~${SNAPSHOT_SHA}-${String(line)}`,
        );
        fireEvent.keyDown(drawer, { key: "Escape" });
      }
    }
  });
});

// Spec 1.2 changeText, by hand: 6.53 - 6.27 = 0.26x; 48.022670 - 47.805619 = 0.217051 points,
// 21.7051 bps, half-up 22bps. The difference is exact decimal arithmetic.
describe("spec 1.2 non-money changes", () => {
  it("draws a multiple's change in x and a margin's in bps", () => {
    const [leverage, margin] = figuresOf([
      ["Total leverage", "6.27x", "FY2023", SOURCE],
      ["Total leverage", "6.53x", "FY2024", SOURCE],
      ["EBITDA margin", "47.805619%", "FY2023", SOURCE],
      ["EBITDA margin", "48.022670%", "FY2024", SOURCE],
    ]);
    expect(leverage?.change?.growth?.inline).toBe("+0.26x YoY");
    expect(margin?.change?.growth?.inline).toBe("+22bps YoY");
  });
});

describe("U16-15 legacy Short credit snapshot key figures", () => {
  it.each(["custom", "short_snapshot"])(
    "U16-15 gives the key-figure strip a full-width card, not a narrow metric cell (%s)",
    (pathway) => {
      renderSnapshotPage(snapshot(), pathway);
      const strip = within(regionNamed("Key figures")).getByRole("list", { name: "Key figures" });
      const spans: string[] = [];
      for (let node: Element | null = strip; node; node = node.parentElement) {
        const own = node.className;
        if (typeof own === "string" && /col-span-/u.test(own)) spans.push(own);
      }
      expect(spans.length).toBeGreaterThan(0);
      for (const own of spans) expect(own).toMatch(/(^|\s)col-span-12(\s|$)/u);
    },
  );

  it("U16-15 keeps the YoY reference, periods, amounts and sources of each figure", () => {
    renderSnapshotPage(snapshot());
    const leverage = cell("Total leverage, FY24");
    expect(leverage).toHaveTextContent("6.10x");
    expect(leverage?.querySelector('[data-part="change"]')).toHaveTextContent(/^\+0\.50x YoY$/);
    expect(leverage).toHaveTextContent("from 5.60x in FY23");
    expect(cell("Liquidity, FY24")).toHaveTextContent("$1,200m");
    expect(cell("Liquidity, FY24")).toHaveTextContent("from $1,050m in FY23");
    fireEvent.click(screen.getByRole("button", { name: "Show sources for Total leverage, FY24" }));
    expect(within(screen.getByRole("dialog")).getByRole("link", { name: "Open in Evidence" })).toHaveAttribute(
      "href",
      expect.stringContaining(SNAPSHOT_SHA),
    );
  });
});
