// Answer key S2 L-S2b (G-7): the readings state each change in the delta badge's accessible-name
// form (§1.7.2: "fell 0.95x year on year, better"), never as a signed figure then a bare tone word.
// Expected strings are written by hand from the retained TransDigm CP-1 fixture (outdated evidence,
// FY2023 → FY2024): leverage 6.27x → 6.53x (+0.26x, worse); revenue +20.6% (better); reported
// EBITDA +21.1% (not in the owner's table: no word); adjusted EBITDA +22.9% (better); gross debt
// +26.0% (worse).
import { cp1Entry } from "../fixtures/load";
import { earningsAgainstDebt } from "./foundationData";
import { earningsReading, leverageReading } from "./earningsDebtGeometry";

const OLD_SIGNED = /[+–−-][\d.,]+x?, (?:better|worse)/u;
const OLD_ARROW = / (?:up|down), (?:better|worse)/u;

function data() {
  const read = earningsAgainstDebt(cp1Entry());
  if (!read?.leverage) throw new Error("the CP-1 fixture must carry earnings and leverage");
  return { read, leverage: read.leverage };
}

describe("earnings and leverage readings (G-7)", () => {
  it("leverage reading states the change as the badge's sentence", () => {
    const { read, leverage } = data();
    const reading = leverageReading(leverage, read.comparison);
    expect(reading).toContain("FY2023 6.27x, FY2024 6.53x");
    expect(reading).toContain("rose 0.26x year on year, worse");
    expect(reading).not.toMatch(OLD_SIGNED);
    expect(reading).not.toMatch(OLD_ARROW);
  });

  it("earnings reading states each measure's change as the badge's sentence", () => {
    const { read } = data();
    const reading = earningsReading(read, "FY2023, FY2024");
    expect(reading).toContain("rose 20.6% year on year, better");
    expect(reading).toContain("rose 21.1% year on year");
    expect(reading).not.toContain("rose 21.1% year on year, ");
    expect(reading).toContain("rose 22.9% year on year, better");
    expect(reading).toContain("rose 26.0% year on year, worse");
    expect(reading).not.toMatch(OLD_SIGNED);
    expect(reading).not.toMatch(OLD_ARROW);
  });
});
