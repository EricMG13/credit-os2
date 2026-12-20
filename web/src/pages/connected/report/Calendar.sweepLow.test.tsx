import { afterEach, expect, it } from "vitest";
import { cleanup } from "@testing-library/react";
import type { OutputEntry } from "../publishedReport";
import { EVENT_HEADERS } from "../visuals/EventLane";
import { buildCalendar } from "./Calendar";

afterEach(cleanup);

function entry(event: string): OutputEntry {
  return {
    selected: true,
    output: {
      id: "run-nb/CP-NEWS",
      run: "run-nb",
      module: "CP-NEWS",
      label: "Issuer news",
      href: "",
      sha256: "c".repeat(64),
      events: [{ lane: "Issuer news catalysts", table: 45 }],
    },
    sections: [
      {
        heading: "Events: Issuer news catalysts",
        level: 3,
        line: 44,
        blocks: [
          {
            type: "table",
            line: 45,
            headers: EVENT_HEADERS,
            rows: [
              {
                line: 47,
                cells: ["2026-12-18", "day", "2026-11-24", event, "Scheduled", "x", "Wall"],
              },
            ],
          },
        ],
      },
    ],
  };
}

// REPORTS-Q-017: the whole reference goes, not only its file-name token.
it.each([
  ["Event at 10.5% (see: sec/filings/a.html)", "Event at 10.5%"],
  ["Event (ref: sec/filings/a.html)", "Event"],
  ["Event [ref: filing.pdf]", "Event"],
  ["Results ref data/issuer_2026.xlsx, page 3", "Results"],
  ["Results ref: data/issuer_2026.xlsx", "Results"],
  ["Event (see: filing.html)", "Event"],
  ["Event per news_pack:np-002.", "Event."],
  ["Event (news_pack:np-002.)", "Event"],
  ["Event (per news_pack:np-002.)", "Event"],
  ["Event [news_pack:np-002.]", "Event"],
  ["Event [per news_pack:np-002.]", "Event"],
  ["Event (news_pack:np-002. )", "Event"],
  ["Event (news_pack:np-002., news_pack:np-003.)", "Event"],
  ["Event (news_pack:np-002.; foo)", "Event (; foo)"],
  ["Event (news_pack:np-002. — Reuters)", "See Evidence"],
  ["Event (news_pack:np-002..)", "See Evidence"],
  ["Event per news_pack:np-002/a", "See Evidence"],
  ["Event (news_pack:np-002/a)", "See Evidence"],
  ["Event per news_pack:np-002:other", "See Evidence"],
  ["Event per news_pack:..", "See Evidence"],
])("removes the whole reference from %s", (event, expected) => {
  const calendar = buildCalendar([entry(event)], "nb-run");
  expect(calendar.rows[0]?.cells[3]).toBe(expected);
});
