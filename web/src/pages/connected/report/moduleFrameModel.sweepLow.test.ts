import { expect, it } from "vitest";
import { writtenLimitations } from "./moduleFrameModel";

const text = (line: number, value: string) => ({
  type: "text" as const,
  line,
  end: line,
  text: value,
});
const frame = (...items: string[]) =>
  ({
    limitations: {
      heading: "Limitations",
      level: 2,
      line: 1,
      blocks: items.map((item, index) => text(index + 2, item)),
    },
    summaryLimitation: undefined,
  }) as unknown as Parameters<typeof writtenLimitations>[0];

it("does not count a method note as a written limitation", () => {
  expect(
    writtenLimitations(frame("Module status: Complete with limits.", "Confidence is 3 of 5."))
      .items,
  ).toEqual([]);
});

it("counts a limitation repeated with other case or punctuation once", () => {
  expect(
    writtenLimitations(frame("Revenue is unaudited.", "revenue is unaudited")).items,
  ).toHaveLength(1);
});
