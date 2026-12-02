import { expect, it } from "vitest";
import { deltaBadgeProps } from "./deltaBadgeProps";

it.each([
  ["+0.80x YoY", 1, "better", "rose 0.80x year on year, better"],
  ["–0.95x QoQ", -1, "better", "fell 0.95x quarter on quarter, better"],
  ["+0.26x vs FY23", 1, "worse", "rose 0.26x compared with FY23, worse"],
  ["–8.3% vs LTM Jun-25", -1, "none", "fell 8.3% compared with LTM Jun-25"],
  ["+0.0x YoY", 0, "flat", "was unchanged, 0.0x year on year"],
] as const)("words %s as a sentence", (text, sign, tone, label) => {
  expect(deltaBadgeProps({ text, sign, tone })).toEqual({ text, sign, tone, label });
});
