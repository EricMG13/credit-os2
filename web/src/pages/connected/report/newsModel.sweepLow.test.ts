import { expect, it } from "vitest";
import { newsParagraphParts, type TextBlock } from "./newsModel";

const bodyOf = (text: string) =>
  newsParagraphParts({ type: "text", line: 1, text } as TextBlock).body;

// REPORTS-Q-018: removing a citation takes its lead-in word and brackets, and keeps the full stop.
it.each([
  ["Cash USD 1.5bn; see news_pack:np-001, news_pack:np-002.", "Cash USD 1.5bn."],
  [
    "Revenue grew 3.5% (see web-0123456789abcdef). Margin 12.0%.",
    "Revenue grew 3.5%. Margin 12.0%.",
  ],
  ["Revenue rose 4% [per news_pack:np-001].", "Revenue rose 4%."],
])("drops the citation cleanly from %s", (text, expected) => {
  expect(bodyOf(text)).toBe(expected);
});
