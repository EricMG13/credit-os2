// Answer key S3-T4a, ruling G-6 (bento on module pages). Northbridge synthetic run, as of
// 2025-03-31. Visible text and roles only; the implementer does not edit this file.
import { cleanup, fireEvent, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { OutputEntry } from "../publishedReport";
import { readGaps } from "./gapReader";
import { northbridge, renderModulePage } from "./answerKey.fixture";

afterEach(cleanup);

/** The Northbridge CP-2E handoff with every cell of its hedge schedule "Not supplied: x". */
function withoutHedgeSchedule(): OutputEntry {
  const source = northbridge("CP-2E");
  return {
    ...source,
    sections: source.sections.map((section) =>
      section.heading === "T2F.3 - Hedge schedule"
        ? {
            ...section,
            blocks: section.blocks.map((block) =>
              block.type === "table"
                ? {
                    ...block,
                    rows: block.rows.map((row) => ({
                      ...row,
                      cells: row.cells.map(() => "Not supplied: x"),
                    })),
                  }
                : block,
            ),
          }
        : section,
    ),
  };
}

describe("G-6 a slot with nothing supplied", () => {
  it("G-6 no card: a slot whose every value is 'Not supplied' draws no card", () => {
    renderModulePage("CP-2E", "Rates, FX & hedging", withoutHedgeSchedule());
    expect(screen.queryAllByRole("region", { name: "Hedge terms" })).toHaveLength(0);
    expect(screen.queryAllByRole("heading", { name: "Hedge terms" })).toHaveLength(0);
  });

  it("G-6 gap listed: the dropped slot's gap is an unfilled-slot row for its module in What's missing", () => {
    // S2's unfilled-slot helper builds the rows; with none on this branch the row is absent.
    const rows = readGaps([withoutHedgeSchedule()], { module: "CP-2E" });
    const slots = rows.filter((row) => row.kind === "unfilled-slot" && row.module === "CP-2E");
    expect(slots).toHaveLength(1);
    expect(slots[0]?.reason).toMatch(/hedge/i);
  });
});

describe("G-6 chart card expand", () => {
  it("G-6 expand: a chart card has 'Expand <title>'; pressing it reads 'Collapse <title>'", () => {
    renderModulePage("CP-2E", "Rates, FX & hedging", northbridge("CP-2E"));
    fireEvent.click(screen.getByRole("button", { name: "Expand Rate sensitivity" }));
    expect(screen.getByRole("button", { name: "Collapse Rate sensitivity" })).toBeDefined();
    expect(screen.queryAllByRole("button", { name: "Expand Rate sensitivity" })).toHaveLength(0);
  });

  it("G-6 expand: a fresh render returns 'Expand <title>'", () => {
    renderModulePage("CP-2E", "Rates, FX & hedging", northbridge("CP-2E"));
    expect(screen.getByRole("button", { name: "Expand Rate sensitivity" })).toBeDefined();
  });
});

describe("G-6 layout (browser)", () => {
  it.todo("G-6 column spans at 1440 px (browser)");
  it.todo("G-6 column spans at 1280 px (browser)");
  it.todo("G-6 column spans at 1024 px (browser)");
  it.todo("G-6 no sideways scroll (browser)");
});
