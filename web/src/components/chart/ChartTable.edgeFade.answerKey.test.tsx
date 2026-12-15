import { act, cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import { typedModuleTable } from "@/pages/connected/report/ModuleTable";
import { table } from "@/pages/connected/report/fixtures/blocks";
import { RunContext, useFindingsTrace } from "@/pages/library/parts/RunContext";
import type { Trace } from "@/pages/library/slice";
import { ChartTable } from "./ChartTable";

const cue = "Scroll horizontally to see every column.";
const overlay = '[aria-hidden="true"].pointer-events-none';
const periods = ["FY2024", "FY2025", "FY2026"];
const values = ["178", "204", "228"];
const chart = (
  <ChartTable
    caption="EBITDA by period"
    head={["Line item", ...periods]}
    rows={[{ label: "EBITDA", cells: values }]}
  />
);
const statementTable = table(
  10,
  ["Line item", ...periods, "Unit"],
  [["EBITDA", ...values, "USD millions"]],
);
const traces: Record<string, Trace> = {
  "statement-12": {
    title: "Sources for EBITDA",
    heading: "EBITDA by period",
    subtitle: "Financial foundation",
    statement: "FY2024 EBITDA was USD 178 million.",
    derivation: { label: "FY2024 EBITDA", value: "178", note: "USD millions", children: [] },
    excerpt: null,
    qualification: null,
    evidenceItem: "statement-12",
  },
};

function StatementFixture() {
  const { run } = useFindingsTrace(traces);
  return (
    <RunContext.Provider value={run}>
      {typedModuleTable(
        "CP-1",
        "Income statement",
        statementTable,
        (line) => `statement-${String(line)}`,
      )}
    </RunContext.Provider>
  );
}

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function scroll(scroller: HTMLElement, offset: number) {
  scroller.scrollLeft = offset;
  fireEvent.scroll(scroller);
}

function scrollerFor(tableName: string) {
  const scroller = screen.getByRole("table", { name: tableName }).parentElement;
  if (!scroller) throw new Error(`${tableName} needs a direct scrolling parent`);
  return scroller;
}

function overlaysBeside(scroller: HTMLElement) {
  return Array.from(scroller.parentElement?.children ?? []).filter(
    (node) => node !== scroller && node.matches(overlay),
  );
}

function drawn(node: Element) {
  const style = getComputedStyle(node);
  return (
    node.isConnected &&
    !node.hasAttribute("hidden") &&
    !node.classList.contains("hidden") &&
    !node.classList.contains("opacity-0") &&
    style.display !== "none" &&
    style.visibility !== "hidden" &&
    style.opacity !== "0"
  );
}

it("keeps the ChartTable text cue tied to overflow, including when scrolled to the last column", async () => {
  let clientWidth = 604;
  vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockImplementation(() => clientWidth);
  vi.spyOn(HTMLElement.prototype, "scrollWidth", "get").mockReturnValue(749);
  render(chart);
  const scroller = scrollerFor("EBITDA by period");
  expect(scroller).toHaveClass("relative", "overflow-x-auto");
  expect(await screen.findByText(cue)).toBeVisible();
  scroll(scroller, 145);
  expect(screen.getByText(cue)).toBeVisible();
  clientWidth = 749;
  act(() => {
    window.dispatchEvent(new Event("resize"));
  });
  expect(screen.queryByText(cue)).not.toBeInTheDocument();
});

it.each([
  ["ChartTable", "EBITDA by period", chart],
  ["StatementBlock through ModuleTable", "Income statement", <StatementFixture />],
] as const)(
  "%s shows the right fade only while columns remain to the right",
  async (_, name, ui) => {
    vi.spyOn(HTMLElement.prototype, "clientWidth", "get").mockReturnValue(604);
    vi.spyOn(HTMLElement.prototype, "scrollWidth", "get").mockReturnValue(749);
    render(ui);
    const scroller = scrollerFor(name);
    expect(scroller).toHaveClass("overflow-x-auto");
    if (name === "Income statement") {
      expect(scroller).toHaveAttribute("data-statement-surface");
      expect(scroller).toHaveClass("bg-surface-card");
    }
    const rightFade = await waitFor(() => {
      // At the left edge only the right fade can be visible. A left fade is optional after scrolling.
      const visible = overlaysBeside(scroller).filter(drawn);
      expect(visible).toHaveLength(1);
      return visible[0] as Element;
    });
    expect(rightFade).toHaveClass("print:hidden");
    scroll(scroller, 143);
    await waitFor(() => {
      expect(drawn(rightFade)).toBe(true);
    });
    scroll(scroller, 144);
    await waitFor(() => {
      expect(drawn(rightFade)).toBe(false);
    });
    scroll(scroller, 145);
    expect(drawn(rightFade)).toBe(false);
    scroll(scroller, 0);
    await waitFor(() => {
      expect(overlaysBeside(scroller).filter(drawn)).toHaveLength(1);
    });
  },
);
