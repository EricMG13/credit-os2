// jsdom draws no CSS, so these read the rules in the style sheet (the real-browser probes measure the
// result). Expected rules are written by hand from the R16 critique rulings.
import { readFileSync } from "node:fs";
import path from "node:path";

const css = readFileSync(
  path.join(import.meta.dirname, "../../../styles/clean-sheet-coverage.css"),
  "utf8",
);

/** The declarations of every rule whose selector list contains `selector`, joined. */
function rules(selector: string): string {
  const found: string[] = [];
  const bare = css.replace(/\/\*[\s\S]*?\*\//gu, "");
  for (const match of bare.matchAll(/([^{}]+)\{([^{}]*)\}/gu)) {
    // S6-Q38 / B5 S-H1: split on top-level commas only (not those inside parentheses), so a selector
    // such as `:is(tr, td, th)` stays one item and parses.
    const list = (match[1] ?? "")
      .split(/,(?![^(]*\))/u)
      .map((item) => item.trim().replace(/\s+/gu, " "));
    if (list.includes(selector)) found.push(match[2] ?? "");
  }
  return found.join(";");
}

// §1.9.8: the kit pins the first column (GridView.answerKey K1-1/M3 asserts `sticky left-0` on the first
// heading and each row's first cell), so there are no `.cs-cov-name` pinned rules to test. "No scroll
// padding" stays (R16-43).
describe("R16-17: the Issuer column is sticky", () => {
  it("the scroll box has no scroll padding (R16-43: Chromium applies it to the pinned cells too)", () => {
    expect(rules(".cs-cov-table-wrap")).not.toMatch(/scroll-padding/u);
  });
});

describe("R16-24: figures, dates and agencies do not wrap", () => {
  it("cells do not wrap; only the issuer name may", () => {
    expect(rules(".cs-cov-table tbody td")).toMatch(/white-space:\s*nowrap/u);
    // The kit pins the first column (§1.9.8), so no rule is written for the issuer name's cell.
  });
});

describe("R16-21 / L10: lines and dots", () => {
  it("only the computed fitted line is dashed; the trend line is solid", () => {
    expect(rules(".cs-cov-fit")).toMatch(/stroke-dasharray/u);
    expect(rules(".cs-cov-trend")).toMatch(/stroke:/u);
    expect(rules(".cs-cov-trend")).not.toMatch(/stroke-dasharray/u);
  });

  it("a dot that is not a control has no pointer cursor", () => {
    expect(rules(".cs-cov-dot")).not.toMatch(/cursor:\s*pointer/u);
  });
});

// R16-31 (the pinned Issuer header's stacking) deleted: rule replaced by §1.9.8 (the kit pins the column).
// R16-32 (the side column's sticky offset) deleted: rule retired by G-24 (the panel is a card, not a column).

describe("R16-39 / R16-43: the scroll box is viewport-bounded so the header holds", () => {
  it("the box's max-height loses the top bar twice and a gap", () => {
    expect(rules(".cs-cov-table-wrap")).toMatch(
      /max-height:\s*calc\(100vh - 2 \* var\(--cs-topbar-h\) - 16px\)/u,
    );
  });

  // R16-39's drawer line deleted: rule retired by G-24 (no drawer).

  it("R16-44 (S6-Q38): grid rows and cells keep a scroll margin that clears the top bar and sticky header", () => {
    // GridView renders `div.cs-cov-table-wrap > DataTable`, whose table has no `.cs-cov-table`.
    expect(rules(".cs-cov-table-wrap tbody :is(tr, td, th)")).toMatch(
      /scroll-margin-top:\s*calc\(var\(--cs-topbar-h\) \+ var\(--cs-row-h\)\)/u,
    );
  });
});

describe("U3b: Trend, grid and rail CSS", () => {
  it("A4.3: the text-only trend card does not stretch to its row", () => {
    expect(rules(".cs-cov-multiples > li:has(dl)")).toMatch(/align-self:\s*start/u);
  });

  it("A4.4: the grid box shades a cut-off edge with a local and a scroll gradient", () => {
    const body = rules(".cs-cov-table-wrap");
    expect(body).toMatch(/background-attachment:\s*local,\s*local,\s*scroll,\s*scroll/u);
    expect(body).toMatch(/linear-gradient/u);
    expect(body).not.toMatch(/#[0-9a-f]{3,8}\b/iu);
  });

  // A4.9 (the left rail) and M1 (a rail select) deleted: rule retired by G-24 (no rail; filters are chips).
  it("L2: an end label carries a card-coloured halo so a line under it stays legible", () => {
    const body = rules(".cs-cov-tick-end");
    expect(body).toMatch(/paint-order:\s*stroke/u);
    expect(body).toMatch(/stroke:\s*var\(--cs-surface\)/u);
    expect(body).toMatch(/stroke-width:\s*3px/u);
    expect(body).toMatch(/stroke-linejoin:\s*round/u);
    expect(body).not.toMatch(/#[0-9a-f]{3,8}\b/iu);
  });

  it("D10.c: the search input's placeholder uses the tertiary text colour", () => {
    expect(css).toMatch(/\.cs-cov-search input,[^{]*\{[^}]*placeholder:text-text-tertiary/u);
  });
});

describe("S6-B7 H2: the Trend multiples fit a narrow card", () => {
  it("each column is at most the card's width, so a 1024 px card does not clip", () => {
    expect(rules(".cs-cov-multiples")).toContain(
      "grid-template-columns: repeat(auto-fill, minmax(min(300px, 100%), 1fr))",
    );
  });
});

describe("S6-B7 M2: a field's select never outgrows a narrow side card", () => {
  it("the field may shrink and its select is at most the field's width", () => {
    // Pinned rail at 1024 px leaves a 206 px side-card body; the select's own width (223 px) made the card's
    // unnamed content scroller scroll sideways (check-render "scroll box not focusable or not named").
    expect(rules(".cs-cov-field")).toMatch(/min-w-0|min-width:\s*0/u);
    expect(rules(".cs-cov-field select")).toMatch(/max-width:\s*100%/u);
  });
});
