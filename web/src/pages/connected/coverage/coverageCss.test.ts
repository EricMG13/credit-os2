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

  it("the scroll box keeps focus clear of the pinned column", () => {
    expect(rules(".cs-cov-table-wrap")).toMatch(/scroll-padding-left:\s*\d+px/u);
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
