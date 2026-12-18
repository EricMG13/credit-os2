import { expect, it } from "vitest";
import { readFigureCell } from "./figureData";
import { gapWord } from "./notes";

it.each([
  ["Not supplied: no EBITDA", "no EBITDA", "Not supplied"],
  ["Not calculable: no EBITDA", "no EBITDA", "Not calculable"],
  ["not applicable: x", "x", "Not applicable"],
  ["Not calculated: x", "x", "Not calculated"],
])("REPORTS-Q-023: %j", (text, reason, word) => {
  expect(readFigureCell(text, [], "").reason).toBe(reason);
  expect(gapWord(text)).toBe(word);
});
