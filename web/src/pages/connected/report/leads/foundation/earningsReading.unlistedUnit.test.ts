import { cp1Entry } from "../fixtures/load";
import { earningsAgainstDebt } from "./foundationData";
import { earningsReading } from "./earningsDebtGeometry";

// A unit outside the ruled money-symbol table draws no badge, so the reading states no change.
describe("earnings reading for a unit outside the ruled symbol table", () => {
  it("writes the figures and no change sentence", () => {
    const read = earningsAgainstDebt(cp1Entry());
    if (!read) throw new Error("the CP-1 fixture must carry earnings");
    const reading = earningsReading({ ...read, unit: "R$m" }, "FY2023, FY2024");
    expect(reading).toContain("FY2023 6,585");
    expect(reading).not.toContain("year on year");
  });
});
