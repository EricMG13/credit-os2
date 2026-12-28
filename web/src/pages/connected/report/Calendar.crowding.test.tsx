import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import type { OutputEntry } from "../publishedReport";
import { EVENT_HEADERS } from "../visuals/EventLane";
import { buildCalendar, Calendar } from "./Calendar";

function handoff(rows: string[][]): OutputEntry {
  return {
    selected: true,
    output: {
      module: "CP-2D",
      id: "CP-2D-1",
      label: "CP-2D",
      href: "",
      sha256: "2".repeat(64),
      events: [{ table: 20, lane: "Financing" }],
    },
    sections: [
      {
        heading: "Events: Financing",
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
  };
}

const row = (date: string, name: string) => [
  date,
  "day",
  "2026-12-08",
  name,
  "Scheduled",
  "file.pdf",
  "Calendar item",
];

let clientWidth = 720;

beforeEach(() => {
  clientWidth = 720;
  vi.stubGlobal(
    "matchMedia",
    vi.fn((query: string) => ({
      matches: !query.includes("max-width"),
      media: query,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    })),
  );
  vi.stubGlobal(
    "ResizeObserver",
    class {
      observe() {}
      disconnect() {}
    },
  );
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockImplementation(() => clientWidth);
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("Calendar EventAxis label crowding & right-edge As-of flip", () => {
  it("prevents dense 2016–2033 tick labels from crowding closer than 12px and keeps same-row event labels non-overlapping", () => {
    const cluster = [
      row("2016-03-15", "Acquisition closed"),
      row("2025-01-15", "FY24 annual report"),
      row("2025-02-20", "Term loan amendment"),
      row("2025-03-28", "Q1 earnings call"),
      row("2025-05-10", "Dividend declared"),
      row("2025-06-15", "Revolver extension"),
      row("2025-07-22", "Q2 filing release"),
      row("2025-09-04", "Rating affirmation"),
      row("2025-10-18", "Covenant compliance"),
      row("2025-11-10", "Q3 earnings release"),
      row("2025-12-01", "Investor day briefing"),
      row("2026-01-20", "Term loan repricing"),
      row("2026-03-01", "FY25 annual report"),
      row("2026-04-05", "Share buyback cap"),
      row("2026-06-12", "Facility commitment"),
      row("2026-08-18", "Senior notes tender"),
      row("2026-10-08", "Q3 trading update"),
      row("2026-11-30", "Guidance update"),
      row("2033-05-01", "Senior notes maturity"),
    ];
    render(<Calendar calendar={buildCalendar([handoff(cluster)], "current")} asOf="2026-12-08" />);

    // Also render a tighter 2024–2027 cluster at 720px where month/year tick marks crowd under LABEL_GAP_PX = 6.
    const compactCluster = cluster.slice(1, -1);
    const { container: compactContainer } = render(
      <Calendar calendar={buildCalendar([handoff(compactCluster)], "current")} asOf="2026-12-08" />,
    );

    const ticks = Array.from(
      compactContainer.querySelectorAll<HTMLElement>("[data-axis-tick-label]"),
    )
      .map((el) => ({
        leftPx: (Number.parseFloat(el.style.left) / 100) * clientWidth,
        widthPx: el.textContent.length * 7.2,
      }))
      .sort((a, b) => a.leftPx - b.leftPx);

    expect(ticks.length).toBeGreaterThanOrEqual(2);
    for (let i = 1; i < ticks.length; i++) {
      const prev = ticks[i - 1];
      const curr = ticks[i];
      if (!prev || !curr) continue;
      const gap = curr.leftPx - curr.widthPx / 2 - (prev.leftPx + prev.widthPx / 2);
      expect(gap).toBeGreaterThanOrEqual(12);
    }

    const firstAxis = screen.getAllByRole("group", { name: /^Events on a time axis/ })[0];
    if (!firstAxis) throw new Error("Expected primary EventAxis group");
    const axis = within(firstAxis);
    const items = axis.getAllByRole("button").map((btn) => {
      const label = btn.querySelector<HTMLElement>("[data-event-label]");
      const leftPx = (Number.parseFloat(btn.style.left) / 100) * clientWidth;
      const maxWidth = label ? Number.parseFloat(label.style.maxWidth) || 0 : 0;
      const side = label?.getAttribute("data-label-side") ?? "right";
      return {
        top: btn.style.top,
        side,
        startPx: side === "left" ? leftPx - maxWidth : leftPx,
        endPx: side === "left" ? leftPx : leftPx + maxWidth,
      };
    });

    const byRow = new Map<string, typeof items>();
    for (const item of items) {
      const group = byRow.get(item.top) ?? [];
      group.push(item);
      byRow.set(item.top, group);
    }
    for (const rowItems of byRow.values()) {
      rowItems.sort((a, b) => a.startPx - b.startPx);
      for (let i = 1; i < rowItems.length; i++) {
        const prev = rowItems[i - 1];
        const curr = rowItems[i];
        if (!prev || !curr) continue;
        expect(curr.startPx).toBeGreaterThanOrEqual(prev.endPx - 1);
      }
    }
  });

  it("flips the As of label to the left of the rule on a narrow 560px plot even below 80% axis width", () => {
    clientWidth = 560;
    const rows = [row("2016-01-01", "Earlier milestone"), row("2030-01-01", "Long-dated notes")];
    render(<Calendar calendar={buildCalendar([handoff(rows)], "current")} asOf="2026-12-08" />);
    // 2026-12-08 inside 2016-01-01..2030-01-01 is ~78% across a 560px plot (~425px + 125px > 560px).
    const asOfLabel = screen.getByText("As of 8 Dec 2026");
    expect(asOfLabel).toHaveAttribute("data-as-of-side", "left");
  });
});
