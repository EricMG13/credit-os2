// D-WCV-005 (T-WCV-056-E02) and D-WCV-006 (T-WCV-056-E03). Descriptors and sections have the shape
// `reader_fields` writes (src/deploy_workflow/credit_os/handoff_fields.py:404-580); table headers
// are the producer's own (CHART_LAST_COLUMNS, STEP_HEADERS, EVENT_HEADERS). Figures are synthetic.
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { LegacyVisuals } from ".";
import { EVENT_HEADERS } from "./EventLane";

afterEach(cleanup);

const table = (line: number, headers: string[], rows: string[][]) => ({
  heading: "Chart data: synthetic",
  level: 3,
  line: line - 2,
  blocks: [
    {
      type: "table",
      line,
      headers,
      rows: rows.map((cells, at) => ({ line: line + 2 + at, cells })),
    },
  ],
});

const STEP = ["Step", "Amount", "Reporting unit", "Basis and limitation"];
const bridge = (title: string, line: number) => ({
  title,
  table: line,
  unit: "US$m",
  columns: [1],
  kind: "waterfall",
  amount: 1,
});
const step = (label: string, amount: string) => [label, amount, "US$m", "Synthetic basis"];
const FALSE_CAUSE = /not on one comparable scale/;

const note = () => screen.getByRole("note").textContent;

describe("ql F-WCV-056", () => {
  it("A refused drawing says why it was refused", () => {
    const events = table(20, EVENT_HEADERS, [
      [
        "2027-13",
        "month",
        "2026-09-30",
        "Notes due",
        'Scheduled — "due 2027"',
        "Synthetic source",
        "Wall",
      ],
    ]);
    render(
      <LegacyVisuals
        output={{ events: [{ lane: "Financing", table: 20, gap: null }] }}
        sections={[events]}
      />,
    );
    const eventNote = note();
    cleanup();
    // 100 + 20 is 120, not the stated closing 150.
    const unreconciled = table(20, STEP, [
      step("Opening", "100"),
      step("Change", "20"),
      step("Closing", "150"),
    ]);
    render(
      <LegacyVisuals
        output={{ charts: [bridge("EBITDA bridge", 20)] }}
        sections={[unreconciled]}
      />,
    );
    const bridgeNote = note();
    expect.soft(eventNote).not.toMatch(FALSE_CAUSE);
    expect.soft(eventNote).toMatch(/date/i);
    expect.soft(bridgeNote).not.toMatch(FALSE_CAUSE);
    expect.soft(bridgeNote).toMatch(/reconcil|closing|total|add up|sum/i);
  });

  it("A bridge the publisher accepts but the page refuses (below zero) is not blamed on scale", () => {
    // 100 - 150 - -- = -50 reconciles, so `_bridge_amounts` accepts it; the drawing refuses a
    // running total below zero (charts.tsx waterfallStep).
    const below = table(20, STEP, [
      step("Opening", "100"),
      step("Outflow", "-150"),
      step("Closing", "-50"),
    ]);
    render(
      <LegacyVisuals output={{ charts: [bridge("Liquidity bridge", 20)] }} sections={[below]} />,
    );
    expect(note()).not.toMatch(FALSE_CAUSE);
  });

  it("An untitled or unmatched drawing leaves a stated gap", () => {
    const sections = [
      table(20, STEP, [step("Opening", "100"), step("Change", "20"), step("Closing", "120")]),
    ];
    render(<LegacyVisuals output={{ charts: [bridge("Absent table", 99)] }} sections={sections} />);
    expect.soft(screen.queryAllByRole("note"), "chart at an absent table line").toHaveLength(1);
    cleanup();
    render(<LegacyVisuals output={{ charts: [bridge("", 20)] }} sections={sections} />);
    expect.soft(screen.queryAllByRole("note"), "chart with no title").toHaveLength(1);
  });
});
