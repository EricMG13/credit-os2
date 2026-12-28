// T-WRP2-014-S01. Synthetic module records in the shape ModuleRecords.test.tsx draws: a register
// heading with its code, and cells carrying a module code, a register code and a file name.
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { RunContext } from "@/pages/library/parts/RunContext";
import type { Snapshot } from "../publishedReport";
import { sectionTraces } from "../ReportContent";
import { ModuleRecords } from "./ModuleRecords";
import { entry, section, table } from "./overview/rows.fixture";

afterEach(cleanup);

const made = () =>
  entry(
    "CP-2",
    [],
    [
      { heading: "Findings", level: 2, line: 8, blocks: [] },
      section(
        "T4.18 Debt instruments",
        10,
        table(
          11,
          ["Instrument", "Principal", "Note"],
          [
            ["Term loan I", "1,871", "Taken from CP-1 balances"],
            ["Term loan J", "3,742", "Maturity as set out (T4.18)"],
            ["Revolver", "225", "Undrawn at close (filing.pdf p. 3)"],
          ],
        ),
      ),
    ],
  );

describe("F-WRP2-014", () => {
  it("no machinery in record text", () => {
    const output = made();
    const traces = sectionTraces({ chips: {} } as Snapshot, output, output.sections);
    render(
      <RunContext.Provider value={{ traces, open: vi.fn() }}>
        <ModuleRecords run={{ folder: "case" }} entry={output} />
      </RunContext.Provider>,
    );
    fireEvent.click(screen.getByRole("button", { name: "Show records" }));
    expect(document.body).toHaveTextContent("Term loan J");
    expect(screen.getAllByText(/Debt instruments/)).not.toHaveLength(0);
    const drawn = document.body.textContent;
    expect(drawn).not.toContain("CP-1");
    expect(drawn).not.toContain("T4.18");
    expect(drawn).not.toContain("filing.pdf");
  });
});
