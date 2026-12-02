import { describe, expect, it } from "vitest";
import { nextDatedEvent } from "../libraryRows/nextEvent";
import { calendarSnapshot, type CalendarPayload } from "./calendarPayload";

const SHA = "a".repeat(64);
const HEADERS = [
  "Event date",
  "Date precision",
  "Published",
  "Event",
  "Status",
  "Source",
  "Credit relevance",
];
const payload: CalendarPayload = {
  folder: "northbridge",
  asOf: "2025-01-15",
  pathway: "credit_snapshot",
  modules: { "CP-2D": { outputs: ["o"], default: "o" } },
  outputs: {
    o: {
      id: "o",
      module: "CP-2D",
      sha256: SHA,
      events: [{ table: 20, lane: "Wall", gap: null }],
    },
  },
  handoffs: {
    [SHA]: [
      {
        heading: "Events: Wall",
        level: 3,
        line: 19,
        blocks: [
          {
            type: "table",
            line: 20,
            headers: HEADERS,
            rows: [
              {
                line: 22,
                cells: [
                  "2025-03-31",
                  "day",
                  "2024-11-07",
                  "Synthetic note",
                  "Scheduled — matures",
                  "Filing p.1",
                  "Wall",
                ],
              },
            ],
          },
        ],
      },
    ],
  },
};

describe("calendarSnapshot", () => {
  it("holds the run under the given key with the payload's folder, as-of and outputs", () => {
    const snapshot = calendarSnapshot("run-a", payload);
    expect(snapshot.workspace.runs["run-a"]).toMatchObject({
      folder: "northbridge",
      asOf: "2025-01-15",
    });
    expect(Object.keys(snapshot.workspace.outputs)).toEqual(["o"]);
  });

  it("gives the reader the upcoming event the payload's table writes", () => {
    expect(nextDatedEvent(calendarSnapshot("run-a", payload), "northbridge")).toMatchObject({
      date: "2025-03-31",
      name: "Synthetic note",
      status: "Scheduled — matures",
    });
  });

  it("is unknown for a folder the payload does not hold", () => {
    expect(nextDatedEvent(calendarSnapshot("run-a", payload), "elsewhere")).toBe("unknown");
  });
});
