import { expect, it } from "vitest";
import { buildNewsModel, newsParagraphParts, type TextBlock } from "./newsModel";
import type { PublishedRun } from "../publishedReport";
import type { ReportView } from "../reportView";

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

// REPORTS-Q-026: "Not applicable" is a ruled stated gap, so a timeline row carrying it is a gap, not an event.
const timelineModel = (event: string, date: string) => {
  const table = {
    type: "table",
    line: 2,
    headers: ["Date", "Pillar", "Event", "Direction", "Corroboration", "Source", "Notes"],
    rows: [{ line: 3, cells: [date, "Rating", event, "Neutral", "Reported", "", ""] }],
  };
  const entry = {
    selected: true,
    output: { module: "CP-NEWS" },
    sections: [{ heading: "Credit event timeline", level: 3, line: 1, blocks: [table] }],
  };
  return buildNewsModel(
    { pathway: null, asOf: "2026-10-31" } as unknown as PublishedRun,
    { entries: [entry] } as unknown as ReportView,
  )?.timeline;
};

it.each([
  ["Not supplied: no dated event", "2026-10-01"],
  ["Not applicable: no dated event", "2026-10-01"],
  ["Rating affirmed", "Not applicable: no date"],
])("files a stated gap, not an event, for %s / %s", (event, date) => {
  const timeline = timelineModel(event, date);
  expect(timeline?.items).toEqual([]);
  expect(timeline?.statedGaps).toHaveLength(1);
});
