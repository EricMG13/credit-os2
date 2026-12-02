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
    const list = (match[1] ?? "").split(",").map((item) => item.trim().replace(/\s+/gu, " "));
    if (list.includes(selector)) found.push(match[2] ?? "");
  }
  return found.join(";");
}

/** A rule's z-index, written as a declaration or as a Tailwind `z-N` utility in an @apply. */
function zIndex(selector: string): number | null {
  const body = rules(selector);
  const found = /z-index:\s*(\d+)/u.exec(body) ?? /(?:^|\s)z-(\d+)(?:\s|;|$)/u.exec(body);
  return found?.[1] === undefined ? null : Number(found[1]);
}

describe("R16-17: the Issuer column is sticky", () => {
  it("pins th and td at the left edge above scrolled cells, on a surface background", () => {
    for (const selector of [".cs-cov-table thead th.cs-cov-name", ".cs-cov-table tbody td.cs-cov-name"]) {
      const body = rules(selector);
      expect(body).toMatch(/position:\s*sticky/u);
      expect(body).toMatch(/left:\s*0/u);
      expect(body).toMatch(/z-index/u);
      expect(body).toMatch(/background/u);
    }
  });

  it("the scroll box has no scroll padding (R16-43: Chromium applies it to the pinned cells too)", () => {
    expect(rules(".cs-cov-table-wrap")).not.toMatch(/scroll-padding/u);
  });
});

describe("R16-24: figures, dates and agencies do not wrap", () => {
  it("cells do not wrap; only the issuer name may", () => {
    expect(rules(".cs-cov-table tbody td")).toMatch(/white-space:\s*nowrap/u);
    expect(rules(".cs-cov-table tbody td.cs-cov-name")).toMatch(/white-space:\s*normal/u);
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

describe("R16-31: the pinned Issuer header stacks between the other headers and the Columns list", () => {
  // Hand key (ruling: "above the other sticky headers and below the Columns list and popovers", e.g. 11).
  it("is above the other sticky headers (10) and below the chooser's list", () => {
    const pinned = zIndex(".cs-cov-table thead th.cs-cov-name");
    const others = zIndex(".cs-cov-table thead th");
    const list = zIndex(".cs-cov-chooser ul");
    expect(others).toBe(10);
    expect(list).toBe(20);
    expect(pinned).not.toBeNull();
    expect(pinned).toBeGreaterThan(10);
    expect(pinned).toBeLessThan(20);
  });
});

describe("R16-32: the side column sticks below the app top bar", () => {
  it("starts 16px below the bar and loses the bar and both gaps from its height", () => {
    const body = rules(".cs-cov-panel");
    expect(body).toMatch(/top:\s*calc\(var\(--cs-topbar-h\) \+ 16px\)/u);
    expect(body).toMatch(/max-height:\s*calc\(100vh - var\(--cs-topbar-h\) - 32px\)/u);
  });
});

describe("R16-39 / R16-43: the scroll box is viewport-bounded so the header holds", () => {
  it("the box's max-height loses the top bar twice and a gap", () => {
    expect(rules(".cs-cov-table-wrap")).toMatch(/max-height:\s*calc\(100vh - 2 \* var\(--cs-topbar-h\) - 16px\)/u);
  });

  it("the drawer below 1440 keeps a scroll inside it from chaining to the page", () => {
    expect(rules('.cs-cov-body[data-panel="open"] .cs-cov-panel')).toMatch(/overscroll-behavior:\s*contain/u);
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

  it("A4.9: the left rail is sticky and bounded to the viewport, scrolling inside itself", () => {
    const body = rules(".cs-cov-rail");
    expect(body).toMatch(/top:\s*calc\(var\(--cs-topbar-h\) \+ 16px\)/u);
    expect(body).toMatch(/max-height:\s*calc\(100vh - 2 \* var\(--cs-topbar-h\) - 16px\)/u);
    expect(body).toMatch(/overflow-y:\s*auto/u);
    expect(body).toMatch(/sticky/u);
    // overflow clips the 2px + 2px focus ring of an edge-touching control, so the rail keeps room for it.
    expect(body).toMatch(/padding-inline:\s*4px/u);
  });

  it("M1: a rail select fits the rail's content width instead of overflowing it", () => {
    const body = rules(".cs-cov-rail select");
    expect(body).toMatch(/width:\s*100%/u);
    expect(body).toMatch(/max-width:\s*100%/u);
    expect(body).toMatch(/min-width:\s*0/u);
    expect(rules(".cs-cov-rail")).not.toMatch(/overflow-x:\s*hidden/u);
  });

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
