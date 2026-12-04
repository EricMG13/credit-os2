// D-WRP2-104 (T-WRP2-072-E01). A blocked handoff that still writes an `Events:` table: the
// publisher reads event lanes whatever the module's state (handoff_fields.py reader_fields), so
// the entry carries the descriptor. Both blocked shapes `blocked()` reads are covered. The case's
// parse-error half is not written: an unparsed handoff is published with no event descriptor.
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { OutputEntry } from "../publishedReport";
import { EVENT_HEADERS } from "../visuals/EventLane";
import { buildCalendar, Calendar } from "./Calendar";
import { bottomLineSection, entry, section, table } from "./overview/rows.fixture";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function handoff(words: string, state?: OutputEntry["output"]["state"]): OutputEntry {
  const events = table(20, [...EVENT_HEADERS], [DUE]);
  const base = entry(
    "CP-2D",
    [],
    [
      { heading: "Findings", level: 2, line: 1, blocks: [] },
      bottomLineSection(words),
      section("Events: Financing", 18, events),
    ],
  );
  const output = { ...base.output, events: [{ table: 20, lane: "Financing" }] };
  return { ...base, output: state ? { ...output, state } : output };
}

const DUE = [
  "2027-06-30",
  "day",
  "2026-09-30",
  "Notes due",
  'Scheduled — "due June 2027"',
  "Synthetic source",
  "Wall",
];

describe("F-WRP2-072", () => {
  it.each([
    ["a Not assessable bottom line", handoff("Not assessable: no maturity schedule supplied.")],
    [
      "a state not established",
      handoff("Liquidity is thin.", { established: false, declared: null }),
    ],
  ])("withheld events of a blocked or unparsed module are stated as a gap (%s)", (_kind, entry) => {
    vi.stubGlobal(
      "ResizeObserver",
      class {
        observe() {}
        disconnect() {}
      },
    );
    const calendar = buildCalendar([entry], "current");
    const { container } = render(<Calendar calendar={calendar} />);
    expect(screen.queryByText("No dated events were published for this run.")).toBeNull();
    expect(calendar.gaps).toHaveLength(1);
    expect(container.textContent).toContain("Liquidity");
    expect(container.textContent).toMatch(/withheld|not shown|blocked|not assessable/i);
  });
});
