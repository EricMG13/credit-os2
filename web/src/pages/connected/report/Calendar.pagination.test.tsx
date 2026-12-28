import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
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

function makeRows(count: number): string[][] {
  return Array.from({ length: count }, (_, idx) => {
    const year = 2025 + Math.floor(idx / 12);
    const month = String((idx % 12) + 1).padStart(2, "0");
    const day = String(((idx * 3) % 28) + 1).padStart(2, "0");
    const name =
      idx >= 40 && idx < 50
        ? `10-K filing signature #${String(idx + 1)}`
        : `Tranche ${String(idx + 1).padStart(2, "0")} milestone`;
    return [
      `${String(year)}-${month}-${day}`,
      "day",
      "2026-12-08",
      name,
      "Scheduled",
      "filing.pdf",
      "Note",
    ];
  });
}

afterEach(() => {
  cleanup();
});

describe("Calendar pagination & D-06 props", () => {
  it("C-11: paginates long Event lists to 25 rows per page and jumps pages when an EventAxis marker is selected", async () => {
    render(<Calendar calendar={buildCalendar([handoff(makeRows(60))], "current")} />);

    // D646: open the table through its disclosure button if it starts closed.
    const trigger = screen.getByRole("button", { name: "Table of events" });
    if (trigger.getAttribute("aria-expanded") === "false") fireEvent.click(trigger);
    expect(trigger).toHaveAttribute("aria-expanded", "true");

    const table = await screen.findByRole("table", { name: "Published events" });
    const bodyRows = () => within(table).getAllByRole("row").slice(1);
    expect(bodyRows()).toHaveLength(25);
    expect(screen.getByText("Showing 1–25 of 60 events")).toBeVisible();

    const prev = screen.getByRole("button", { name: "Previous" });
    const next = screen.getByRole("button", { name: "Next" });
    expect(prev).toBeDisabled();
    expect(next).toBeEnabled();

    fireEvent.click(next);
    expect(bodyRows()).toHaveLength(25);
    expect(screen.getByText("Showing 26–50 of 60 events")).toBeVisible();

    fireEvent.click(next);
    expect(bodyRows()).toHaveLength(10);
    expect(screen.getByText("Showing 51–60 of 60 events")).toBeVisible();
    expect(next).toBeDisabled();

    // Jump back to page 1, then select marker #55 on the axis -> opens & focuses page 3 row.
    fireEvent.click(prev);
    fireEvent.click(prev);
    expect(screen.getByText("Showing 1–25 of 60 events")).toBeVisible();

    const axis = within(screen.getByRole("group", { name: /^Events on a time axis/ }));
    const targetButton = axis.getByRole("button", { name: /^Tranche 55 milestone/ });
    fireEvent.click(targetButton);

    expect(screen.getByText("Showing 51–60 of 60 events")).toBeVisible();
    const targetRow = within(table)
      .getByRole("rowheader", { name: "Tranche 55 milestone" })
      .closest("tr");
    expect(document.activeElement).toBe(targetRow);
  });

  it("clamps/resets to page 1 when filtering drops total rows below the active page offset", () => {
    const rows = [
      ...makeRows(24),
      ...Array.from({ length: 12 }, (_, idx) => [
        `2027-${String((idx % 12) + 1).padStart(2, "0")}-15`,
        "day",
        "2026-12-08",
        `10-Q filing signature ${String(idx + 1)}`,
        "Historical",
        "filing.pdf",
        "Signature",
      ]),
    ];
    render(<Calendar calendar={buildCalendar([handoff(rows)], "current")} />);
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    expect(screen.getByText("Showing 26–36 of 36 events")).toBeVisible();

    fireEvent.click(screen.getByRole("checkbox", { name: "Hide routine filing signatures" }));
    const table = screen.getByRole("table", { name: "Published events" });
    expect(within(table).getAllByRole("row").slice(1)).toHaveLength(24);
  });

  it("D-06: respects both initialHidden={true} and initialHidden={false} and updates on prop changes", () => {
    const onHiddenChange = vi.fn();
    const rows = [
      ["2026-01-10", "day", "2026-12-08", "10-K filing signature", "Historical", "f.pdf", "Sig"],
      ["2026-06-15", "day", "2026-12-08", "Term loan maturity", "Scheduled", "f.pdf", "Debt"],
    ];
    const calendar = buildCalendar([handoff(rows)], "current");
    const { rerender } = render(
      <Calendar calendar={calendar} initialHidden={true} onHiddenChange={onHiddenChange} />,
    );
    const toggle = screen.getByRole("checkbox", { name: "Hide routine filing signatures" });
    expect(toggle).toBeChecked();

    const table = within(screen.getByRole("table", { name: "Published events" }));
    expect(table.queryByRole("rowheader", { name: "10-K filing signature" })).toBeNull();
    expect(table.getByRole("rowheader", { name: "Term loan maturity" })).toBeInTheDocument();

    fireEvent.click(toggle);
    expect(onHiddenChange).toHaveBeenCalledWith(false);
    expect(toggle).not.toBeChecked();

    rerender(
      <Calendar calendar={calendar} initialHidden={false} onHiddenChange={onHiddenChange} />,
    );
    expect(toggle).not.toBeChecked();
    rerender(<Calendar calendar={calendar} initialHidden={true} onHiddenChange={onHiddenChange} />);
    expect(toggle).toBeChecked();
  });
});
