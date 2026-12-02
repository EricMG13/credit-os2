// Answer key S3-T9, ruling G-28 (LTM filtering on Financial foundation). A handoff holding FY2023,
// FY2024 and "LTM Dec-2024" offers the chips FY and LTM; FY compares FY2023 to FY2024 (YoY), LTM
// draws the LTM period. Visible text and roles only; the implementer does not edit this file.
import { cleanup, fireEvent, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import type { Block, OutputEntry } from "../publishedReport";
import { northbridge, renderModulePage, textOf } from "./answerKey.fixture";

afterEach(cleanup);

const LTM = "LTM Dec-2024";
// Written by hand: the LTM period's figure for each chart table, keyed by its first value column.
const LTM_VALUES: Record<string, string[]> = {
  "Total debt / EBITDA": ["2.50", "2.00"],
  "EBITDA / cash interest": ["4.60"],
  Cash: ["260", "380"],
  "Gross debt": ["1350", "260", "1090"],
};

const LTM_LINES: Record<string, string> = {
  "EBITDA (Reported)": "520",
  "Net Cash from Operating Activities": "290",
  "Cash Interest Paid": "113",
};

function withLtm(source: OutputEntry): OutputEntry {
  const sections = source.sections.map((section) => ({
    ...section,
    blocks: section.blocks.map((block): Block => {
      if (block.type !== "table") return block;
      const [first, second] = block.headers;
      if (first === "Period" && second === "Start") {
        const last = block.rows[block.rows.length - 1];
        return {
          ...block,
          rows: [
            ...block.rows,
            { line: (last?.line ?? 0) + 1, cells: [LTM, "2024-01-01", "2024-12-31"] },
          ],
        };
      }
      const values = second ? LTM_VALUES[second] : undefined;
      if (first === "Period" && values) {
        const last = block.rows[block.rows.length - 1];
        const width = block.headers.length;
        const cells = [LTM, ...values];
        while (cells.length < width - 1) cells.push("");
        cells.push("Synthetic LTM.");
        const unit = block.rows[0]?.cells[width - 2] ?? "";
        cells[width - 2] = unit;
        return { ...block, rows: [...block.rows, { line: (last?.line ?? 0) + 1, cells }] };
      }
      const fy24 = block.headers.indexOf("FY2024");
      if (first === "Line item" && fy24 > 0) {
        return {
          ...block,
          headers: [...block.headers.slice(0, fy24 + 1), LTM, ...block.headers.slice(fy24 + 1)],
          rows: block.rows.map((row) => ({
            ...row,
            cells: [
              ...row.cells.slice(0, fy24 + 1),
              LTM_LINES[row.cells[0] ?? ""] ?? "Not supplied: synthetic",
              ...row.cells.slice(fy24 + 1),
            ],
          })),
        };
      }
      return block;
    }),
  }));
  return { ...source, sections };
}

const page = () => renderModulePage("CP-1", "Financial foundation", withLtm(northbridge("CP-1")));
const chip = (name: string) => screen.queryAllByRole("radio", { name });
// Interest cover is a gauge in the Credit gauges card.
const cover = () => screen.getByRole("region", { name: "Credit gauges" });

describe("G-28 LTM: Financial foundation with FY2023, FY2024 and an LTM period", () => {
  it("G-28 LTM: the period chips are FY and LTM, FY selected", () => {
    page();
    const chips = screen.queryAllByRole("radio", { name: /^(FY|LTM|Quarter)$/ });
    expect(chips.map((c) => c.textContent)).toEqual(["FY", "LTM"]);
    expect(chip("FY")[0]).toHaveAttribute("aria-checked", "true");
    expect(chip("LTM")[0]).toHaveAttribute("aria-checked", "false");
  });

  it("G-28 LTM: with FY selected the interest cover compares FY2023 to FY2024 as YoY", () => {
    page();
    // Written by hand: 4.00x (FY2024) less 3.20x (FY2023) is +0.80x.
    expect(textOf(cover())).toMatch(/Interest cover\s*4\.00x\s*FY(20)?24\s*\+0\.80x\s*YoY/);
    expect(textOf(cover())).not.toMatch(/LTM Dec/);
  });

  // Interest cover is drawn by S2's gauges, wired to the chip after L-S2b lands (C-S3-6); expected
  // to fail until then. Turn back into it() at the re-merge. L-S2b
  it.fails("G-28 LTM: pressing LTM draws the LTM period and drops the FY comparison", () => {
    page();
    fireEvent.click(chip("LTM")[0] as HTMLElement);
    expect(chip("LTM")[0]).toHaveAttribute("aria-checked", "true");
    expect(chip("FY")[0]).toHaveAttribute("aria-checked", "false");
    const text = textOf(cover());
    // The LTM figure 4.60x is drawn with its period; the FY2024 figure and its YoY change are not.
    expect(text).toMatch(/Interest cover\s*4\.60x\s*LTM Dec-?(20)?24/);
    expect(text).not.toContain("4.00x");
    expect(text).not.toContain("+0.80x");
  });
});

describe("G-28 LTM: the Cash conversion card", () => {
  const card = () => textOf(screen.getByRole("region", { name: "Cash conversion" }));

  it("G-28 LTM: after pressing LTM, the Cash conversion card draws the LTM period", () => {
    page();
    // FY selected, as today: FY2024 first level 500 (Reported), operating cash flow 275.
    expect(card()).toMatch(/FY2024/);
    expect(card()).toMatch(/EBITDA \(Reported\)\s*500/);
    fireEvent.click(chip("LTM")[0] as HTMLElement);
    const text = card();
    // The LTM period's first level 520 and operating cash flow 290, with its label.
    expect(text).toMatch(/LTM Dec-?(20)?24/);
    expect(text).toMatch(/EBITDA \(Reported\)\s*520/);
    expect(text).toMatch(/Net Cash from Operating\s*Activities\s*290/);
    // No longer the FY2024 500 / 275 pair.
    expect(text).not.toMatch(/EBITDA \(Reported\)\s*500/);
    expect(text).not.toMatch(/Activities\s*275/);
    expect(text).not.toMatch(/FY2024/);
  });
});

describe("G-28 LTM: Northbridge holds FY only", () => {
  it("G-28 LTM: one chip FY, selected", () => {
    renderModulePage("CP-1", "Financial foundation", northbridge("CP-1"));
    const chips = screen.queryAllByRole("radio", { name: /^(FY|LTM|Quarter)$/ });
    expect(chips.map((c) => c.textContent)).toEqual(["FY"]);
    expect(chips[0]).toHaveAttribute("aria-checked", "true");
  });
});
