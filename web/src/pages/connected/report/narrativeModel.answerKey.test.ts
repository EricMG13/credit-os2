// Controller-owned answer key for docs/rulings/2026-12-08-shaped-credit-narrative.md.
// Implementers MUST NOT edit this file.
import { describe, expect, it } from "vitest";
import type { OutputEntry, Section } from "../publishedReport";
import {
  DATA_MODULES_WITHOUT_FINDINGS,
  moduleCommentary,
  moduleNarrative,
  moduleNeedsNarrativeGap,
  splitClaim,
} from "./narrativeModel";

let nextLine = 1;
function textSection(heading: string, ...paragraphs: string[]): Section {
  return {
    heading,
    level: 3,
    line: (nextLine += 1),
    blocks: paragraphs.map((text) => ({
      type: "text" as const,
      line: (nextLine += 1),
      end: nextLine,
      text,
    })),
  };
}

function makeEntry(
  module: string,
  sections: Section[],
  overrides: Partial<OutputEntry["output"]> = {},
): OutputEntry {
  return {
    output: {
      id: `${module}-1`,
      module,
      label: module,
      href: `${module}.md`,
      sha256: "a".repeat(64),
      ...overrides,
    },
    sections: [
      { heading: module, level: 1, line: (nextLine += 1), blocks: [] },
      { heading: "Findings", level: 2, line: (nextLine += 1), blocks: [] },
      ...sections,
    ],
    selected: true,
  };
}

describe("splitClaim (12 hand-written answer-key cases)", () => {
  it("1. promotes an explicit written Lead: line verbatim", () => {
    const res = splitClaim(
      "EBITDA margin held at 36.2% on pricing discipline.",
      "Margin resilience underpins de-leveraging",
    );
    expect(res).toEqual({
      headline: "Margin resilience underpins de-leveraging",
      body: "EBITDA margin held at 36.2% on pricing discipline.",
      source: "lead",
    });
  });

  it("2. promotes an opening bold clause with colon separator", () => {
    const res = splitClaim("**Margin resilience:** EBITDA margin held at 36.2% in Q3 2026.");
    expect(res).toEqual({
      headline: "Margin resilience:",
      body: "EBITDA margin held at 36.2% in Q3 2026.",
      source: "bold",
    });
  });

  it("3. promotes an opening bold clause with an unspaced em-dash separator", () => {
    const res = splitClaim("**Net leverage**—rose to 2.90x after the acquisition.");
    expect(res).toEqual({
      headline: "Net leverage—",
      body: "rose to 2.90x after the acquisition.",
      source: "bold",
    });
  });

  it("4. skips a bold span shorter than 6 plain characters and falls through to sentence split", () => {
    const raw =
      "**FY25** revenue rose 4.2% to $3,225m. Margin expanded 120 bps on aftermarket mix.";
    const res = splitClaim(raw);
    expect(res.source).toBe("sentence");
    expect(res.headline).toBe("**FY25** revenue rose 4.2% to $3,225m.");
    expect(res.body).toBe("Margin expanded 120 bps on aftermarket mix.");
  });

  it("5. skips a bold span exceeding 180 plain characters", () => {
    const longSpan = "A".repeat(185);
    const raw = `**${longSpan}** Secondary supporting context follows in full.`;
    const res = splitClaim(raw);
    expect(res.source).toBe("plain");
    expect(res.headline).toBeNull();
    expect(res.body).toBe(raw);
  });

  it("6. splits multi-sentence prose without breaking on U.S., decimals, or vs.", () => {
    const raw =
      "U.S. revenue rose 4.2% to $1.2bn in FY25. Margin expanded 120 bps vs. prior year on mix.";
    const res = splitClaim(raw);
    expect(res).toEqual({
      headline: "U.S. revenue rose 4.2% to $1.2bn in FY25.",
      body: "Margin expanded 120 bps vs. prior year on mix.",
      source: "sentence",
    });
  });

  it("7. never splits inside parentheses", () => {
    const raw =
      "Leverage rose (see Inc. note. Further details follow.) to 3.4x in Q3. Liquidity remains ample at $950m.";
    const res = splitClaim(raw);
    expect(res).toEqual({
      headline: "Leverage rose (see Inc. note. Further details follow.) to 3.4x in Q3.",
      body: "Liquidity remains ample at $950m.",
      source: "sentence",
    });
  });

  it("8. never splits mid-bold span even when the bold text contains a period", () => {
    const longBoldWithPeriod =
      "**" +
      "Margin fell 1.5% in U.S. operations. Recovery lags across European commercial fleets " +
      "and heavy-duty transmissions while aftermarket parts pricing remains resilient across North America today." +
      "** Cash conversion remains healthy at 84%.";
    const res = splitClaim(longBoldWithPeriod);
    expect(res.source).toBe("plain");
    expect(res.headline).toBeNull();
  });

  it("9. falls back to plain when remainder after first sentence is under 15 plain characters", () => {
    const raw = "Cash rose to $420m in the quarter. Adequate.";
    const res = splitClaim(raw);
    expect(res).toEqual({
      headline: null,
      body: raw,
      source: "plain",
    });
  });

  it("10. preserves exact normalized-whitespace verbatim text on sentence split", () => {
    const raw =
      "Free cash flow covered interest 4.8x despite higher capex.   Debt reduction remains management's stated capital priority.";
    const res = splitClaim(raw);
    expect(res.source).toBe("sentence");
    expect(`${res.headline ?? ""} ${res.body}`).toBe(raw.trim().replace(/\s+/g, " "));
  });

  it("11. respects corporate/credit abbreviations and single-letter initials", () => {
    const raw =
      "S.A. subsidiary debt of approx. $150m (e.g. J. Smith facility, Inc. guarantee) matures in Dec. 2028. Refinancing risk is manageable given revolver availability.";
    const res = splitClaim(raw);
    expect(res).toEqual({
      headline:
        "S.A. subsidiary debt of approx. $150m (e.g. J. Smith facility, Inc. guarantee) matures in Dec. 2028.",
      body: "Refinancing risk is manageable given revolver availability.",
      source: "sentence",
    });
  });

  it("12. splits cleanly on question/exclamation marks with closing quotes", () => {
    const raw = '"Can leverage return below 2.5x?" Management guided to 2.4x net leverage by FY27.';
    const res = splitClaim(raw);
    expect(res).toEqual({
      headline: '"Can leverage return below 2.5x?"',
      body: "Management guided to 2.4x net leverage by FY27.",
      source: "sentence",
    });
  });
});

describe("moduleNarrative, moduleCommentary, and moduleNeedsNarrativeGap", () => {
  it("keeps DATA_MODULES_WITHOUT_FINDINGS aligned with CP-0, CP-PARSE, and CP-1C (preserving CP-1 gap parity)", () => {
    expect([...DATA_MODULES_WITHOUT_FINDINGS].sort()).toEqual(["CP-0", "CP-1C", "CP-PARSE"]);
    expect(moduleNeedsNarrativeGap(makeEntry("CP-0", []))).toBe(false);
    expect(moduleNeedsNarrativeGap(makeEntry("CP-1C", []))).toBe(false);
    expect(moduleNeedsNarrativeGap(makeEntry("CP-1", []))).toBe(true);
    expect(moduleNeedsNarrativeGap(makeEntry("CP-2", []))).toBe(true);
    expect(moduleNeedsNarrativeGap(makeEntry("CP-2", [], { parseError: "bad md" }))).toBe(false);
  });

  it("extracts Tier 1 keyFindings and counterSections and tracks consumed section lines and inline tables", () => {
    const kf = textSection("Key findings", "Operating cash flow remained strong.");
    const tableLine = (nextLine += 1);
    kf.blocks.push({
      type: "table",
      line: tableLine,
      headers: ["Item", "Amount"],
      rows: [{ line: (nextLine += 1), cells: ["Cash", "$420m"] }],
    });
    const contrary = textSection(
      "Contrary evidence and what would change the view",
      "A 15% volume decline would push leverage above 4.0x.",
    );
    const deeper = textSection(
      "Segment commentary",
      "Defense end-markets offset Class 8 truck softness.",
    );
    const bottom = textSection("Bottom line", "Credit profile remains solid.");
    const limits = textSection("Limitations", "Quarterly covenant calculation is unaudited.");
    const entry = makeEntry("CP-1B", [bottom, kf, contrary, deeper, limits]);

    const tier1 = moduleNarrative(entry, null);
    expect(tier1.keyFindings.length).toBeGreaterThan(0);
    expect(tier1.counterSections.length).toBeGreaterThan(0);
    expect(tier1.sectionLines.has(kf.line)).toBe(true);
    expect(tier1.sectionLines.has(contrary.line)).toBe(true);
    expect(tier1.inlineTableLines.has(tableLine)).toBe(true);
    expect(moduleNeedsNarrativeGap(entry)).toBe(false);

    const tier2 = moduleCommentary(entry, tier1.sectionLines, null);
    expect(tier2.map((s) => s.title)).toEqual(["Segment commentary"]);
  });

  it("returns empty Tier 1 and Tier 2 when parseError or Not assessable applies", () => {
    const parseErr = makeEntry("CP-3D", [textSection("Key findings", "Ignored.")], {
      parseError: "corrupt",
    });
    const notAssessable = makeEntry("CP-3D", [
      textSection("Bottom line", "Not assessable: no market quotes supplied."),
      textSection("Key findings", "Not assessable: no market quotes supplied."),
    ]);
    expect(moduleNarrative(parseErr, null).keyFindings).toEqual([]);
    expect(moduleNarrative(parseErr, null).counterSections).toEqual([]);
    expect(moduleNarrative(notAssessable, null).keyFindings).toEqual([]);
    expect(moduleNarrative(notAssessable, null).counterSections).toEqual([]);
  });
});
