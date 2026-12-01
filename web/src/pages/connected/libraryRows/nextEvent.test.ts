import { expect, it } from "vitest";
import type { Snapshot } from "../publishedReport";
import { EVENT_HEADERS } from "../visuals/EventLane";
import { localDay, nextDatedEvent } from "./nextEvent";

/** The shelf's "today" in these tests: the day the fixtures' run was as of, so each event is read from it. */
const TODAY = "2026-03-31";

const SHA = "d".repeat(64);

function snapshot(rows: string[][], asOf: string | null = "2026-03-31"): Snapshot {
  return {
    catalogue: { real: [] },
    workspace: {
      runs: {
        run: {
          folder: "acme-run",
          asOf,
          modules: { "CP-2D": { outputs: ["acme-run/liquidity"], default: "acme-run/liquidity" } },
        },
      },
      outputs: {
        "acme-run/liquidity": {
          id: "acme-run/liquidity",
          run: "run",
          module: "CP-2D",
          label: "Liquidity",
          href: "",
          sha256: SHA,
          events: [{ table: 20, lane: "Dated events" }],
        },
      },
      handoffs: {
        [SHA]: [
          {
            heading: "Events: Dated events",
            line: 19,
            level: 3,
            blocks: [
              {
                type: "table",
                line: 20,
                headers: EVENT_HEADERS,
                rows: rows.map((cells, index) => ({ line: 22 + index, cells })),
              },
            ],
          },
        ],
      },
      models: [],
    },
    chips: {},
  } as unknown as Snapshot;
}

const row = (date: string, event: string, status = "Scheduled — Contract") => [
  date,
  date.length === 4 ? "year" : "day",
  "2026-01-01",
  event,
  status,
  "Not a file",
  "Refinancing",
];

it("is the earliest upcoming dated event with its date as written and its evidence line", () => {
  const found = nextDatedEvent(
    snapshot([row("2028-06-30", "Term loan due"), row("2026-09-15", "Notes call date")]),
    "acme-run",
    TODAY,
  );
  expect(found).toEqual({
    date: "2026-09-15",
    from: Date.UTC(2026, 8, 15),
    to: Date.UTC(2026, 8, 15),
    name: "Notes call date",
    status: "Scheduled — Contract",
    withinRecordedPeriod: false,
    unplaced: false,
    href: `/report/acme-run#evidence/acme-run%2Fliquidity~${SHA}-23`,
  });
});

it("skips historical events and says nothing when none is upcoming", () => {
  const past = snapshot([row("2025-01-01", "Notes issued", "Historical — Published")]);
  expect(nextDatedEvent(past, "acme-run", TODAY)).toBe("none");
});

it("reads from today, so a run with no as-of date still has a next event (R18-12)", () => {
  expect(
    nextDatedEvent(snapshot([row("2028-06-30", "Term loan due")], null), "acme-run", TODAY),
  ).toMatchObject({ date: "2028-06-30" });
});

it("is unknown when the report is not in the snapshot", () => {
  expect(nextDatedEvent(snapshot([row("2028-06-30", "Term loan due")]), "other", TODAY)).toBe(
    "unknown",
  );
});

it("keeps the event's status and says when its recorded period holds the as-of date", () => {
  const found = nextDatedEvent(
    snapshot([
      [
        "2026-Q1",
        "quarter",
        "2026-01-01",
        "Quarter-end test",
        "Scheduled — Contract",
        "x",
        "Refinancing",
      ],
    ]),
    "acme-run",
    TODAY,
  );
  expect(found).toMatchObject({
    date: "2026-Q1",
    status: "Scheduled — Contract",
    withinRecordedPeriod: true,
  });
});

it("is unknown, not none, when an event row could not be placed on the calendar", () => {
  expect(nextDatedEvent(snapshot([row("mid-2027", "Refinancing window")]), "acme-run", TODAY)).toBe(
    "unknown",
  );
});

it("says an earlier-looking row could not be placed beside the event it does find", () => {
  const found = nextDatedEvent(
    snapshot([row("2029-06-30", "Notes due"), row("mid-2027", "Refinancing window")]),
    "acme-run",
    TODAY,
  );
  expect(found).toMatchObject({ date: "2029-06-30", unplaced: true });
});

it("names a module code in an event's words, never drawing the code", () => {
  const found = nextDatedEvent(
    snapshot([row("2026-09-15", "CP-4 covenant test", "Scheduled — CP-2D")]),
    "acme-run",
    TODAY,
  );
  expect(found).toMatchObject({
    name: "Legal & covenants covenant test",
    status: "Scheduled — Liquidity",
  });
});

// R18-12: the next event is the earliest on or after today (the browser's date), not after the
// run's as-of date. Hand-written expectations; the run below is as of 2026-03-31 throughout.
it("leaves out a scheduled event dated before today, though it is after the run's as-of date", () => {
  const found = nextDatedEvent(
    snapshot([row("2026-11-30", "Notes call date"), row("2027-03-15", "Term loan due")]),
    "acme-run",
    "2026-12-01",
  );
  expect(found).toMatchObject({ date: "2027-03-15", name: "Term loan due" });
});

it("keeps an event dated today", () => {
  const found = nextDatedEvent(
    snapshot([row("2026-12-01", "Notes call date"), row("2027-03-15", "Term loan due")]),
    "acme-run",
    "2026-12-01",
  );
  expect(found).toMatchObject({ date: "2026-12-01" });
});

it("has no event when every one is before today", () => {
  const found = nextDatedEvent(
    snapshot([row("2026-06-30", "Notes call date"), row("2026-11-30", "Term loan due")]),
    "acme-run",
    "2026-12-01",
  );
  expect(found).toBe("none");
});

it("marks a quarter that holds today as unresolved, not as past", () => {
  const found = nextDatedEvent(
    snapshot([
      ["2026-Q4", "quarter", "2026-01-01", "Quarter-end test", "Scheduled — Contract", "x", "R"],
    ]),
    "acme-run",
    "2026-12-01",
  );
  expect(found).toMatchObject({ date: "2026-Q4", withinRecordedPeriod: true });
});

it("names the browser's own calendar day, as YYYY-MM-DD", () => {
  expect(localDay(new Date(2026, 11, 1, 23, 59))).toBe("2026-12-01");
  expect(localDay(new Date(2027, 0, 5, 0, 1))).toBe("2027-01-05");
});
