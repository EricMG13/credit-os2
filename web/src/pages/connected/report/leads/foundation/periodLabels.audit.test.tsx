// E-RP-08 (redo D-1): Financial foundation draws column, legend and range periods compactly
// (FY23, FY24, FY23 → FY24). The answer key is written by hand from the retained accepted handoff
// (periods FY2023 and FY2024); the written period stays in the handoff and the trace drawer.
import { cleanup, render } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { cp1Entry, leadProps } from "../fixtures/load";
import { mixedPeriodsCp1 } from "../fixtures/mutations";
import { FoundationLead } from "./Foundation";

afterEach(cleanup);

/** Every drawn text node (attributes such as aria-labels are not drawn text). */
function drawnTexts(root: Element) {
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  const texts: string[] = [];
  for (let node = walker.nextNode(); node; node = walker.nextNode())
    texts.push((node.textContent ?? "").trim());
  return texts.filter(Boolean);
}

describe("Financial foundation on the accepted handoff", () => {
  it("draws the kickers, captions and legends with compact periods", () => {
    const { container } = render(<FoundationLead {...leadProps(cp1Entry())} />);
    const drawn = drawnTexts(container);
    for (const text of [
      "Earnings against debt and leverage · $m, FY23 → FY24",
      "Each figure in its stated period: FY23, FY24",
      "FY24 earnings",
      "FY24 gross debt",
      "Change, FY23 → FY24",
      "Cash conversion · $m, FY24; FY23 beneath",
      "FY24 level",
      "Net debt, $m · FY23 → FY24",
      "Segments · $m, FY24",
    ])
      expect(drawn, text).toContain(text);
  });

  it("draws no period of the handoff in its written long form", () => {
    const { container } = render(<FoundationLead {...leadProps(cp1Entry())} />);
    const long = drawnTexts(container).filter(
      // Module prose (a reason or note the module wrote) is exempt and keeps its written periods.
      (text) => /\b(?:FY|CY)20\d\d/.test(text) && !/^(?:Not supplied|Carrying|— \()/.test(text),
    );
    expect(long).toEqual([]);
  });

  it("draws forecast, pro forma and trailing periods compactly on the mixed-period handoff", () => {
    const { container } = render(<FoundationLead {...leadProps(mixedPeriodsCp1())} />);
    const drawn = drawnTexts(container);
    expect(drawn).toEqual(expect.arrayContaining(["FY25E", "PF FY24", "LTM Jun-25", "FY24"]));
    expect(drawn).not.toContain("PF FY2024");
    expect(drawn).not.toContain("LTM Jun-2025");
  });
});
